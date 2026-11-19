"""참고 장면 영역 → 수행자 화면 (Visual Target, 9라운드 E26).

전수자 완료 장면(reference_frames/sNN.jpg)에서 전수자가 확인한 '작업 위치' 상자를, 수행자 카메라 화면으로 옮긴다.
  1) SIFT 특징점 + RANSAC homography (Vuforia image target·원격지원 주석 고정과 같은 방식) — 정확, 무늬 없는 물체에서 실패
  2) 실패하면 DINOv2 패치 상호 최근접 대응 (Matcher·FoundPose 계열, 학습 없음) — 의미 단위, 거침
  3) 둘 다 확신 없으면 **그리지 않는다** (글자 안내·전수자 시점 PiP만)
작업 대상을 이름으로 직접 검출하지 않는다 (v2 iPhone: 컵 없는데 다른 물체에 상자 / E26: 정밀도 0.62).

E33 (2026-11-18 휴대폰 시연): 전수자와 같은 무늬 바닥이면 SIFT가 바닥에 맞아 물체 옆에 그렸다 (80장 중 15장).
  → SIFT 변환은 대상 상자 안 대응점 ≥ 4 · 서로 다른 자리 ≥ 8 · 옮긴 상자 절반 이상 화면 안일 때만. 잘못 15 → 0.
E26 (실제 다른 시각 54장): 맞음 26 · 잘못 2 · 그리지 않음 26 (정밀도 0.93)
  비교: 이름 검출 25·15 (0.62), 장비 기준 상대 위치 32·17 (0.65), SIFT 20·1, DINOv2 18·1.
  시점 변형(정답 정확) 81장: 74·1 (0.99).
"""

import io
import threading
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

MAX_EDGE = 896


def _open(src):
    im = Image.open(io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else src)
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((MAX_EDGE, MAX_EDGE))
    return im


def _on_target(pts, mask, box_px, pad=0.1):
    """RANSAC 대응점 중 참고 장면의 작업 위치 상자(조금 넓혀서) 안에 있는 점 수.
    배경(나무 바닥·책상 무늬)에만 맞춘 변환은 상자 안 대응점이 거의 없다 (2026-11-18 휴대폰 시연)."""
    if mask is None:
        return 0
    x0, y0, x1, y1 = box_px
    px, py = (x1 - x0) * pad, (y1 - y0) * pad
    p = pts.reshape(-1, 2)[mask.ravel().astype(bool)]
    return int(((p[:, 0] >= x0 - px) & (p[:, 0] <= x1 + px) & (p[:, 1] >= y0 - py) & (p[:, 1] <= y1 + py)).sum())


def _distinct(pts, mask, cell=3.0):
    """RANSAC 대응점이 놓인 서로 다른 자리 수 (cell px 격자). 여러 대응이 한 점에 몰리면 변환이 퇴화한다 (E33 s6-c38: 15개 → 4곳)."""
    if mask is None:
        return 0
    p = pts.reshape(-1, 2)[mask.ravel().astype(bool)]
    return len({(int(x // cell), int(y // cell)) for x, y in p})


def _visible_frac(b):
    """정규화 상자(화면 밖으로 나갈 수 있음) 중 화면 안에 있는 넓이 비율."""
    a = (b[2] - b[0]) * (b[3] - b[1])
    if a <= 0:
        return 0.0
    c = _clip(b)
    return (c[2] - c[0]) * (c[3] - c[1]) / a


def _clip(b):
    return [float(min(max(v, 0.0), 1.0)) for v in b]


class ReferenceRegionMatcher:
    def __init__(self, dino_model=None, *, min_inliers=15, dino_min_frac=0.25, dino_min_area=0.02, device=None,
                 local_sift=True, local_expand=3.0, local_min_inliers=20, object_stage=None, min_on_target=4, min_distinct=8):
        """dino_model: transformers DINOv2 AutoModel (DinoEmbedder.model 재사용 가능). None이면 SIFT만.
        local_sift (E29): 1·2단계가 모두 확신하지 못하면, 작업 위치 주변(상자 local_expand배)의 특징점만으로
        CLAHE + RootSIFT + MAGSAC homography를 다시 맞춘다. 배경(나무 바닥 등)이 아니라 물체에 붙은 변환이라
        손에 든 물체·무늬 적은 물체에서 그리는 비율이 오른다. E29: 맞음 81 → 97 / 150, 잘못 3 → 3."""
        self.sift = cv2.SIFT_create(nfeatures=3000)
        self.local_sift, self.local_expand, self.local_min_inliers = local_sift, local_expand, local_min_inliers
        self.object_stage = object_stage
        if object_stage is not None:
            object_stage.scene = self            # 대상 모습 모음을 만들 때 시작 전 장면으로 상자를 옮기는 데 쓴다
        self._clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
        self._sift_dense = cv2.SIFT_create(nfeatures=5000, contrastThreshold=0.02)
        self._ref_dense = {}
        self.min_inliers, self.dino_min_frac = min_inliers, dino_min_frac
        # E33 (2026-11-18 휴대폰 시연): 상자 안 대응점 4개 이상 · 서로 다른 자리 8곳 이상 · 옮긴 상자 절반 이상 화면 안
        self.min_on_target, self.min_distinct = min_on_target, min_distinct
        self.dino_min_area = dino_min_area     # 작은 대상(버튼 등)은 DINOv2 패치(14px)로는 위치가 빗나감 → SIFT만 (E26)
        self.dino = dino_model
        self.device = device or (next(dino_model.parameters()).device if dino_model is not None else "cpu")
        self._ref = {}
        self._lock = threading.Lock()

    # ---------- 참고 장면 특징 (경로별 캐시) ----------
    def _ref_feats(self, path):
        with self._lock:
            if path not in self._ref:
                im = _open(path)
                g = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY)
                kp, des = self.sift.detectAndCompute(g, None)
                self._ref[path] = {"size": im.size, "kp": np.float32([k.pt for k in kp]) if kp else np.zeros((0, 2), np.float32),
                                   "des": des, "patch": self._patches(im) if self.dino is not None else None}
            return self._ref[path]

    def _patches(self, im, long=448):
        import torch
        w, h = im.size
        s = long / max(w, h)
        W, H = max(14, int(round(w * s / 14)) * 14), max(14, int(round(h * s / 14)) * 14)
        x = np.asarray(im.resize((W, H), Image.BICUBIC), np.float32) / 255.0
        x = (x - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
        dtype = next(self.dino.parameters()).dtype
        t = torch.from_numpy(x.transpose(2, 0, 1)[None].astype(np.float32)).to(self.device, dtype)
        with torch.inference_mode():
            f = self.dino(pixel_values=t).last_hidden_state[0, 1:].float()
        f = torch.nn.functional.normalize(f, dim=-1).cpu().numpy()
        gw, gh = W // 14, H // 14
        ys, xs = np.mgrid[0:gh, 0:gw]
        return f, np.stack([(xs.ravel() + 0.5) / gw, (ys.ravel() + 0.5) / gh], 1)

    # ---------- 1) SIFT homography ----------
    def _sift(self, ref, live, box, strict=True):
        if ref["des"] is None or len(ref["kp"]) < 8:
            return None, {"inliers": 0}
        g = cv2.cvtColor(np.asarray(live), cv2.COLOR_RGB2GRAY)
        kb, db = self.sift.detectAndCompute(g, None)
        if db is None or len(kb) < 8:
            return None, {"inliers": 0}
        m = cv2.BFMatcher(cv2.NORM_L2).knnMatch(ref["des"], db, k=2)
        good = [x[0] for x in m if len(x) == 2 and x[0].distance < 0.75 * x[1].distance]
        if len(good) < self.min_inliers:
            return None, {"inliers": len(good)}
        pa = ref["kp"][[g.queryIdx for g in good]].reshape(-1, 1, 2)
        pb = np.float32([kb[g.trainIdx].pt for g in good]).reshape(-1, 1, 2)
        H, mask = cv2.findHomography(pa, pb, cv2.RANSAC, 6.0)
        inl = int(mask.sum()) if mask is not None else 0
        if H is None or inl < self.min_inliers:
            return None, {"inliers": inl}
        rw, rh = ref["size"]
        bp = [box[0] * rw, box[1] * rh, box[2] * rw, box[3] * rh]
        on = _on_target(pa, mask, bp)
        if strict and on < self.min_on_target:                                 # 배경에만 맞춘 변환 → 물체 위치가 아니다
            return None, {"inliers": inl, "on_target": on, "reject": "background"}
        if strict and _distinct(pb, mask) < self.min_distinct:
            return None, {"inliers": inl, "on_target": on, "reject": "degenerate"}
        q = cv2.perspectiveTransform(np.float32([[bp[0], bp[1]], [bp[2], bp[1]], [bp[2], bp[3]], [bp[0], bp[3]]]).reshape(-1, 1, 2),
                                     H).reshape(-1, 2)
        if not cv2.isContourConvex(q.astype(np.float32)):          # 뒤집힌 투영 = 잘못된 homography
            return None, {"inliers": inl, "on_target": on, "reject": "non_convex"}
        lw, lh = live.size
        out = [q[:, 0].min() / lw, q[:, 1].min() / lh, q[:, 0].max() / lw, q[:, 1].max() / lh]
        ar, al = (box[2] - box[0]) * (box[3] - box[1]), (out[2] - out[0]) * (out[3] - out[1])
        if ar <= 0 or not (0.1 < al / ar < 10):
            return None, {"inliers": inl, "on_target": on, "reject": "scale"}
        if strict and _visible_frac(out) < 0.5:                                # 옮긴 상자가 절반 넘게 화면 밖 = 휜 변환 (E33)
            return None, {"inliers": inl, "on_target": on, "reject": "offscreen"}
        return _clip(out), {"inliers": inl, "on_target": on}

    # ---------- 2) DINOv2 패치 대응 ----------
    def _dino(self, ref, live, box, min_n=4):
        if ref["patch"] is None:
            return None, {"frac": 0.0}
        fr, pr = ref["patch"]
        fl, pl = self._patches(live)
        S = fr @ fl.T
        nn_rl, nn_lr = S.argmax(1), S.argmax(0)
        mutual = np.where(nn_lr[nn_rl] == np.arange(len(fr)))[0]
        inb = (pr[:, 0] >= box[0]) & (pr[:, 0] <= box[2]) & (pr[:, 1] >= box[1]) & (pr[:, 1] <= box[3])
        n_box = int(inb.sum())
        if n_box == 0:
            return None, {"frac": 0.0}
        mb = mutual[inb[mutual]]
        frac = len(mb) / n_box
        if len(mb) < min(min_n, n_box) or frac < self.dino_min_frac:
            return None, {"frac": round(frac, 3)}
        sc = 1.0
        if len(mutual) >= 8:
            a, b = pr[mutual], pl[nn_rl[mutual]]
            da = np.linalg.norm(a - np.median(a, 0), axis=1)
            db = np.linalg.norm(b - np.median(b, 0), axis=1)
            sc = float(np.clip(np.median(db) / max(np.median(da), 1e-3), 0.4, 2.5))
        q = pl[nn_rl[mb]]
        cx, cy = float(np.median(q[:, 0])), float(np.median(q[:, 1]))
        spread = float(np.median(np.linalg.norm(q - [cx, cy], axis=1)))
        bw, bh = (box[2] - box[0]) * sc, (box[3] - box[1]) * sc
        if spread > 0.6 * max(bw, bh) + 0.05:                     # 대응점이 흩어짐 = 엉뚱한 대응
            return None, {"frac": round(frac, 3), "reject": "spread"}
        return _clip([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2]), {"frac": round(frac, 3)}

    # ---------- 3) 작업 위치 주변만 쓰는 SIFT (E29) ----------
    def _dense(self, im):
        kp, des = self._sift_dense.detectAndCompute(self._clahe.apply(cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY)), None)
        if des is not None:                                     # RootSIFT
            des = np.sqrt(des / (np.abs(des).sum(1, keepdims=True) + 1e-7)).astype(np.float32)
        return (np.float32([k.pt for k in kp]) if kp else np.zeros((0, 2), np.float32)), des

    def _sift_local(self, ref_path, live, box, strict=True):
        with self._lock:
            if ref_path not in self._ref_dense:
                im = _open(ref_path)
                self._ref_dense[ref_path] = (im.size, *self._dense(im))
            (rw, rh), kp, des = self._ref_dense[ref_path]
        if des is None:
            return None, {"inliers": 0}
        cx, cy = (box[0] + box[2]) / 2 * rw, (box[1] + box[3]) / 2 * rh
        hw = max((box[2] - box[0]) * self.local_expand, 0.3) / 2 * rw
        hh = max((box[3] - box[1]) * self.local_expand, 0.3) / 2 * rh
        sel = (np.abs(kp[:, 0] - cx) <= hw) & (np.abs(kp[:, 1] - cy) <= hh)
        if sel.sum() < 8:
            return None, {"inliers": 0, "local_kp": int(sel.sum())}
        kb, db = self._dense(live)
        if db is None or len(kb) < 8:
            return None, {"inliers": 0}
        m = cv2.BFMatcher(cv2.NORM_L2).knnMatch(des[sel], db, k=2)
        good = [x[0] for x in m if len(x) == 2 and x[0].distance < 0.8 * x[1].distance]
        if len(good) < self.local_min_inliers:
            return None, {"inliers": len(good)}
        pa = kp[sel][[g.queryIdx for g in good]].reshape(-1, 1, 2)
        pb = kb[[g.trainIdx for g in good]].reshape(-1, 1, 2)
        H, mask = cv2.findHomography(pa, pb, cv2.USAC_MAGSAC, 6.0)
        inl = int(mask.sum()) if mask is not None else 0
        if H is None or inl < self.local_min_inliers:
            return None, {"inliers": inl}
        bp = [box[0] * rw, box[1] * rh, box[2] * rw, box[3] * rh]
        on = _on_target(pa, mask, bp)
        if strict and on < self.min_on_target:
            return None, {"inliers": inl, "on_target": on, "reject": "background"}
        if strict and _distinct(pb, mask) < self.min_distinct:
            return None, {"inliers": inl, "on_target": on, "reject": "degenerate"}
        q = cv2.perspectiveTransform(np.float32([[bp[0], bp[1]], [bp[2], bp[1]], [bp[2], bp[3]], [bp[0], bp[3]]]).reshape(-1, 1, 2),
                                     H).reshape(-1, 2)
        if not cv2.isContourConvex(q.astype(np.float32)):
            return None, {"inliers": inl, "on_target": on, "reject": "non_convex"}
        lw, lh = live.size
        out = [q[:, 0].min() / lw, q[:, 1].min() / lh, q[:, 0].max() / lw, q[:, 1].max() / lh]
        ar, al = (box[2] - box[0]) * (box[3] - box[1]), (out[2] - out[0]) * (out[3] - out[1])
        if ar <= 0 or not (0.1 < al / ar < 10):
            return None, {"inliers": inl, "on_target": on, "reject": "scale"}
        if strict and _visible_frac(out) < 0.5:                                # 옮긴 상자가 절반 넘게 화면 밖 = 휜 변환 (E33)
            return None, {"inliers": inl, "on_target": on, "reject": "offscreen"}
        return _clip(out), {"inliers": inl, "on_target": on}

    def locate(self, ref_path, box, frame, *, obj=None, same_scene=False):
        """반환 (box(0~1) | None, detail). frame: bytes 또는 PIL.
        obj: {"name": 대상 영어 이름, "bank": [(참고 장면 경로, 상자), ...]} — 1~3단계가 모두 확신하지 못하면 물체 단위로 찾는다 (E31)."""
        ref = self._ref_feats(str(ref_path))
        live = frame if isinstance(frame, Image.Image) else _open(frame)
        if live.size[0] > MAX_EDGE or live.size[1] > MAX_EDGE:
            live = live.copy()
            live.thumbnail((MAX_EDGE, MAX_EDGE))
        b, d = self._sift(ref, live, box, strict=not same_scene)
        if b is not None:
            return b, {"method": "sift_homography", **d}
        if (box[2] - box[0]) * (box[3] - box[1]) < self.dino_min_area:
            d2 = {"skipped": "small_target"}
        else:
            b2, d2 = self._dino(ref, live, box)
            if b2 is not None:
                return b2, {"method": "dino_patch", **d2, "sift": d}
        d3 = None
        if self.local_sift:
            b3, d3 = self._sift_local(str(ref_path), live, box, strict=not same_scene)
            if b3 is not None:
                return b3, {"method": "sift_local", **d3, "sift": d, "dino": d2}
        d4 = None
        if self.object_stage is not None and obj and obj.get("name"):
            b4, d4 = self.object_stage.locate(str(ref_path), box, obj, live)
            if b4 is not None:
                return b4, {"method": "object_match", **d4, "sift": d, "dino": d2}
        return None, {"method": None, "sift": d, "dino": d2, "sift_local": d3, "object": d4}


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return ix / u if u > 0 else 0.0


class ObjectStage:
    """4단계 (E31): 장면이 아니라 '물체'로 찾는다 — 수행자는 전수자와 다른 장소·배경에서 한다.

    2026-11-16 휴대폰 테스트(버즈, 침대·다른 바닥): 장면 매칭(1~3단계)은 22장 중 4장만 찾음.
      GDINO로 대상 이름 후보 → DINOv2로 전수자 장면 속 대상 모습(같은 물체가 나오는 Step들의 crop 모음)과 비교 →
      가장 닮은 후보가 sim ≥ tau, 2등보다 delta 이상 높을 때만 (겹치는 후보는 같은 물체로 합친다).
      실기기 23장: 10장 찾음, 10/10 맞음. 이름만으로 찾을 때의 엉뚱한 물체(v2 컵 사례)는 닮음 비교로 막는다.
    대상이 '물체 전체'일 때만 쓴다 (참고 장면에서 이름으로 검출한 상자와 전수자 상자의 겹침 ≥ whole_min).
    단자·레버 같은 작은 부품은 이름 검출이 틀리기 쉬워 쓰지 않는다 (E31: 부품까지 쓰면 E26 세트 잘못 +7)."""

    def __init__(self, detector, embedder, *, tau=0.55, delta=0.05, det_thr=0.2, whole_min=0.5, lock=None):
        self.det, self.emb, self.tau, self.delta, self.det_thr, self.whole_min = detector, embedder, tau, delta, det_thr, whole_min
        self._whole, self._bank = {}, {}
        self.scene = None
        self._lock = lock or threading.Lock()

    @staticmethod
    def _crop(im, b, pad=0.1):
        w, h = im.size
        bw, bh = b[2] - b[0], b[3] - b[1]
        return im.crop((max(0, int(b[0] - bw * pad)), max(0, int(b[1] - bh * pad)), min(w, int(b[2] + bw * pad)),
                        min(h, int(b[3] + bh * pad))))

    def _dets(self, im, name):
        dets, _ = self.det.detect(im, [name])
        return [d for d in dets if d.score >= self.det_thr]

    def whole(self, path, box, name):
        key = (path, tuple(box), name)
        if key not in self._whole:
            im = _open(path)
            w, h = im.size
            self._whole[key] = max([_iou([d.box[0] / w, d.box[1] / h, d.box[2] / w, d.box[3] / h], box)
                                    for d in self._dets(im, name)] or [0.0])
        return self._whole[key]

    def bank(self, name, entries):
        """대상 모습 모음: 각 Step 완료 장면의 상자 crop + 그 Step 시작 전 장면(sNN_before.jpg)에서 같은 이름으로 찾은 crop.
        (실기기: 바닥에 놓인 닫힌 케이스는 완료 장면 crop들만으로는 sim 0.50~0.53 → 시작 전 모습을 넣으면 0.8 이상)"""
        key = (name, tuple((str(p), tuple(b)) for p, b in entries))
        if key not in self._bank:
            crops = []
            for p, b in entries:
                im = _open(p)
                w, h = im.size
                c = self._crop(im, [b[0] * w, b[1] * h, b[2] * w, b[3] * h], 0.0)
                crops.append(c)
                before = Path(p).with_name(Path(p).stem + "_before" + Path(p).suffix)
                if before.is_file() and self.scene is not None:
                    # 같은 전수자 영상(같은 장소)이라 장면 매칭(1~3단계)으로 완료 장면 상자를 시작 전 장면에 옮길 수 있다.
                    # 모습이 바뀌는 Step(열기·닫기)은 닮음으로 고르면 빠진다 (버즈 s01: 열린 vs 닫힌 케이스 sim 0.33)
                    bim = _open(before)
                    bb, _ = self.scene.locate(str(p), b, bim, same_scene=True)   # 같은 영상: 배경 기준 변환도 맞다
                    if bb is not None:
                        bw, bh = bim.size
                        px = [bb[0] * bw, bb[1] * bh, bb[2] * bw, bb[3] * bh]
                        # 옮긴 상자가 조금 어긋나도(버즈 s01: 0.1) 근처에 같은 이름의 물체가 검출되면 그 상자에 붙인다
                        cx, cy = (px[0] + px[2]) / 2, (px[1] + px[3]) / 2
                        near = [d for d in self._dets(bim, name) if _iou(d.box, px) > 0.1
                                or ((d.box[0] + d.box[2]) / 2 - cx) ** 2 + ((d.box[1] + d.box[3]) / 2 - cy) ** 2 < (0.15 * max(bw, bh)) ** 2]
                        near = [d for d in near if (d.box[2] - d.box[0]) * (d.box[3] - d.box[1]) < 0.5 * bw * bh]   # 장면 전체 상자 제외
                        if near:
                            d0 = max(near, key=lambda d: _iou(d.box, px) + d.score)
                            px = list(d0.box)
                        crops.append(self._crop(bim, px, 0.0))
            self._bank[key] = self.emb.encode(crops) if crops else None
        return self._bank[key]

    def locate(self, ref_path, box, obj, live):
        name = obj["name"]
        with self._lock:
            wh = self.whole(ref_path, box, name)
            if wh < self.whole_min:
                return None, {"skipped": "part_target", "whole": round(wh, 2)}
            entries = [(p, b) for p, b in (obj.get("bank") or []) if self.whole(str(p), b, name) >= self.whole_min] or [(ref_path, box)]
            refs = self.bank(name, entries)
            dets = self._dets(live, name)
            if not dets or refs is None:
                return None, {"n": 0}
            sims = (self.emb.encode([self._crop(live, d.box) for d in dets]) @ refs.T).max(1)
        order = [int(i) for i in np.argsort(-sims)]
        best = order[0]
        # 겹치는 후보(뚜껑·본체 등 같은 물체의 부분)는 2등으로 치지 않는다
        rivals = [i for i in order[1:] if _iou(dets[i].box, dets[best].box) < 0.3 and not _contains(dets[best].box, dets[i].box)]
        second = float(sims[rivals[0]]) if rivals else 0.0
        d = {"n": len(dets), "sim": round(float(sims[best]), 3), "second": round(second, 3), "bank": len(entries)}
        if sims[best] < self.tau or sims[best] - second < self.delta:
            return None, {**d, "reject": "weak"}
        b = dets[best].box
        w, h = live.size
        return _clip([b[0] / w, b[1] / h, b[2] / w, b[3] / h]), d


def _contains(a, b, tol=0.85):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    ab, bb = (a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])
    return ix >= tol * min(ab, bb)

