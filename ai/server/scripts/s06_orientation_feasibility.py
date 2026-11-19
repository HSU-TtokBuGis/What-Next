"""s06 orientation feasibility (구현 아님) — reference 기준 'pivot → 움직이는 부품' 상대 방향만으로 상태가 분리되는가.

  ai/.venv/Scripts/python server/scripts/s06_orientation_feasibility.py detect    # GDINO query별 detection 수집 (dev only)
  ai/.venv/Scripts/python server/scripts/s06_orientation_feasibility.py analyze   # pivot 방식별 angle 분포 · boundary 분석

- 데이터: development만 (expert-video s06_expert_v1 + 새 촬영 s06_nohand_state_v1). regression 6장은 읽지 않는다.
- geometry 함수는 범용 (reference box, pivot, part box → 각도). Step 의미(시계 위치 라벨 등)는 CONFIG/metadata에만.
- 각도 규약: clock_deg = 12시 방향에서 시계방향 각도 (3시=90, 6시=180, 9시=270). 화면 좌표 기준.
- 새 모델·패키지 없음. ObjectOrientationVerifier·spec·router는 만들지 않는다.
"""

import json
import math
import statistics
import sys
import time
from dataclasses import asdict
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
from whatnext.verifiers.spatial_relation import _load_image  # noqa: E402

CONFIG = {
    "reference_query": "coffee machine",
    "part_queries": ["lever", "handle", "dial", "knob"],
    "candidate_threshold": 0.2, "input_max_edge": 1024,
    # 부품 box 선택 (reference 폭 단위). 움직이는 부품 = 작은 box, pivot 부품 = 큰 원형 box
    "moving_part": {"queries": ["lever", "handle"], "width_ratio": [0.08, 0.40]},
    "pivot_part": {"queries": ["dial", "knob", "lever"], "width_ratio": [0.55, 0.98]},
    "region_y_max": -0.4,      # reference 아랫변 기준, 이보다 위쪽(상단부)만
}
DEV_SETS = {
    "expert_video": AI / "server/data/dev/s06_expert_v1",
    "new_capture": AI / "server/data/dev/s06_nohand_state_v1",
}
# 실험 metadata: dev 프레임 → 시계 위치 상태 (expert-video는 annotation note의 기록 기준, 애매/가림은 제외 표시)
EXPERT_CLOCK = {
    "s06dev_t009_00": (5, "no_hand"), "s06dev_t010_00": (5, "hand_near"), "s06dev_t161_50": (5, "no_hand"),
    "s06dev_t163_00": (5, "no_hand"), "s06dev_t022_75": (6, "hand_on_head"),
    "s06dev_t023_50": (6.5, "hand_on_lever"), "s06dev_t024_50": (7, "hand_on_lever"), "s06dev_t025_50": (8, "hand_on_lever"),
    "s06dev_t026_75": (9, "hand_on_lever"),           # 9시 근처지만 손이 잡고 있음 (GT INCOMPLETE, 각도 분석에서는 별도)
    "s06dev_t027_25": (9, "hand_near"), "s06dev_t030_00": (9, "hand_near"),
    **{f"s06dev_t{t}": (9, "no_hand") for t in ("040_00", "060_00", "100_00", "140_00", "150_00", "152_50")},
}
EXPERT_EXCLUDED = {"s06dev_t012_00": "손으로 여는 중 (각도 불명확)", "s06dev_t015_00": "헤드 열림", "s06dev_t021_50": "레버 가림",
                   "s06dev_t022_00": "레버 가림", "s06dev_t153_00": "손 접근 (애매)", "s06dev_t153_25": "레버 가림",
                   "s06dev_t154_00": "손이 레버 덮음", "s06dev_t155_00": "손으로 돌리는 중 (각도 불명확)",
                   "s06dev_t156_00": "손으로 돌리는 중", "s06dev_t156_50": "헤드 들림", "s06dev_t158_00": "헤드 열림"}
NEW_CLOCK = {"unlocked_5oclock": 5, "unlocked_6oclock": 6, "unlocked_7oclock": 7, "unlocked_8oclock": 8, "locked_9oclock": 9}


def run_dir(kind):
    out = AI / "server/runs" / time.strftime(f"s06_orientation_{kind}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    return out


def latest(kind):
    return sorted((AI / "server/runs").glob(f"s06_orientation_{kind}_*"))[-1]


def frames():
    rows = []
    a = json.loads((DEV_SETS["expert_video"] / "annotations.json").read_text(encoding="utf-8"))["samples"]
    for s in a:
        clock, hand = EXPERT_CLOCK.get(s["frame_id"], (None, None))
        rows.append({"id": s["frame_id"], "source": "expert_video", "path": str(DEV_SETS["expert_video"] / s["image"]),
                     "gt": s["label"], "clock": clock, "hand": hand, "excluded": EXPERT_EXCLUDED.get(s["frame_id"])})
    a = json.loads((DEV_SETS["new_capture"] / "annotations.json").read_text(encoding="utf-8"))["samples"]
    for s in a:
        rows.append({"id": s["image_id"], "source": "new_capture", "path": str(DEV_SETS["new_capture"] / s["image"]),
                     "gt": s["label"], "clock": NEW_CLOCK[s["subtype"]], "hand": "no_hand", "excluded": None})
    return rows


# ---------------------------------------------------------------- generic geometry
def rel_box(box, ref):
    """box → reference 폭 단위 좌표 (x: ref 왼쪽 변 원점, y: ref 아랫변 원점)."""
    rw = ref[2] - ref[0]
    return [(box[0] - ref[0]) / rw, (box[1] - ref[3]) / rw, (box[2] - ref[0]) / rw, (box[3] - ref[3]) / rw]


def center(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def clock_deg(pivot, point, y_scale=1.0):
    """pivot → point 방향. 12시=0, 시계방향 증가 (화면 좌표, y 아래 +). y_scale: 원근으로 눌린 원을 펴는 배율."""
    dx, dy = point[0] - pivot[0], (point[1] - pivot[1]) * y_scale
    return math.degrees(math.atan2(dx, -dy)) % 360, math.hypot(dx, dy)


# ---------------------------------------------------------------- detect
def detect():
    from whatnext.gdino_detector import GroundingDinoDetector
    out = run_dir("detect")
    det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=CONFIG["candidate_threshold"],
                                text_threshold=CONFIG["candidate_threshold"])
    rows = []
    for f in frames():
        img = _load_image(f["path"], CONFIG["input_max_edge"])
        res = {}
        for q in [CONFIG["reference_query"]] + CONFIG["part_queries"]:
            dets, _ = det.detect(img, [q])        # query별 단독 호출 (label 간 경쟁 없음)
            res[q] = [asdict(d) for d in dets if d.label == q]
        rows.append({**f, "image_size": list(img.size), "detections": res})
    (out / "detections.json").write_text(json.dumps({"config": CONFIG, "rows": rows}, ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf-8")
    print(out)


# ---------------------------------------------------------------- analyze
def pick(dets, queries, wr, ref, y_max):
    cands = []
    for q in queries:
        for d in dets.get(q, []):
            r = rel_box(d["box"], ref)
            w = r[2] - r[0]
            if wr[0] <= w <= wr[1] and center(r)[1] <= y_max:
                cands.append({**d, "rel": r, "wr": w, "query": q})
    return sorted(cands, key=lambda c: -c["score"]), cands


def dist(xs):
    xs = [x for x in xs if x is not None]
    return {"n": len(xs), "min": round(min(xs), 1), "median": round(statistics.median(xs), 1), "max": round(max(xs), 1)} if xs else {"n": 0}


def analyze():
    src = latest("detect")
    data = json.loads((src / "detections.json").read_text(encoding="utf-8"))
    rows = data["rows"]
    out = run_dir("analyze")
    report = {"detect_run": src.name, "n_images": len(rows), "by_source": {}, "detection": {}, "frames": []}
    # 1) detectability (query별)
    for q in [CONFIG["reference_query"]] + CONFIG["part_queries"]:
        scores = [max((d["score"] for d in r["detections"][q]), default=None) for r in rows]
        multi = sum(len(r["detections"][q]) > 1 for r in rows)
        report["detection"][q] = {"rate": round(sum(s is not None for s in scores) / len(rows), 3),
                                  "top_score": dist([s for s in scores if s is not None]), "images_with_multiple": multi}
    # 2) 프레임별 geometry
    feats = []
    for r in rows:
        refs = r["detections"][CONFIG["reference_query"]]
        ref = max(refs, key=lambda d: d["score"]) if refs else None
        fr = {k: r[k] for k in ("id", "source", "gt", "clock", "hand", "excluded")}
        if ref is None:
            fr["status"] = "no_reference"
            feats.append(fr)
            continue
        rb = ref["box"]
        mv, mv_all = pick(r["detections"], CONFIG["moving_part"]["queries"], CONFIG["moving_part"]["width_ratio"], rb,
                          CONFIG["region_y_max"])
        pv, _ = pick(r["detections"], CONFIG["pivot_part"]["queries"], CONFIG["pivot_part"]["width_ratio"], rb,
                     CONFIG["region_y_max"])
        fr.update(ref_score=round(ref["score"], 3), ref_hw=round((rb[3] - rb[1]) / (rb[2] - rb[0]), 3),
                  n_moving_candidates=len(mv_all))
        fr["moving"] = {"score": round(mv[0]["score"], 3), "query": mv[0]["query"], "rel": [round(v, 3) for v in mv[0]["rel"]]} if mv else None
        fr["pivot"] = {"score": round(pv[0]["score"], 3), "query": pv[0]["query"], "rel": [round(v, 3) for v in pv[0]["rel"]]} if pv else None
        feats.append(fr)
    # 3) A3 fixed normalized pivot: expert-video 9시 no_hand 프레임의 pivot-part box 중심 평균 (dev 전용)
    a3_src = [f for f in feats if f.get("pivot") and f["source"] == "expert_video" and not f["excluded"]]
    pc = [center(f["pivot"]["rel"]) for f in a3_src]
    fixed = (statistics.mean(p[0] for p in pc), statistics.mean(p[1] for p in pc)) if pc else None
    pivot_spread = {"x": dist([p[0] for p in pc]), "y": dist([p[1] for p in pc]),
                    "y_scale_dial_h_over_w": dist([(f["pivot"]["rel"][3] - f["pivot"]["rel"][1]) / (f["pivot"]["rel"][2] - f["pivot"]["rel"][0]) for f in a3_src])}
    for f in feats:
        if not f.get("moving"):
            continue
        mc = center(f["moving"]["rel"])
        if f.get("pivot"):
            p = f["pivot"]["rel"]
            ys = (p[2] - p[0]) / max(p[3] - p[1], 1e-6)            # 타원 → 원 (높이를 폭에 맞춤)
            f["A2_deg"], f["A2_r"] = [round(v, 2) for v in clock_deg(center(p), mc)]
            f["A2c_deg"], f["A2c_r"] = [round(v, 2) for v in clock_deg(center(p), mc, ys)]
        if fixed:
            f["A3_deg"], f["A3_r"] = [round(v, 2) for v in clock_deg(fixed, mc)]
    report["frames"] = feats
    report["A3_fixed_pivot"] = {"pivot_rel": [round(v, 3) for v in fixed] if fixed else None, "from_n": len(pc), "spread": pivot_spread}
    # 4) 상태별 분포 (분석 대상: 제외 아님 + clock 있음)
    use = [f for f in feats if f.get("clock") is not None and not f.get("excluded")]
    by = {}
    for f in use:
        for m in ("A2_deg", "A2c_deg", "A3_deg"):
            for key in ("all", f["source"]):
                by.setdefault(m, {}).setdefault(key, {}).setdefault(str(f["clock"]), []).append(f.get(m))
    report["angle_by_state"] = {m: {k: {c: dist(v) for c, v in sorted(d.items(), key=lambda kv: float(kv[0]))} for k, d in mv.items()}
                                for m, mv in by.items()}
    report["moving_part_detect_rate_on_analysis_frames"] = {
        "all": round(sum(bool(f.get("moving")) for f in use) / len(use), 3),
        **{s: round(sum(bool(f.get("moving")) for f in use if f["source"] == s) / max(1, sum(f["source"] == s for f in use)), 3)
           for s in DEV_SETS}}
    report["pivot_part_detect_rate_on_analysis_frames"] = round(sum(bool(f.get("pivot")) for f in use) / len(use), 3)
    # 5) boundary: locked(9시, 손이 레버를 잡지 않음) vs unlocked(5–8시) — 단일 하한 각도 b: deg ≥ b → locked
    report["boundary"] = {}
    for m in ("A2_deg", "A2c_deg", "A3_deg"):
        pos = [f for f in use if f["clock"] == 9 and f["hand"] != "hand_on_lever"]
        neg = [f for f in use if f["clock"] < 9]
        best = None
        for b in range(180, 330):
            fl = sum(1 for f in neg if f.get(m) is not None and f[m] >= b)
            rec = sum(1 for f in pos if f.get(m) is not None and f[m] >= b) / len(pos)
            cand = (fl, -rec, b)
            if best is None or cand < best[0]:
                best = (cand, {"boundary_deg": b, "false_locked": fl, "n_neg": len(neg), "locked_recall": round(rec, 3),
                               "n_pos": len(pos), "missing_angle_pos": sum(f.get(m) is None for f in pos),
                               "missing_angle_neg": sum(f.get(m) is None for f in neg)})
        report["boundary"][m] = best[1]
        neg8 = [f[m] for f in neg if f["clock"] >= 7 and f.get(m) is not None]
        pos9 = [f[m] for f in pos if f.get(m) is not None]
        report["boundary"][m]["max_unlocked_7_8"] = max(neg8) if neg8 else None
        report["boundary"][m]["min_locked_9"] = min(pos9) if pos9 else None
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)


if __name__ == "__main__":
    {"detect": detect, "analyze": analyze}[sys.argv[1]]()
