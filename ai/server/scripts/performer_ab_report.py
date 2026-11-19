"""MANUAL_TRIGGER vs STRICT_AUTO vs HANDHELD_AUTO A/B/C 집계 — performer_server --experiment-log 의 events.jsonl을 읽는다.

  ai/.venv/Scripts/python server/scripts/performer_ab_report.py server/runs/performer_sessions_<시각>/events.jsonl

시도(trial) 단위 판정: debug UI의 [시도 시작](라벨) ~ [시도 끝] 사이에서 **사용자에게 마지막으로 보인 결과**.
  MANUAL_TRIGGER : 마지막 APPLIED 결과 (COMPLETE = PASS)
  STRICT_AUTO / HANDHELD_AUTO (이전 로그의 AUTO_MONITOR = STRICT_AUTO)
                 : 마지막 APPLIED 이후 monitor phase (COMPLETE_STABLE만 PASS, CANDIDATE_COMPLETE는 PASS 아님)
라벨: correct | wrong_left | wrong_right | wrong_up_down | absent | in_progress | misplaced | bad_view | handheld_idle | manipulation
  Handheld Blocking Rate   = handheld_idle 시도의 motion sample 중 (현재 모드의) motion gate가 닫힌 비율 — 낮을수록 좋음
  Manipulation Check Rate  = manipulation 시도의 motion sample 중 자동 check가 시작된 sample 비율 (+ 분당 check 수) — 낮을수록 좋음
  (motion sample은 client_ts로 시도 구간에 배정한다. 서버 ts는 batch 전송 때문에 늦다.)
  False COMPLETE = 라벨 ≠ correct 인데 PASS.  방향 정답: wrong_left→RIGHT, wrong_right→LEFT, wrong_up_down→UP/DOWN.
"""

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

AUTO_MODES = ("STRICT_AUTO", "HANDHELD_AUTO", "AUTO_MONITOR")
MOTION_LABELS = ("handheld_idle", "manipulation")   # 움직임 시도: 작업 상태 정답이 아니므로 정확도·False COMPLETE에서 제외
EXPECT_DIR = {"wrong_left": ("horizontal", {"RIGHT"}), "wrong_right": ("horizontal", {"LEFT"}),
              "wrong_up_down": ("vertical", {"UP", "DOWN"})}


def p90(xs):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(0.9 * (len(xs) - 1)))] if xs else None


def load(path):
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


def per_mode(recs):
    out = defaultdict(lambda: {"checks": 0, "latency": [], "results": defaultdict(int), "stale_client": 0, "stale_server": 0,
                               "buttons": 0, "t0": None, "t1": None})
    mode_now = defaultdict(lambda: "MANUAL_TRIGGER")
    for r in recs:
        sid = r.get("session_id")
        if r["type"] == "check_mode" and r.get("mode"):
            mode_now[sid] = r["mode"]
        m = r.get("check_mode") or mode_now[sid]
        d = out[m]
        d["t0"] = r["ts"] if d["t0"] is None else min(d["t0"], r["ts"])
        d["t1"] = r["ts"] if d["t1"] is None else max(d["t1"], r["ts"])
        if r["type"] == "check":
            if r.get("server_stale"):
                d["stale_server"] += 1
                continue
            d["checks"] += 1
            d["results"][r.get("result")] += 1
            if r.get("latency_ms") is not None:
                d["latency"].append(r["latency_ms"])
        elif r["type"] == "check_outcome" and r.get("outcome") == "STALE":
            d["stale_client"] += 1
        elif r["type"] == "user_action" and r.get("action") in ("check_button", "manual_confirm"):
            d["buttons"] += 1
    rows = {}
    for m, d in out.items():
        minutes = max((d["t1"] - d["t0"]) / 60, 1e-9) if d["t0"] is not None else None
        rows[m] = {"checks": d["checks"], "checks_per_min": round(d["checks"] / minutes, 2) if minutes else None,
                   "latency_mean_ms": round(statistics.mean(d["latency"]), 1) if d["latency"] else None,
                   "latency_p90_ms": p90(d["latency"]), "results": dict(d["results"]),
                   "stale_discarded_client": d["stale_client"], "stale_rejected_server": d["stale_server"],
                   "button_interactions": d["buttons"]}
    return rows


def trials(recs):
    out, cur = [], {}
    for r in recs:
        sid = r.get("session_id")
        if r["type"] == "trial_start":
            cur[sid] = {"label": r.get("label"), "step_id": r.get("step_id"), "check_mode": r.get("check_mode"), "t0": r["ts"],
                        "checks": 0, "stale": 0, "shown": None, "phase": None, "correction": None, "first_result_s": None,
                        "stable_complete_s": None, "c0": r.get("client_ts"), "c1": None}
        elif sid in cur:
            t = cur[sid]
            if r["type"] == "check" and not r.get("server_stale"):
                t["checks"] += 1
            elif r["type"] == "check_outcome":
                if r.get("outcome") == "STALE":
                    t["stale"] += 1
                elif r.get("outcome") == "APPLIED":
                    t["shown"], t["phase"], t["correction"] = r.get("result"), r.get("monitor_phase"), r.get("correction")
                    if t["first_result_s"] is None:
                        t["first_result_s"] = round(r["ts"] - t["t0"], 2)
                    if t["stable_complete_s"] is None and r.get("monitor_phase") == "COMPLETE_STABLE":
                        t["stable_complete_s"] = round(r["ts"] - t["t0"], 2)
            elif r["type"] == "trial_end":
                t["c1"] = r.get("client_ts")
                out.append(cur.pop(sid))
    attach_motion(out, recs)
    for t in out:
        auto = t["check_mode"] in AUTO_MODES
        t["pass"] = (t["phase"] == "COMPLETE_STABLE") if auto else (t["shown"] == "COMPLETE")
        motion = t["label"] in MOTION_LABELS
        t["false_complete"] = False if motion else (t["pass"] and t["label"] != "correct")
        t["covered"] = t["shown"] in ("COMPLETE", "INCOMPLETE")
        t["correct"] = None if motion else ((t["label"] == "correct" and t["pass"]) or (t["label"] != "correct" and t["shown"] == "INCOMPLETE"))
        exp = EXPECT_DIR.get(t["label"])
        t["direction_ok"] = None if not exp or not t["correction"] else (t["correction"].get(exp[0]) in exp[1])
    return out


def gate_of(m, mode):
    """motion sample에서 그 모드의 motion gate가 열렸는가. MANUAL_TRIGGER는 gate가 없다(None)."""
    if mode == "HANDHELD_AUTO":
        return m.get("handheld_gate_open")
    if mode in ("STRICT_AUTO", "AUTO_MONITOR"):
        return m.get("strict_gate_open")
    return None


def attach_motion(ts, recs):
    """client_ts 기준으로 motion_sample을 시도에 배정 → gate 열림 비율, check 시작 비율."""
    ms = [r for r in recs if r.get("type") == "motion_sample" and r.get("client_ts") is not None]
    for t in ts:
        t["motion_samples"] = t["gate_closed_rate"] = t["check_trigger_rate"] = t["checks_per_min_motion"] = None
        if t.get("c0") is None or t.get("c1") is None:
            continue
        xs = [m for m in ms if t["c0"] <= m["client_ts"] <= t["c1"]]
        if not xs:
            continue
        gates = [g for g in (gate_of(m, t["check_mode"]) for m in xs) if g is not None]
        trig = sum(bool(m.get("check_triggered")) for m in xs)
        t["motion_samples"] = len(xs)
        t["gate_closed_rate"] = round(1 - sum(gates) / len(gates), 3) if gates else None
        t["check_trigger_rate"] = round(trig / len(xs), 3)
        t["checks_per_min_motion"] = round(trig / max((t["c1"] - t["c0"]) / 60000, 1e-9), 2)


def summarize_trials(ts):
    by = defaultdict(list)
    for t in ts:
        by[(t["check_mode"], t["step_id"])].append(t)
    res = {}
    for (m, s), xs in by.items():
        wrong = [t for t in xs if t["label"] != "correct" and t["label"] not in MOTION_LABELS]
        acc = [t for t in xs if t["correct"] is not None]
        dirs = [t["direction_ok"] for t in xs if t["direction_ok"] is not None]
        res[f"{m}/{s}"] = {"trials": len(xs), "false_complete": sum(t["false_complete"] for t in xs), "n_wrong_trials": len(wrong),
                           "coverage": round(sum(t["covered"] for t in xs) / len(xs), 3),
                           "accuracy": round(sum(t["correct"] for t in acc) / len(acc), 3) if acc else None,
                           "direction_correct_rate": round(sum(dirs) / len(dirs), 3) if dirs else None,
                           "mean_checks_per_trial": round(statistics.mean(t["checks"] for t in xs), 2),
                           "stale_per_trial": round(statistics.mean(t["stale"] for t in xs), 2),
                           "time_to_first_result_s_p50": statistics.median([t["first_result_s"] for t in xs if t["first_result_s"] is not None] or [0]),
                           "time_to_stable_complete_s_p50": med([t.get("stable_complete_s") for t in xs]),
                           "handheld_blocking_rate": med([t.get("gate_closed_rate") for t in xs if t["label"] == "handheld_idle"]),
                           "manipulation_check_rate": med([t.get("check_trigger_rate") for t in xs if t["label"] == "manipulation"]),
                           "manipulation_checks_per_min": med([t.get("checks_per_min_motion") for t in xs if t["label"] == "manipulation"])}
    return res


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 3) if xs else None


def main(path):
    recs = load(path)
    ts = trials(recs)
    report = {"source": str(path), "per_mode": per_mode(recs), "per_mode_step_trials": summarize_trials(ts), "trials": ts}
    out = Path(path).with_name("ab_report.json")
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("per_mode", "per_mode_step_trials")}, ensure_ascii=False, indent=1))
    print(out)
    return report


if __name__ == "__main__":
    main(sys.argv[1])
