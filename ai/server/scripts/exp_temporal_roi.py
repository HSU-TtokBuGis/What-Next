"""E4 — 시간 상태(깜빡임 멈춤 s07, 추출 멈춤 s09)를 recent window ROI 신호로 판정할 수 있는가 + 손떨림 보정 효과.

  ai/.venv/Scripts/python server/scripts/exp_temporal_roi.py

데이터: 전수자 영상(손에 든 촬영)에서 3 s @ 4 fps window. 정답 구간은 v1 Gemini 관찰 + v2 수동 프레임 대조(Procedure evidence).
  blink   : 30–50 s (깜빡임, in_progress)     steady : 143–151 s (켜짐 유지, complete — 추출 후 대기)
  flowing : 72–138 s (추출 중, in_progress)    stopped: 143–150.5 s (추출 끝, complete)
ROI: window 첫 frame에서 GDINO로 기준 물체를 찾아 상대 영역 (좌표 하드코딩 없음).
  s07: 'round button' box 자체 / s09: 'cup' 기준 위쪽 띠(추출구~컵 입구 사이 커피 줄기)
조건: raw(보정 없음) vs stab(phase correlation 보정) × 원본 / 추가 손떨림(±2.5% 무작위 이동, 수행자 휴대 촬영 가정)
"""

import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
from whatnext.gdino_detector import GroundingDinoDetector  # noqa: E402
from whatnext.temporal import blink_features, estimate_shifts, flicker_features, indicator_box, motion_features, stabilized_crops  # noqa: E402

VIDEO = AI / "test/inputs/test1_nespressoMachine.mp4"
W, H, FPS, WIN = 540, 960, 4, 3.0
OUT = AI / "server/runs" / time.strftime("exp_e4_temporal_%Y%m%d_%H%M%S")


def load_frames():
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(VIDEO), "-vf", f"fps={FPS},scale={W}:{H}", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    n = len(raw) // (W * H * 3)
    return np.frombuffer(raw[: n * W * H * 3], np.uint8).reshape(n, H, W, 3)


def jitter(frames, rng, amp=0.025):
    """수행자 손떨림 가정: frame마다 무작위 translation(±amp·긴 변) + 약한 노출 변화."""
    out = []
    for f in frames:
        dx, dy = rng.integers(-int(amp * H), int(amp * H) + 1, 2)
        g = np.roll(np.roll(f.astype(np.float32), dy, 0), dx, 1) * rng.uniform(0.97, 1.03)
        out.append(np.clip(g, 0, 255))
    return out


def roi_for(det, rgb0, kind):
    img = Image.fromarray(rgb0.astype(np.uint8))
    if kind == "blink":
        dets, _ = det.detect(img, ["round button"])
        d = max(dets, key=lambda x: x.score, default=None)
        if d is None:
            return None
        return d.box                                                       # 버튼 영역 전체 (표시등 위치는 몰라도 된다)
    dets, _ = det.detect(img, ["cup"])
    d = max(dets, key=lambda x: x.score, default=None)
    if d is None:
        return None
    x0, y0, x1, y1 = d.box
    w = x1 - x0
    return (x0 + 0.3 * w, max(0, y0 - 0.45 * w), x1 - 0.3 * w, y0 + 0.15 * w)  # 컵 입구 위 줄기 띠


def main():
    OUT.mkdir(parents=True)
    frames = load_frames()
    det = GroundingDinoDetector(AI / "models/grounding-dino-tiny")
    rng = np.random.default_rng(0)
    segs = {"blink": [("in_progress", 30, 50), ("complete", 143, 151)],
            "flow": [("in_progress", 72, 138), ("complete", 143, 150.5)]}
    rows = []
    n_win = int(WIN * FPS)
    for kind, parts in segs.items():
        for label, a, b in parts:
            t = a
            while t + WIN <= b:
                i0 = int(t * FPS)
                win = list(frames[i0:i0 + n_win])
                roi = roi_for(det, win[0], kind)
                for shake in ("orig", "jitter"):
                    fr = win if shake == "orig" else jitter(win, rng)
                    grays = [np.asarray(Image.fromarray(np.asarray(f, np.uint8)).convert("L"), np.float32) for f in fr]
                    if roi is None:
                        rows.append({"kind": kind, "label": label, "t": t, "shake": shake, "roi": None})
                        continue
                    sh = estimate_shifts(grays)
                    zero = [(0.0, 0.0, 1.0)] * len(grays)
                    for mode, s in (("raw", zero), ("stab", sh)):
                        crops = stabilized_crops(grays, roi, s)
                        f = {**(blink_features(crops) or {}), **(flicker_features(crops) or {})} if kind == "blink" else motion_features(crops)
                        rows.append({"kind": kind, "label": label, "t": t, "shake": shake, "mode": mode,
                                     "roi": [round(v, 1) for v in roi], "feat": f,
                                     "max_shift": round(max(np.hypot(x, y) for x, y, _ in sh), 1)})
                t += 1.0
    (OUT / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")
    summary = summarize(rows)
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print("→", OUT)


def auc(pos, neg):
    """pos가 neg보다 클 확률."""
    if not pos or not neg:
        return None
    return round(sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg)), 3)


def summarize(rows):
    out = {}
    for kind, key, pos_label in (("blink", "amplitude", "in_progress"), ("blink", "flicker_p99", "in_progress"),
                                 ("blink", "flicker_p90", "in_progress"),
                                 ("flow", "energy", "in_progress")):
        for shake in ("orig", "jitter"):
            for mode in ("raw", "stab"):
                r = [x for x in rows if x["kind"] == kind and x["shake"] == shake and x.get("mode") == mode and x["feat"]]
                pos = [x["feat"][key] for x in r if x["label"] == pos_label]
                neg = [x["feat"][key] for x in r if x["label"] != pos_label]
                out[f"{kind}.{key}.{shake}.{mode}"] = {
                    "auc_in_progress_higher": auc(pos, neg), "n_pos": len(pos), "n_neg": len(neg),
                    "pos_p10_p50": [round(float(np.percentile(pos, q)), 2) for q in (10, 50)] if pos else None,
                    "neg_p50_p90": [round(float(np.percentile(neg, q)), 2) for q in (50, 90)] if neg else None}
    out["roi_missing"] = sum(1 for x in rows if x.get("roi") is None)
    return out


if __name__ == "__main__":
    main()
