"""E26 — 화면 영역 표시 방식 비교 (참고 장면에서 정한 영역 → 수행자 화면).

  ai/.venv/Scripts/python server/scripts/exp_target_eval.py [--ref gt|auto]

방식 (조사: docs/visual_target_round9.md)
  E text   : 이름(name_en)으로 수행자 화면에서 직접 검출 (v2 방식 — 엉뚱한 물체 위험)
  A equip  : 장비(equipment_en) 상자 기준 상대 위치 (Dynamics 365 Guides 앵커와 같은 생각)
  B sift   : SIFT 특징점 + RANSAC homography로 참고 장면 → 수행자 화면 투영 (Vuforia image target·주석 고정 특허)
  C dino   : DINOv2 패치 상호 최근접 대응으로 영역 위치 추정 (Matcher·FoundPose 계열, 학습 없음)
  조합      : B 확신 → B, 아니면 C 확신 → C, 아니면 그리지 않음 / 두 방식이 겹칠 때만 표시 등

평가
  live  : 같은 영상의 다른 시각 2장 (사람이 표시한 정답, null = 작업 위치 안 보임)
  synth : 참고 장면에 시점 변형(shift·shift2·원근) — 정답 상자를 변형으로 정확히 계산
  hit = 예측 상자 중심이 정답 상자(사방 15% 여유) 안 / wrong = 그렸는데 빗나감(또는 안 보이는데 그림) / abstain = 안 그림
"""

import argparse
import io
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageEnhance

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
OUT = AI / "server/runs/e26_target"


# ---------------- 공통 ----------------
def load(iid, max_edge=896):
    im = Image.open(OUT / "img" / f"{iid}.jpg").convert("RGB")
    im.thumbnail((max_edge, max_edge))
    return im


def to_px(b, size):
    return [b[0] * size[0], b[1] * size[1], b[2] * size[0], b[3] * size[1]]


def to_norm(b, size):
    return [b[0] / size[0], b[1] / size[1], b[2] / size[0], b[3] / size[1]]


def clipb(b):
    return [float(min(max(v, 0.0), 1.0)) for v in b]


def judge(pred, gt):
    if pred is None:
        return "abstain"
    if gt is None:
        return "wrong"
    cx, cy = (pred[0] + pred[2]) / 2, (pred[1] + pred[3]) / 2
    w, h = gt[2] - gt[0], gt[3] - gt[1]
    mx, my = max(0.15 * w, 0.03), max(0.15 * h, 0.03)
    return "hit" if gt[0] - mx <= cx <= gt[2] + mx and gt[1] - my <= cy <= gt[3] + my else "wrong"


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix * iy
    return ix * iy / u if u > 0 else 0.0


# ---------------- 시점 변형 (정답을 정확히 계산) ----------------
def warp(im, box, kind, seed=0):
    w, h = im.size
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    if kind == "shift":      # 확대 0.82 · 회전 5° · 오른쪽 아래
        M = cv2.getRotationMatrix2D((w / 2, h / 2), 5, 1.0)
        A = np.vstack([M, [0, 0, 1]])
        S = np.array([[1 / 0.82, 0, -0.12 * w / 0.82], [0, 1 / 0.82, -0.04 * h / 0.82], [0, 0, 1]])
        H = S @ A
        bright = 0.8
    elif kind == "shift2":   # 확대 0.72 · 회전 −7° · 왼쪽 아래 · 밝게
        M = cv2.getRotationMatrix2D((w / 2, h / 2), -7, 1.0)
        A = np.vstack([M, [0, 0, 1]])
        S = np.array([[1 / 0.72, 0, -0.02 * w / 0.72], [0, 1 / 0.72, -0.20 * h / 0.72], [0, 0, 1]])
        H = S @ A
        bright = 1.15
    else:                    # 원근: 네 귀퉁이를 무작위로 8~14% 움직임 (비스듬히 든 카메라)
        rng = np.random.default_rng(seed)
        d = rng.uniform(0.08, 0.14, (4, 2)) * [w, h] * rng.choice([-1, 1], (4, 2))
        H = cv2.getPerspectiveTransform(src, np.float32(src + d))
        bright = 0.95
    out = cv2.warpPerspective(np.asarray(im), H, (w, h), borderMode=cv2.BORDER_REFLECT)
    out = ImageEnhance.Brightness(Image.fromarray(out)).enhance(bright)
    gt = None
    if box is not None:
        bp = to_px(box, (w, h))
        pts = np.float32([[bp[0], bp[1]], [bp[2], bp[1]], [bp[2], bp[3]], [bp[0], bp[3]]]).reshape(-1, 1, 2)
        q = cv2.perspectiveTransform(pts, H).reshape(-1, 2)
        g = clipb(to_norm([q[:, 0].min(), q[:, 1].min(), q[:, 0].max(), q[:, 1].max()], (w, h)))
        cx, cy = (g[0] + g[2]) / 2, (g[1] + g[3]) / 2
        gt = g if (0 < cx < 1 and 0 < cy < 1 and (g[2] - g[0]) * (g[3] - g[1]) > 0.0005) else None
    return out, gt


# ---------------- 방식 ----------------
class Methods:
    def __init__(self):
        from whatnext.gdino_detector import GroundingDinoDetector
        self.det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
        self.sift = cv2.SIFT_create(nfeatures=3000)
        import torch
        from transformers import AutoModel
        self.torch = torch
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        self.dino = AutoModel.from_pretrained(str(AI / "models/dinov2-base")).to(self.dev).eval().half()
        self._cache = {}

    # E: 이름으로 직접 검출
    def text(self, live, name_en, thr=0.35):
        dets, _ = self.det.detect(live, [name_en])
        dets = [d for d in dets if d.score >= thr]
        if not dets:
            return None, 0.0
        d = max(dets, key=lambda d: d.score)
        return clipb(to_norm(list(d.box), live.size)), float(d.score)

    def equip_box(self, im, label, thr=0.3):
        dets, _ = self.det.detect(im, [label])
        dets = [d for d in dets if d.score >= thr]
        if not dets:
            return None
        return to_norm(list(max(dets, key=lambda d: d.score).box), im.size)

    # A: 장비 상자 기준 상대 위치
    def equip(self, ref, live, box, label, ref_eq=None):
        re = ref_eq or self.equip_box(ref, label)
        le = self.equip_box(live, label)
        if re is None or le is None:
            return None, 0.0
        rw, rh = re[2] - re[0], re[3] - re[1]
        lw, lh = le[2] - le[0], le[3] - le[1]
        if rw <= 0 or rh <= 0:
            return None, 0.0
        rel = [(box[0] - re[0]) / rw, (box[1] - re[1]) / rh, (box[2] - re[0]) / rw, (box[3] - re[1]) / rh]
        return clipb([le[0] + rel[0] * lw, le[1] + rel[1] * lh, le[0] + rel[2] * lw, le[1] + rel[3] * lh]), 1.0

    # B: SIFT homography
    def sift_h(self, ref, live, box, min_inl=15):
        a = cv2.cvtColor(np.asarray(ref), cv2.COLOR_RGB2GRAY)
        b = cv2.cvtColor(np.asarray(live), cv2.COLOR_RGB2GRAY)
        ka, da = self.sift.detectAndCompute(a, None)
        kb, db = self.sift.detectAndCompute(b, None)
        if da is None or db is None or len(ka) < 8 or len(kb) < 8:
            return None, 0
        m = cv2.BFMatcher(cv2.NORM_L2).knnMatch(da, db, k=2)
        good = [x[0] for x in m if len(x) == 2 and x[0].distance < 0.75 * x[1].distance]
        if len(good) < min_inl:
            return None, len(good)
        pa = np.float32([ka[g.queryIdx].pt for g in good]).reshape(-1, 1, 2)
        pb = np.float32([kb[g.trainIdx].pt for g in good]).reshape(-1, 1, 2)
        H, mask = cv2.findHomography(pa, pb, cv2.RANSAC, 6.0)
        if H is None:
            return None, 0
        inl = int(mask.sum())
        if inl < min_inl:
            return None, inl
        bp = to_px(box, ref.size)
        pts = np.float32([[bp[0], bp[1]], [bp[2], bp[1]], [bp[2], bp[3]], [bp[0], bp[3]]]).reshape(-1, 1, 2)
        q = cv2.perspectiveTransform(pts, H).reshape(-1, 2)
        if not cv2.isContourConvex(q.astype(np.float32)):      # 뒤집힌 투영 = 잘못된 homography
            return None, inl
        g = to_norm([q[:, 0].min(), q[:, 1].min(), q[:, 0].max(), q[:, 1].max()], live.size)
        area_r = (box[2] - box[0]) * (box[3] - box[1])
        area_l = (g[2] - g[0]) * (g[3] - g[1])
        if area_r <= 0 or not (0.1 < area_l / area_r < 10):
            return None, inl
        return clipb(g), inl

    # C: DINOv2 패치 대응
    def patches(self, im, key=None, long=448):
        if key is not None and key in self._cache:
            return self._cache[key]
        w, h = im.size
        s = long / max(w, h)
        W, H = max(14, int(round(w * s / 14)) * 14), max(14, int(round(h * s / 14)) * 14)
        x = np.asarray(im.resize((W, H), Image.BICUBIC), np.float32) / 255.0
        x = (x - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
        t = self.torch.from_numpy(x.transpose(2, 0, 1)[None]).to(self.dev).half()
        with self.torch.inference_mode():
            f = self.dino(pixel_values=t).last_hidden_state[0, 1:].float()
        f = self.torch.nn.functional.normalize(f, dim=-1).cpu().numpy()
        gw, gh = W // 14, H // 14
        ys, xs = np.mgrid[0:gh, 0:gw]
        pos = np.stack([(xs.ravel() + 0.5) / gw, (ys.ravel() + 0.5) / gh], 1)
        out = (f, pos)
        if key is not None:
            self._cache[key] = out
        return out

    def dino_match(self, ref, live, box, ref_key=None, min_frac=0.25, min_n=4):
        fr, pr = self.patches(ref, ref_key)
        fl, pl = self.patches(live)
        S = fr @ fl.T
        nn_rl = S.argmax(1)
        nn_lr = S.argmax(0)
        mutual = np.where(nn_lr[nn_rl] == np.arange(len(fr)))[0]
        inb = (pr[:, 0] >= box[0]) & (pr[:, 0] <= box[2]) & (pr[:, 1] >= box[1]) & (pr[:, 1] <= box[3])
        n_box = int(inb.sum())
        if n_box == 0:
            return None, 0.0
        mb = mutual[inb[mutual]]
        frac = len(mb) / n_box
        if len(mb) < min(min_n, n_box) or frac < min_frac:
            return None, float(frac)
        # 전역 상호 대응으로 배율 추정 (중앙값 거리 비)
        if len(mutual) >= 8:
            a, b = pr[mutual], pl[nn_rl[mutual]]
            da = np.linalg.norm(a - np.median(a, 0), axis=1)
            db = np.linalg.norm(b - np.median(b, 0), axis=1)
            sc = float(np.clip(np.median(db) / max(np.median(da), 1e-3), 0.4, 2.5))
        else:
            sc = 1.0
        q = pl[nn_rl[mb]]
        cx, cy = np.median(q[:, 0]), np.median(q[:, 1])
        # 영역 안 대응점이 한곳에 모여 있어야 한다 (흩어지면 엉뚱한 대응)
        spread = float(np.median(np.linalg.norm(q - [cx, cy], axis=1)))
        bw, bh = (box[2] - box[0]) * sc, (box[3] - box[1]) * sc
        if spread > 0.6 * max(bw, bh) + 0.05:
            return None, float(frac)
        return clipb([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2]), float(frac)


_BEFORE = {}


def before_ref(M, it, ref, box, rid):
    """시작 전 장면 + 완료 장면 영역을 그 장면으로 옮긴 상자 (SIFT → DINOv2, 둘 다 실패면 사용 안 함). 전수자 쪽 오프라인 처리."""
    if rid in _BEFORE:
        return _BEFORE[rid]
    p = AI / "server/data/store/skills" / it["sid"] / "reference_frames" / f"{it['step']}_before.jpg"
    out = (None, None)
    if p.is_file():
        im = Image.open(p).convert("RGB")
        im.thumbnail((896, 896))
        b, _ = M.sift_h(ref, im, box)
        if b is None:
            b, _ = M.dino_match(ref, im, box, ref_key=rid)
        if b is not None:
            out = (im, b)
    _BEFORE[rid] = out
    return out


def evaluate(a):
    items = json.loads((OUT / "items.json").read_text(encoding="utf-8"))
    gt = json.loads((OUT / "gt.json").read_text(encoding="utf-8"))
    M = Methods()
    by = {i["id"]: i for i in items}
    refbox = {}
    auto_rows = []
    for it in items:
        if it["kind"] != "ref":
            continue
        ref = load(it["id"])
        auto, sc = M.text(ref, it["name_en"] or it["name"], thr=0.25)
        auto_rows.append({"id": it["id"], "auto": auto, "score": sc, "gt": gt.get(it["id"]), "judge": judge(auto, gt.get(it["id"]))})
        refbox[it["id"]] = gt.get(it["id"]) if a.ref == "gt" else auto
    cases = []      # (case_id, ref_id, live PIL, gt_box)
    for it in items:
        if it["kind"] == "live":
            cases.append((it["id"], it["ref_id"], load(it["id"]), gt.get(it["id"]), "live"))
    for it in items:
        if it["kind"] == "ref":
            ref = load(it["id"])
            for k, kind in enumerate(("shift", "shift2", "persp")):
                im, g = warp(ref, gt.get(it["id"]), kind, seed=k + hash(it["id"]) % 1000)
                cases.append((f"{it['id']}__{kind}", it["id"], im, g, "synth"))
    rows = []
    for cid, rid, live, g, kind in cases:
        it = by[rid]
        ref = load(rid)
        box = refbox[rid]
        r = {"id": cid, "set": kind, "gt": g, "ref_box": box}
        if box is None:     # 참고 장면에서 영역을 정하지 못한 Step → 모든 방식이 그리지 않음
            for m in ("text", "equip", "sift", "dino"):
                r[m], r[m + "_conf"] = None, 0
        else:
            r["text"], r["text_conf"] = M.text(live, it["name_en"] or it["name"])
            r["equip"], r["equip_conf"] = M.equip(ref, live, box, it["equipment_en"] or "device")
            r["sift"], r["sift_conf"] = M.sift_h(ref, live, box)
            r["dino"], r["dino_conf"] = M.dino_match(ref, live, box, ref_key=rid)
            if a.multi:      # 참고 장면 여러 장: 완료 장면 + 시작 전 장면(영역은 완료 장면에서 자동 전파)
                bref, bbox = before_ref(M, it, ref, box, rid)
                if bref is not None:
                    s2, i2 = M.sift_h(bref, live, bbox)
                    if s2 is not None and (r["sift"] is None or i2 > r["sift_conf"]):
                        r["sift"], r["sift_conf"] = s2, i2
                    d2, f2 = M.dino_match(bref, live, bbox, ref_key=rid + "_before")
                    if d2 is not None and (r["dino"] is None or f2 > r["dino_conf"]):
                        r["dino"], r["dino_conf"] = d2, f2
        rows.append(r)
        print(cid, {m: judge(r[m], g) for m in ("text", "equip", "sift", "dino")}, flush=True)
    (OUT / f"eval_{a.ref}{'_multi' if getattr(a, 'multi', False) else ''}.json").write_text(json.dumps({"rows": rows, "auto_ref": auto_rows}, ensure_ascii=False, indent=1),
                                            encoding="utf-8")
    report(rows, auto_rows)


def combos(r):
    s, d, e = r["sift"], r["dino"], r["equip"]
    out = {"text": r["text"], "equip": e, "sift": s, "dino": d,
           "sift>dino": s if s is not None else d,
           "sift>dino>equip": s if s is not None else (d if d is not None else e),
           "dino∩equip": d if (d is not None and e is not None and iou(d, e) > 0.05) else None,
           "sift|dino∩equip": s if s is not None else (d if (d is not None and e is not None and iou(d, e) > 0.05) else None)}
    return out


def report(rows, auto_rows):
    names = list(combos(rows[0]).keys())
    print("\n참고 장면 자동 영역(name_en 검출) vs 정답:",
          {k: sum(x["judge"] == k for x in auto_rows) for k in ("hit", "wrong", "abstain")})
    for st in ("live", "synth"):
        R = [r for r in rows if r["set"] == st]
        vis = [r for r in R if r["gt"] is not None]
        print(f"\n[{st}] {len(R)}장 (작업 위치 보임 {len(vis)}, 안 보임 {len(R) - len(vis)})")
        print(f"{'방식':18s} {'hit':>5s} {'wrong':>6s} {'abstain':>8s}  정밀도(그린 것 중 맞음)")
        for n in names:
            j = [judge(combos(r)[n], r["gt"]) for r in R]
            h, w, ab = j.count("hit"), j.count("wrong"), j.count("abstain")
            print(f"{n:18s} {h:5d} {w:6d} {ab:8d}  {h / max(1, h + w):.2f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="gt", choices=["gt", "auto"])
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--multi", action="store_true", help="시작 전 장면도 참고로")
    a = ap.parse_args()
    if a.report_only:
        d = json.loads((OUT / f"eval_{a.ref}{'_multi' if getattr(a, 'multi', False) else ''}.json").read_text(encoding="utf-8"))
        report(d["rows"], d["auto_ref"])
    else:
        evaluate(a)
