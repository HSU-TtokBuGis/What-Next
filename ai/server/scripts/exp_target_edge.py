"""E30d — 무늬 없는 물체용 윤곽선(에지) chamfer 매칭: 지금 매칭기가 '그리지 않음'인 화면에서 맞게 그리는가.

참고 장면의 작업 위치 주변(상자 1.4배) Canny 에지를 틀로, 수행자 화면 에지의 거리 변환 위에서 크기 0.6~1.6배로 밀어 보며
평균 거리(chamfer)가 가장 작은 자리를 찾는다. 1등이 충분히 작고(thr) 2등 자리(1등과 떨어진 곳)보다 확실히 작을 때만(ratio) 그린다.
세트: E29와 같다 (live 54 + shift·shift2, 정답 상자).

  ai/.venv/Scripts/python server/scripts/exp_target_edge.py --e29 <e29 rows.json>
"""

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp_target_eval import OUT, judge, warp  # noqa: E402

STORE = AI / "server/runs/mobile_store/skills"


def edges(g):
    g = cv2.GaussianBlur(g, (5, 5), 1.2)
    v = float(np.median(g))
    return cv2.Canny(g, int(max(0, 0.66 * v)), int(min(255, 1.33 * v)))


def chamfer(ref_im, box, live_im, scales=np.linspace(0.6, 1.6, 11)):
    rg = cv2.cvtColor(np.asarray(ref_im), cv2.COLOR_RGB2GRAY)
    lg = cv2.cvtColor(np.asarray(live_im), cv2.COLOR_RGB2GRAY)
    rh, rw = rg.shape
    cx, cy = (box[0] + box[2]) / 2 * rw, (box[1] + box[3]) / 2 * rh
    bw, bh = (box[2] - box[0]) * 1.4 * rw, (box[3] - box[1]) * 1.4 * rh
    x0, y0, x1, y1 = int(max(0, cx - bw / 2)), int(max(0, cy - bh / 2)), int(min(rw, cx + bw / 2)), int(min(rh, cy + bh / 2))
    tpl = edges(rg)[y0:y1, x0:x1]
    if tpl.sum() / 255 < 40:
        return None, {"reject": "few_edges"}
    le = edges(lg)
    dt = cv2.distanceTransform(255 - le, cv2.DIST_L2, 3).astype(np.float32)
    dt = np.minimum(dt, 20.0)
    lh, lw = lg.shape
    best = []
    for s in scales:
        t = cv2.resize(tpl, (max(8, int(tpl.shape[1] * s * lw / rw)), max(8, int(tpl.shape[0] * s * lh / rh))), interpolation=cv2.INTER_NEAREST)
        t = (t > 0).astype(np.float32)
        n = t.sum()
        if n < 20 or t.shape[0] >= lh or t.shape[1] >= lw:
            continue
        r = cv2.matchTemplate(dt, t, cv2.TM_CCORR) / n            # 틀 에지 위치의 평균 거리
        _, _, mn, _ = cv2.minMaxLoc(-r)
        score = r[mn[1], mn[0]]
        rr = r.copy()                                             # 2등: 1등 자리에서 틀 크기만큼 떨어진 곳
        hy, hx = t.shape[0], t.shape[1]
        rr[max(0, mn[1] - hy // 2):mn[1] + hy // 2 + 1, max(0, mn[0] - hx // 2):mn[0] + hx // 2 + 1] = np.inf
        second = float(rr.min()) if np.isfinite(rr).any() else 20.0
        best.append((score, second, mn, t.shape, s))
    if not best:
        return None, {"reject": "no_scale"}
    score, second, (mx, my), (th, tw), s = min(best, key=lambda b: b[0])
    # 틀 안에서 원래 상자 위치
    fx0, fy0 = (box[0] * rw - x0) / (x1 - x0), (box[1] * rh - y0) / (y1 - y0)
    fx1, fy1 = (box[2] * rw - x0) / (x1 - x0), (box[3] * rh - y0) / (y1 - y0)
    out = [(mx + fx0 * tw) / lw, (my + fy0 * th) / lh, (mx + fx1 * tw) / lw, (my + fy1 * th) / lh]
    return out, {"score": round(float(score), 3), "ratio": round(float(score / max(second, 1e-3)), 3), "scale": round(float(s), 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--e29", required=True)
    a = ap.parse_args()
    items = {it["id"]: it for it in json.loads((OUT / "items.json").read_text(encoding="utf-8"))}
    gt = json.loads((OUT / "gt.json").read_text(encoding="utf-8"))
    e29 = json.loads(Path(a.e29).read_text(encoding="utf-8"))
    targets = {}
    for sid in {it["sid"] for it in items.values()}:
        sk = json.loads((STORE / sid / "skill.json").read_text(encoding="utf-8"))
        for st, b in sk["steps"].items():
            t = (sk.get("targets") or {}).get((b.get("target") or {}).get("region") or "")
            if t and t.get("status") == "confirmed":
                targets[(sid, st)] = (AI / t["image"], t["box"])
    res = []
    for r in e29:
        it = items[r["id"]]
        path, box = targets[(it["sid"], it["step"])]
        ref = Image.open(path).convert("RGB")
        ref.thumbnail((896, 896))
        im0 = Image.open(OUT / "img" / f"{r['id']}.jpg").convert("RGB")
        im0.thumbnail((896, 896))
        im, g = (im0, gt.get(r["id"])) if r["set"] == "live" else warp(im0, gt.get(r["id"]), r["set"])
        b, d = chamfer(ref, box, im)
        res.append({"id": r["id"], "set": r["set"], "cur": r["cur"], "edge_box": b, **d, "edge": judge(b, g)})
    # 지금 매칭기가 그리지 않은 화면에서만 쓴다고 보고, 기준별로 새로 맞음 / 새로 잘못
    print("기준(score≤, ratio≤) | 새로 맞음 | 새로 잘못 | (cur 안 그림 화면 수)")
    abst = [x for x in res if x["cur"] == "abstain" and x.get("score") is not None]
    for thr, ratio in [(2.0, 0.6), (2.5, 0.6), (3.0, 0.6), (3.0, 0.7), (4.0, 0.7), (99, 1.0)]:
        sel = [x for x in abst if x["score"] <= thr and x["ratio"] <= ratio]
        print(f"({thr}, {ratio}) | {sum(x['edge'] == 'hit' for x in sel)} | {sum(x['edge'] == 'wrong' for x in sel)} | {len(abst)}")
    Path(a.e29).with_name("edge_rows.json").write_text(json.dumps(res, ensure_ascii=False, indent=0), encoding="utf-8")


if __name__ == "__main__":
    main()
