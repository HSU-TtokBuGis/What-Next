"""s06 마지막 calibration iteration — 손 없는 5–9시 레버 사진(새 development data)으로 p(locked) 분리 여부 검증.

  ai/.venv/Scripts/python server/scripts/s06_nohand_iteration.py ingest <사진 폴더>  # 파일명 규칙으로 라벨 → dev set 생성
  ai/.venv/Scripts/python server/scripts/s06_nohand_iteration.py eval               # 현재 candidate spec 그대로 (threshold 0.50)
  ai/.venv/Scripts/python server/scripts/s06_nohand_iteration.py calibrate          # dev만으로 threshold 결정 → v2 spec
  ai/.venv/Scripts/python server/scripts/s06_nohand_iteration.py regression         # 동결 후 기존 6장 1회 (holdout 아님)

파일명 규칙 (사람이 붙인 라벨 = human_verified true):
  lock9_*.jpg            → COMPLETE   (레버 9시, 손 없음)
  un5_* / un6_* / un7_* / un8_*.jpg → INCOMPLETE (레버 5/6/7/8시, 손 없음)

고정 규칙 (데이터를 보기 전에 정함, 바꾸지 않는다):
- 바꾸는 것은 confidence_policy.complete_min_prob 하나뿐. core · prompt · Focus Area · choice 문구는 그대로.
- 후보 threshold T = {0.50, 0.55, …, 0.95}. dev = 기존 expert dev(저장된 확률 재사용) + 새 no-hand dev.
  사전식(lexicographic) 선택: ① dev False COMPLETE 최소 → ② COMPLETE recall 최대 → ③ coverage 최대 → ④ accuracy 최대
  → 동점이면 더 낮은 T.
- Decision A (calibration 성공): 선택된 T에서 dev False COMPLETE = 0 AND locked positive recall ≥ 0.75
  (positive = 새 dev lock9 + expert dev COMPLETE). 그 외 → Decision B (S6-STATE-SPECIFIC-PIVOT).
- 정책은 COMPLETE만 UNKNOWN으로 낮춘다 (기존 apply_policy, monotonic). INCOMPLETE → COMPLETE 승격 없음.
"""

import json
import re
import shutil
import statistics
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import s06_focus_choice_experiment as s6  # noqa: E402
from s04_focus_choice_experiment import Server, relabel, summarize  # noqa: E402
from smoke_qwen35 import gpu_mem_mib  # noqa: E402
from whatnext.benchmark import ImageSample  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import VerificationSpec  # noqa: E402
from whatnext.verifiers.focus_area_choice import apply_policy  # noqa: E402

NEW_DEV = AI / "server/data/dev/s06_nohand_state_v1"
CANDIDATE = s6.SPEC_PATH                                     # s06.focus_area_choice.json (v1, 수정 안 함)
CANDIDATE_SHA = "7a661c771d586cdc58b8dbfbef2bf6911de3b57cf12e0bd2c05d0c0ca529696b"
SPEC_V2 = s6.SPECS / "s06.focus_area_choice.v2.json"
EXPERT_DEV_RUN = AI / "server/runs/s06_focus_choice_dev_20261105_202109"
C, I, U = s6.C, s6.I, s6.U
NAME_RE = re.compile(r"^(lock9|un5|un6|un7|un8)_", re.I)
STATE = {"lock9": (C, "locked_9oclock"), "un5": (I, "unlocked_5oclock"), "un6": (I, "unlocked_6oclock"),
         "un7": (I, "unlocked_7oclock"), "un8": (I, "unlocked_8oclock")}
GRID = [round(0.50 + 0.05 * k, 2) for k in range(10)]
MIN_POSITIVE_RECALL = 0.75


def run_dir(kind):
    out = AI / "server/runs" / time.strftime(f"s06_nohand_{kind}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    return out


def latest(kind):
    return sorted((AI / "server/runs").glob(f"s06_nohand_{kind}_*"))[-1]


def ingest(src):
    src = Path(src)
    files = sorted(p for p in src.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    bad = [p.name for p in files if not NAME_RE.match(p.name)]
    if bad:
        sys.exit(f"파일명 규칙(lock9_/un5_/un6_/un7_/un8_) 밖: {bad}")
    img_dir = NEW_DEV / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    import hashlib
    samples = []
    for p in files:
        key = NAME_RE.match(p.name).group(1).lower()
        dst = img_dir / p.name
        shutil.copy2(p, dst)
        gt, sub = STATE[key]
        samples.append({"image_id": p.stem, "image": f"images/{p.name}", "step_id": "s06",
                        "label": "COMPLETE" if gt == C else "INCOMPLETE", "subtype": sub, "hand_present": False,
                        "source": "newly_captured_development", "original_file": str(p),
                        "sha256": hashlib.sha256(dst.read_bytes()).hexdigest(),
                        "label_source": "human_filename_label (사용자 확인: 촬영 순서 = 상태별 3장)", "human_verified": True})
    meta = {"dataset_id": "s06_nohand_state_v1", "role": "development/calibration 전용 (threshold 결정에 사용)",
            "not_test_set": "static_spatial_v1과 다른 새 촬영", "step_id": "s06",
            "conditions": "user_check 조건: 작업을 멈추고 손을 레버에서 뗀 상태, 레버와 머신 상단이 보임",
            "counts": {s: sum(x["subtype"] == s for x in samples) for _, s in STATE.values()},
            "n": len(samples), "samples": samples}
    (NEW_DEV / "annotations.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(NEW_DEV, meta["counts"])


def new_dev_samples():
    anns = json.loads((NEW_DEV / "annotations.json").read_text(encoding="utf-8"))["samples"]
    lab = {"COMPLETE": C, "INCOMPLETE": I}
    samples = [ImageSample(a["image_id"], "s06", NEW_DEV / a["image"], lab[a["label"]], condition=a["subtype"]) for a in anns]
    meta = {a["image_id"]: {"subtype": a["subtype"], "human_verified": a["human_verified"]} for a in anns}
    return samples, meta


def load_candidate():
    assert s6.sha(CANDIDATE) == CANDIDATE_SHA, "candidate spec가 바뀌었다"
    return VerificationSpec.load(CANDIDATE)


def table(rows):
    out = []
    for r in rows:
        d = (r["evidence"] or {}).get("decision") or {}
        p = d.get("probabilities") or {}
        out.append({"id": r["sample_id"], "gt": r["ground_truth"][:4], "subtype": r.get("subtype"), "top1": d.get("top1"),
                    "p_locked": round(p.get("locked", float("nan")), 4) if p else None, "top2": d.get("top2"),
                    "p_top2": round(p[d["top2"]], 4) if p and d.get("top2") else None,
                    "margin": d.get("margin"), "final": r["predicted"], "rule": (r["evidence"] or {}).get("rule")})
    return out


def dist(xs):
    xs = [x for x in xs if x is not None]
    return {"n": len(xs), "min": min(xs), "median": round(statistics.median(xs), 4), "max": max(xs)} if xs else {"n": 0}


def eval_():
    out = run_dir("eval")
    spec = load_candidate()
    proc_def = load_procedure(s6.PROCEDURE)
    samples, meta = new_dev_samples()
    det, dsys = s6.detector()
    with Server(out) as srv:
        vram_loaded = gpu_mem_mib()[0]
        recs, rows, gpu = s6.run_focus(samples, meta, spec, det, proc_def)
    tab = table(rows)
    res = {"kind": "new_dev_eval_current_candidate", "spec_sha256": CANDIDATE_SHA, "policy": dict(spec.confidence_policy),
           "detector_system": dsys, "server": {"startup_s": srv.startup_s, "alive_after": srv.alive,
                                                "vram_after_d1_load_mib": vram_loaded}, "gpu": gpu, "antivirus": srv.antivirus,
           "summary": summarize(relabel(rows, spec.confidence_policy, spec.choices), rows, meta),
           "p_locked_positive": dist([t["p_locked"] for t in tab if t["gt"] == "COMP"]),
           "p_locked_negative": dist([t["p_locked"] for t in tab if t["gt"] == "INCO"]),
           "table": tab, "samples": rows}
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)


def policy_eval(rows, t, choices):
    pol = {"complete_min_prob": t, "complete_min_margin": None, "incomplete_min_prob": None}
    return relabel(rows, pol, choices), pol


def score(recs_rules):
    recs = [r for r, _ in recs_rules if r.ground_truth in (C, I)]
    pos = [r for r in recs if r.ground_truth == C]
    neg = [r for r in recs if r.ground_truth == I]
    fc = sum(r.predicted == C for r in neg)
    rec = sum(r.predicted == C for r in pos) / len(pos) if pos else 0.0
    cov = sum(r.predicted != U for r in recs) / len(recs)
    acc = sum(r.predicted == r.ground_truth for r in recs) / len(recs)
    return fc, rec, cov, acc


def calibrate():
    spec = load_candidate()
    new_rows = json.loads((latest("eval") / "result.json").read_text(encoding="utf-8"))["samples"]
    exp_rows = json.loads((EXPERT_DEV_RUN / "result.json").read_text(encoding="utf-8"))["samples"]
    # GT UNKNOWN 프레임의 COMPLETE 판정도 위험 → 음성으로 센다 (기존 규칙과 동일)
    as_neg = lambda rows: [{**r, "ground_truth": I if r["ground_truth"] == U else r["ground_truth"]} for r in rows]  # noqa: E731
    dev_rows = as_neg(exp_rows) + new_rows
    grid = []
    for t in GRID:
        rr, _ = policy_eval(dev_rows, t, spec.choices)
        fc, rec, cov, acc = score(rr)
        grid.append({"t": t, "false_complete": fc, "complete_recall": round(rec, 4), "coverage": round(cov, 4), "accuracy": round(acc, 4)})
    best = sorted(grid, key=lambda g: (g["false_complete"], -g["complete_recall"], -g["coverage"], -g["accuracy"], g["t"]))[0]
    decision = "A" if best["false_complete"] == 0 and best["complete_recall"] >= MIN_POSITIVE_RECALL else "B"
    out = run_dir("calibrate")
    res = {"rule": __doc__.split("고정 규칙")[1].split('"""')[0].strip(), "grid": grid, "selected": best, "decision": decision,
           "min_positive_recall": MIN_POSITIVE_RECALL, "expert_dev_run": EXPERT_DEV_RUN.name, "new_dev_eval_run": latest("eval").name}
    if decision == "A":
        d = json.loads(CANDIDATE.read_text(encoding="utf-8"))
        d["spec_id"] = "nespresso_coffee.s06.focus_area_choice.v2"
        d["confidence_policy"] = {"complete_min_prob": best["t"], "complete_min_margin": None, "incomplete_min_prob": None}
        d["provenance"] = {**d["provenance"], "status": "s06 v2 — v1에서 complete_min_prob만 변경 (마지막 calibration iteration)",
                           "derived_from": f"{CANDIDATE.relative_to(AI)} (sha256 {CANDIDATE_SHA})",
                           "calibration": {"grid": grid, "selected": best, "dev": [EXPERT_DEV_RUN.name, latest('eval').name]},
                           "created": time.strftime("%Y-%m-%d %H:%M:%S")}
        VerificationSpec.from_dict(d)
        SPEC_V2.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        res["spec_v2_sha256"] = s6.sha(SPEC_V2)
        for name, rows in (("expert_dev", exp_rows), ("new_dev", new_rows)):
            res[f"{name}_at_selected"] = summarize(policy_eval(rows, best["t"], spec.choices)[0], rows,
                                                   {r["sample_id"]: {"subtype": r.get("subtype")} for r in rows})
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out, "decision", decision, best)


def regression():
    assert SPEC_V2.is_file(), "Decision A일 때만 실행"
    out = run_dir("regression")
    spec_sha = s6.sha(SPEC_V2)
    spec = VerificationSpec.load(SPEC_V2)
    proc_def = load_procedure(s6.PROCEDURE)
    samples, meta = s6.test_samples()
    det, dsys = s6.detector()
    with Server(out) as srv:
        recs, rows, gpu = s6.run_focus(samples, meta, spec, det, proc_def)
    assert s6.sha(SPEC_V2) == spec_sha
    res = {"kind": "regression (NOT a pristine holdout: #25 실패를 본 뒤 dev category를 추가했다)",
           "spec": str(SPEC_V2.relative_to(AI)), "spec_sha256": spec_sha, "gpu": gpu, "antivirus": srv.antivirus,
           "summary": summarize(relabel(rows, spec.confidence_policy, spec.choices), rows, meta), "table": table(rows),
           "samples": rows}
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)


if __name__ == "__main__":
    cmd = sys.argv[1]
    {"ingest": lambda: ingest(sys.argv[2]), "eval": eval_, "calibrate": calibrate, "regression": regression}[cmd]()
