"""E29 — '여기' 상자(작업 위치 영역) 정확도·그리는 비율 올리기. 앱과 같은 참고 상자(전수자 확인 영역)로 E26 세트를 다시 잰다.

  ai/.venv/Scripts/python server/scripts/exp_target_v2.py

방식
  cur      : 현재 ReferenceRegionMatcher (SIFT homography → DINOv2 상자 안 패치 중앙값, 면적 2% 미만은 SIFT만)
  sift+    : CLAHE(명암 보정) + RootSIFT + ratio 0.8 + USAC_MAGSAC — 무늬 적은 물체에서 특징점·대응 늘리기
  dino_aff : DINOv2 패치 상호 최근접 대응 '전체'로 RANSAC 닮음변환(affine partial)을 추정해 상자를 옮김
             (상자 안 패치만 쓰는 cur보다 작은 대상·가려진 대상에 강함, 기하 검증으로 엉뚱한 대응 제거)
  조합      : sift+ → dino_aff → (cur의 dino 중앙값) …
세트: live 54장(같은 영상 다른 시각, 사람 정답) + 각 장의 시점 변형 shift·shift2 (정답도 변형).
판정: E26과 같다 (예측 중심이 정답 상자 ±15% 안 = hit, 빗나감·안 보이는데 그림 = wrong, 안 그림 = abstain).
"""

import io
import json
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp_target_eval import OUT, judge, warp  # noqa: E402
from whatnext.target_match import ReferenceRegionMatcher, _clip, _open  # noqa: E402

STORE = AI / "server/runs/mobile_store/skills"


class Plus(ReferenceRegionMatcher):
    """후보 방식들을 같은 캐시 위에서 계산한다."""

    def __init__(self, dino_model):
        super().__init__(dino_model)
        self.clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
        self.sift5 = cv2.SIFT_create(nfeatures=5000, contrastThreshold=0.02)
        self._ref2 = {}

    def _gray(self, im):
        return self.clahe.apply(cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY))

    @staticmethod
    def _root(des):
        if des is None:
            return None
        des = des / (np.abs(des).sum(1, keepdims=True) + 1e-7)
        return np.sqrt(des).astype(np.float32)

    def ref2(self, path):
        if path not in self._ref2:
            im = _open(path)
            kp, des = self.sift5.detectAndCompute(self._gray(im), None)
            self._ref2[path] = {"size": im.size, "kp": np.float32([k.pt for k in kp]) if kp else np.zeros((0, 2), np.float32),
                                "des": self._root(des), "img": im}
        return self._ref2[path]

    def sift_plus(self, path, live, box, min_inl=15, local=None, plus=True):
        ref = self.ref2(path) if plus else self._ref_feats(str(path))
        if ref["des"] is None or len(ref["kp"]) < 8:
            return None, {}
        if local:                                     # 상자 주변 특징점만 → 물체에 붙은 변환 (배경이 아니라)
            cx, cy = (box[0] + box[2]) / 2 * ref["size"][0], (box[1] + box[3]) / 2 * ref["size"][1]
            hw = max((box[2] - box[0]) * local, 0.3) / 2 * ref["size"][0]
            hh = max((box[3] - box[1]) * local, 0.3) / 2 * ref["size"][1]
            sel = (np.abs(ref["kp"][:, 0] - cx) <= hw) & (np.abs(ref["kp"][:, 1] - cy) <= hh)
            if sel.sum() < 8:
                return None, {"local_kp": int(sel.sum())}
            ref = {**ref, "kp": ref["kp"][sel], "des": ref["des"][sel]}
        if plus:
            kb, db = self.sift5.detectAndCompute(self._gray(live), None)
            db = self._root(db)
        else:
            kb, db = self.sift.detectAndCompute(cv2.cvtColor(np.asarray(live), cv2.COLOR_RGB2GRAY), None)
        if db is None or len(kb) < 8:
            return None, {}
        m = cv2.BFMatcher(cv2.NORM_L2).knnMatch(ref["des"], db, k=2)
        good = [x[0] for x in m if len(x) == 2 and x[0].distance < (0.8 if plus else 0.75) * x[1].distance]
        if len(good) < min_inl:
            return None, {"inliers": len(good)}
        pa = ref["kp"][[g.queryIdx for g in good]].reshape(-1, 1, 2)
        pb = np.float32([kb[g.trainIdx].pt for g in good]).reshape(-1, 1, 2)
        H, mask = cv2.findHomography(pa, pb, cv2.USAC_MAGSAC if plus else cv2.RANSAC, 6.0)
        inl = int(mask.sum()) if mask is not None else 0
        if H is None or inl < min_inl:
            return None, {"inliers": inl}
        return self._project(H, ref["size"], live.size, box, inl)

    @staticmethod
    def _project(H, rsize, lsize, box, inl):
        rw, rh = rsize
        bp = [box[0] * rw, box[1] * rh, box[2] * rw, box[3] * rh]
        q = cv2.perspectiveTransform(np.float32([[bp[0], bp[1]], [bp[2], bp[1]], [bp[2], bp[3]], [bp[0], bp[3]]]).reshape(-1, 1, 2),
                                     H).reshape(-1, 2)
        if not cv2.isContourConvex(q.astype(np.float32)):
            return None, {"inliers": inl, "reject": "non_convex"}
        lw, lh = lsize
        out = [q[:, 0].min() / lw, q[:, 1].min() / lh, q[:, 0].max() / lw, q[:, 1].max() / lh]
        ar, al = (box[2] - box[0]) * (box[3] - box[1]), (out[2] - out[0]) * (out[3] - out[1])
        if ar <= 0 or not (0.1 < al / ar < 10):
            return None, {"inliers": inl, "reject": "scale"}
        return _clip(out), {"inliers": inl}

    def dino_affine(self, path, live, box, min_inl=12, min_ratio=0.3, long=448):
        """대응 전체 → RANSAC 닮음변환. 상자 근처 대응을 더 믿도록 상자 주변(2배) 대응이 4개 이상일 때만."""
        ref = self._ref_feats(str(path))
        if ref["patch"] is None:
            return None, {}
        fr, pr = ref["patch"]
        fl, pl = self._patches(live, long=long)
        S = fr @ fl.T
        nn_rl, nn_lr = S.argmax(1), S.argmax(0)
        mutual = np.where(nn_lr[nn_rl] == np.arange(len(fr)))[0]
        if len(mutual) < min_inl:
            return None, {"n": int(len(mutual))}
        a = pr[mutual].astype(np.float32)
        b = pl[nn_rl[mutual]].astype(np.float32)
        M, mask = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=0.04, maxIters=2000, confidence=0.99)
        if M is None:
            return None, {"n": int(len(mutual))}
        inl = int(mask.sum())
        ratio = inl / len(mutual)
        cx, cy, bw, bh = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, box[2] - box[0], box[3] - box[1]
        near = (np.abs(a[:, 0] - cx) < bw + 0.1) & (np.abs(a[:, 1] - cy) < bh + 0.1)
        n_near = int((mask.ravel().astype(bool) & near).sum())
        scale = float(np.sqrt(abs(np.linalg.det(M[:, :2]))))
        d = {"inliers": inl, "ratio": round(ratio, 3), "near": n_near, "scale": round(scale, 3)}
        if inl < min_inl or ratio < min_ratio or n_near < 4 or not (0.4 < scale < 2.5):
            return None, {**d, "reject": "weak"}
        corners = np.float32([[box[0], box[1]], [box[2], box[1]], [box[2], box[3]], [box[0], box[3]]])
        q = corners @ M[:, :2].T + M[:, 2]
        out = [q[:, 0].min(), q[:, 1].min(), q[:, 0].max(), q[:, 1].max()]
        if out[2] <= 0 or out[3] <= 0 or out[0] >= 1 or out[1] >= 1:
            return None, {**d, "reject": "outside"}
        return _clip(out), d


def main():
    from whatnext.fewshot import DinoEmbedder
    items = json.loads((OUT / "items.json").read_text(encoding="utf-8"))
    gt = json.loads((OUT / "gt.json").read_text(encoding="utf-8"))
    dino = DinoEmbedder(AI / "models/dinov2-base")
    M = Plus(dino.model)
    targets = {}
    for sid in {it["sid"] for it in items}:
        sk = json.loads((STORE / sid / "skill.json").read_text(encoding="utf-8"))
        for st, b in sk["steps"].items():
            t = (sk.get("targets") or {}).get((b.get("target") or {}).get("region") or "")
            if t and t.get("status") == "confirmed":
                targets[(sid, st)] = (str(AI / t["image"]), t["box"])
    rows, lat = [], {}
    for it in items:
        if it["kind"] != "live" or (it["sid"], it["step"]) not in targets:
            continue
        path, box = targets[(it["sid"], it["step"])]
        im0 = Image.open(OUT / "img" / f"{it['id']}.jpg").convert("RGB")
        im0.thumbnail((896, 896))
        for kind in ("live", "shift", "shift2"):
            if kind == "live":
                im, g = im0, gt.get(it["id"])
            else:
                im, g = warp(im0, gt.get(it["id"]), kind)
            pred = {}
            for name, fn in (("cur", lambda: M.locate(path, box, im)),
                             ("sift+", lambda: M.sift_plus(path, im, box)),
                             ("dino_aff", lambda: M.dino_affine(path, im, box)),
                             ("sift_loc", lambda: M.sift_plus(path, im, box, local=2.0, plus=False, min_inl=12)),
                             ("sift+_loc", lambda: M.sift_plus(path, im, box, local=2.0, min_inl=12)),
                             ("sift+_loc3", lambda: M.sift_plus(path, im, box, local=3.0, min_inl=15))):
                t0 = time.perf_counter()
                b, d = fn()
                lat.setdefault(name, []).append((time.perf_counter() - t0) * 1000)
                pred[name] = {"box": b, "detail": {k: v for k, v in (d or {}).items() if k != "sift" and k != "dino"},
                              "judge": judge(b, g)}
            rows.append({"id": it["id"], "set": kind, "small": (box[2] - box[0]) * (box[3] - box[1]) < 0.02, "gt_null": g is None,
                         **{k: v["judge"] for k, v in pred.items()}, "pred": pred})
        print(it["id"], {k: rows[-3][k] for k in ("cur", "sift+", "sift+_loc")}, flush=True)
    out = AI / "server/runs" / time.strftime("e29_target_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=0, default=str), encoding="utf-8")

    def chain(r, names):
        for n in names:
            if r[n] != "abstain":
                return r[n]
        return "abstain"
    policies = {"cur": ["cur"], "sift+": ["sift+"], "dino_aff": ["dino_aff"], "dino_aff644": ["dino_aff644"],
                "sift+ → dino_aff": ["sift+", "dino_aff"], "sift+ → cur": ["sift+", "cur"],
                "sift+ → dino_aff → cur": ["sift+", "dino_aff", "cur"], "cur → dino_aff": ["cur", "dino_aff"],
                "sift_loc": ["sift_loc"], "sift+_loc": ["sift+_loc"], "sift+_loc3": ["sift+_loc3"],
                "sift+_loc → cur": ["sift+_loc", "cur"], "sift_loc → cur": ["sift_loc", "cur"],
                "sift+_loc → dino_aff": ["sift+_loc", "dino_aff"], "sift+_loc3 → cur": ["sift+_loc3", "cur"],
                "cur → sift+_loc": ["cur", "sift+_loc"]}
    lines = ["방식 | 세트 | 맞음 | 잘못 | 안 그림 | 정밀도", "---|---|---|---|---|---"]
    for name, seq in policies.items():
        for st in ("live", "shift", "shift2"):
            R = [r for r in rows if r["set"] == st]
            j = [chain(r, seq) for r in R]
            h, w, a = j.count("hit"), j.count("wrong"), j.count("abstain")
            lines.append(f"{name} | {st} | {h} | {w} | {a} | {h / max(1, h + w):.2f}")
    lines.append("")
    lines.append("지연 p50 (ms): " + ", ".join(f"{k} {statistics.median(v):.0f}" for k, v in lat.items()))
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print("out:", out)


if __name__ == "__main__":
    main()
