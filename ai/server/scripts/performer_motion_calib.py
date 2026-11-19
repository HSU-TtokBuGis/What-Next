"""HANDHELD motion calibration report — HANDHELD_IDLE vs MANIPULATION motion metric 분포 비교.

  ai/.venv/Scripts/python server/scripts/performer_motion_calib.py <events.jsonl> [--out report.json]

입력: performer_server --experiment-log 의 events.jsonl (debug UI [IDLE 측정]/[작업 측정] 구간의 motion_sample)
      또는 motion_offline_eval.js 출력 (synthetic / 녹화 시퀀스). 둘 다 같은 schema.

질문: "손떨림과 실제 작업 움직임을 현재 metric으로 구별할 수 있는가?"
  - metric별 분위수 (P10 … P99)와 분리도 (AUC = P(작업 sample 값 > IDLE sample 값), IDLE P95 vs 작업 P10/P25)
  - 단일 threshold 후보: IDLE 통과율과 작업 차단율의 균형(balanced accuracy) 최대 지점 — 자동 적용하지 않는다
  - gate 비교: 같은 sample에서 STRICT gate와 HANDHELD gate가 열렸는가 → Handheld Blocking Rate / 작업 중 gate 열림 비율
  - truth_moving(synthetic)이 있으면 작업 구간 중 "실제로 움직이는 sample"만 따로 본다
"""

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

METRICS = ("raw_global_diff", "aligned_global_diff", "shift_mag", "mean_grid_diff", "max_grid_diff", "cell_max_eff",
           "roi_diff", "anchor_grid_max", "exposure_like_global_change", "strict_diff", "strict_block_diff")
PCTS = (10, 25, 50, 75, 90, 95, 99)
IDLE, MANIP = "HANDHELD_IDLE", "MANIPULATION"
MATERIAL = ("MANIPULATION", "LARGE_CAMERA_MOVE")


def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p / 100
    lo, hi = int(k), min(len(xs) - 1, int(k) + 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 4)


def auc(neg, pos):
    """P(pos > neg) + 0.5 P(=) — Mann-Whitney. 1.0 = 완전 분리, 0.5 = 구별 불가."""
    if not neg or not pos:
        return None
    allv = sorted([(v, 0) for v in neg] + [(v, 1) for v in pos])
    ranks, i = {}, 0
    rank_sum = 0.0
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and allv[j + 1][0] == allv[i][0]:
            j += 1
        r = (i + j) / 2 + 1
        rank_sum += sum(r for k in range(i, j + 1) if allv[k][1] == 1)
        i = j + 1
    n1, n0 = len(pos), len(neg)
    return round((rank_sum - n1 * (n1 + 1) / 2) / (n1 * n0), 4)


def best_threshold(neg, pos):
    if not neg or not pos:
        return None
    cands = sorted(set(neg + pos))
    best = None
    for t in cands:
        idle_pass = sum(v <= t for v in neg) / len(neg)
        catch = sum(v > t for v in pos) / len(pos)
        ba = (idle_pass + catch) / 2
        if best is None or ba > best["balanced_accuracy"] + 1e-12:
            best = {"threshold": round(t, 4), "idle_pass_rate": round(idle_pass, 3), "manipulation_catch_rate": round(catch, 3),
                    "balanced_accuracy": round(ba, 3)}
    return best


def load(path):
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


def label_samples(recs):
    """motion_sample → label. sample의 calib_label 우선, 없으면 calibration_start~end 구간 (session별)."""
    cur, out = {}, defaultdict(list)
    for r in recs:
        sid = r.get("session_id")
        if r.get("type") == "calibration_start":
            cur[sid] = r.get("label")
        elif r.get("type") == "calibration_end":
            cur.pop(sid, None)
        elif r.get("type") == "motion_sample":
            lab = r.get("calib_label") or cur.get(sid)
            if lab:
                out[lab].append(r)
    return out


def gate_stats(xs):
    if not xs:
        return None
    n = len(xs)
    res = {"samples": n}
    for g in ("strict", "handheld"):
        vals = [x.get(f"{g}_gate_open") for x in xs if x.get(f"{g}_gate_open") is not None]
        res[f"{g}_gate_open_rate"] = round(sum(vals) / len(vals), 3) if vals else None
    res["handheld_class_material_rate"] = round(sum(x.get("classification") in MATERIAL for x in xs) / n, 3)
    res["strict_moving_rate"] = round(sum(x.get("strict_state") == "MOVING" for x in xs) / n, 3) if any(x.get("strict_state") for x in xs) else None
    res["classification"] = {c: round(sum(x.get("classification") == c for x in xs) / n, 3)
                             for c in ("VERY_STABLE", "HANDHELD_OK", "MANIPULATION", "LARGE_CAMERA_MOVE")}
    trig = [x for x in xs if x.get("check_triggered")]
    res["checks_triggered"] = len(trig)
    ts = [x.get("t_ms") for x in xs if x.get("t_ms") is not None]
    if len(ts) > 1:
        res["checks_per_min"] = round(len(trig) / max((max(ts) - min(ts)) / 60000, 1e-9), 2)
    return res


def first_open_ms(xs, key):
    if not xs:
        return None
    t0 = xs[0].get("t_ms")
    for x in xs:
        if x.get(key):
            return x.get("t_ms") - t0
    return None


def report(recs):
    by = label_samples(recs)
    idle, manip = by.get(IDLE, []), by.get(MANIP, [])
    manip_moving = [x for x in manip if x.get("truth_moving") is True]
    out = {"n_samples": {k: len(v) for k, v in by.items()}, "distributions": {}, "separation": {}, "gates": {}}
    if manip_moving:
        out["n_samples"]["MANIPULATION(truth_moving)"] = len(manip_moving)
    groups = {IDLE: idle, MANIP: manip}
    if manip_moving:
        groups["MANIPULATION(truth_moving)"] = manip_moving
    for g, xs in groups.items():
        out["distributions"][g] = {m: {f"P{p}": pct([x[m] for x in xs if x.get(m) is not None], p) for p in PCTS}
                                   for m in METRICS if any(x.get(m) is not None for x in xs)}
    pos = manip_moving or manip
    for m in METRICS:
        a = [x[m] for x in idle if x.get(m) is not None]
        b = [x[m] for x in pos if x.get(m) is not None]
        if not a or not b:
            continue
        out["separation"][m] = {"auc": auc(a, b), "idle_P95": pct(a, 95), "manip_P10": pct(b, 10), "manip_P25": pct(b, 25),
                                "idle_P95_below_manip_P25": pct(a, 95) < pct(b, 25), "best_single_threshold": best_threshold(a, b)}
    for g, xs in groups.items():
        out["gates"][g] = gate_stats(xs)
    if idle:
        out["gates"][IDLE]["time_to_first_gate_open_ms"] = {"strict": first_open_ms(idle, "strict_gate_open"),
                                                              "handheld": first_open_ms(idle, "handheld_gate_open")}
    # 핵심 지표 (sample 기준)
    key = {}
    if idle:
        gi = out["gates"][IDLE]
        key["handheld_blocking_rate"] = {"STRICT_AUTO": None if gi["strict_gate_open_rate"] is None else round(1 - gi["strict_gate_open_rate"], 3),
                                         "HANDHELD_AUTO": None if gi["handheld_gate_open_rate"] is None else round(1 - gi["handheld_gate_open_rate"], 3)}
    if pos:
        gm = gate_stats(pos)
        key["gate_open_while_manipulating"] = {"STRICT_AUTO": gm["strict_gate_open_rate"], "HANDHELD_AUTO": gm["handheld_gate_open_rate"],
                                               "basis": "truth_moving samples" if manip_moving else "MANIPULATION window (사용자가 잠깐 멈춘 sample 포함)"}
        trig = [x for x in pos if x.get("check_triggered")]
        key["manipulation_check_rate"] = round(len(trig) / len(pos), 3) if any("check_triggered" in x for x in pos) else None
    out["key_metrics"] = key
    best = max((v["auc"] for v in out["separation"].values() if v["auc"] is not None), default=None)
    best_m = max(out["separation"], key=lambda m: out["separation"][m]["auc"] or 0) if out["separation"] else None
    out["verdict"] = {"best_metric": best_m, "best_auc": best,
                      "separability": None if best is None else ("SEPARABLE" if best >= 0.95 else "PARTIAL" if best >= 0.8 else "NOT_SEPARABLE"),
                      "note": "NOT_SEPARABLE이면 threshold 튜닝을 멈추고 ROI 전용 motion / feature 기반 정렬 / Android IMU 결합을 검토한다."}
    synth = any(r.get("synthetic") for r in recs if r.get("type") == "calibration_start")
    out["data_source"] = "SYNTHETIC (실제 iPhone 데이터 아님)" if synth else "recorded"
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("events")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    rep = report(load(a.events))
    out = Path(a.out) if a.out else Path(a.events).with_name("motion_calibration_report.json")
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    short = {k: rep[k] for k in ("data_source", "n_samples", "key_metrics", "verdict")}
    short["separation_auc"] = {m: v["auc"] for m, v in rep["separation"].items()}
    print(json.dumps(short, ensure_ascii=False, indent=1))
    print(out)
    return rep


if __name__ == "__main__":
    main(sys.argv[1:])
