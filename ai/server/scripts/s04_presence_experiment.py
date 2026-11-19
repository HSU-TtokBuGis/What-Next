"""s01 prototype freeze + s04 Generic ObjectPresence / ROI verifier 실험.

  ai/.venv/Scripts/python server/scripts/s04_presence_experiment.py freeze_s01   # prototype/s01.json (user_check, gate 없음)
  ai/.venv/Scripts/python server/scripts/s04_presence_experiment.py calibrate    # dev만 → s04.object_presence.prototype_v1.json (P1 전에는 prototype/s04.json)
  ai/.venv/Scripts/python server/scripts/s04_presence_experiment.py dev
  ai/.venv/Scripts/python server/scripts/s04_presence_experiment.py test         # regression (static_spatial_v1 s04 9장)

- s04 dev: server/data/dev/s04_expert_v1 (전수자 영상). ROI·threshold는 dev에서만 정한다. test를 보고 바꾸지 않는다.
- ROI: reference object(머신) 기준 상대 좌표 (방법 A). 'capsule holder'는 GDINO에서 거의 검출되지 않아(dev 0.21, 1건) 방법 C 불가.
- 네스프레소 고유 정보는 이 스크립트의 CONFIG와 생성되는 spec JSON에만 있다.
"""

import hashlib
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from s01_geometry_experiment import three_way  # noqa: E402
from s01_interaction_experiment import Recorder, floor_to  # noqa: E402
from whatnext.benchmark import (AblationConfig, ImageSample, build_evidence_report, load_image_dataset,  # noqa: E402
                                   run_evidence_benchmark)
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import VerificationSpec, bbox, build_verifier  # noqa: E402
from whatnext.verifiers.spatial_relation import _load_image  # noqa: E402

DEV = AI / "server/data/dev/s04_expert_v1"
PROTO = AI / "server/data/verification_specs/nespresso_coffee/prototype"
# P1 이후 prototype/s04.json은 focus_area_choice. 이 실험의 object_presence spec은 보존본 경로를 쓴다 (같은 바이트).
S04_SPEC = AI / "server/data/verification_specs/nespresso_coffee/s04.object_presence.prototype_v1.json"
S01_DECOUPLED = AI / "server/data/verification_specs/nespresso_coffee/s01.decoupled.json"
TEST_DATASET = AI / "server/data/benchmark/static_spatial_v1/dataset.json"
PROCEDURE = AI / "server/data/procedures/nespresso_coffee.v2.json"
DETECTOR_DIR = AI / "models/grounding-dino-tiny"
VLM_RUNS = {"qwen3.5-2b": "qwen35_2b_static_spatial_v1_20261104_223645", "d1-2b": "d1_2b_static_spatial_v1_20261104_224921",
            "lfm3-vl-2b no-thinking": "lfm3vl_2b_nothink_static_spatial_v1_20261104_231713"}

CONFIG = {"spec_id": "nespresso_coffee.s04.prototype.v1", "procedure_id": "nespresso_coffee", "step_id": "s04",
          "target": "capsule", "reference": "coffee machine", "base_labels": ["coffee machine", "capsule"],
          "reference_min_score": 0.30, "candidate_min_score": 0.20,
          "roi_inner_margin": 0.05, "roi_outer_margin": 0.20, "size_inner_margin": 0.10, "size_outer_margin": 0.25,
          "min_containment": 0.5, "input_max_edge": 1024}
# 전문가 reference(Focus Area) 작성 보조: dev COMPLETE 프레임에서 '홀더 안 캡슐' box를 고르는 규칙 (calibration 전용)
REF_PICK = {"cx": (0.3, 0.7), "cy_max": -0.4, "wr_max": 0.5}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def new_run(kind):
    out = AI / "server" / "runs" / time.strftime(f"s04_presence_{kind}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    return out


def detector():
    from whatnext.gdino_detector import GroundingDinoDetector
    t0 = time.perf_counter()
    d = GroundingDinoDetector(DETECTOR_DIR, candidate_threshold=0.2, text_threshold=0.2)
    load_s = time.perf_counter() - t0
    warm = _load_image(next((DEV / "images").glob("*.jpg")), CONFIG["input_max_edge"])
    for _ in range(2):
        d.detect(warm, CONFIG["base_labels"])
    return d, {"model_load_s": round(load_s, 2), "device": d.device}


def freeze_s01():
    s = json.loads(S01_DECOUPLED.read_text(encoding="utf-8"))
    s.update(spec_id="nespresso_coffee.s01.prototype.v1", trigger="user_check", safety_gates=[],
             detection_groups={"base": s["detection_groups"]["base"]})
    s["provenance"] = {
        "status": "FROZEN prototype (2026-11-05). 이후 threshold·viewpoint·hand heuristic 튜닝 없음",
        "base_reference": s["provenance"]["base_reference"],
        "derived_from": f"{S01_DECOUPLED.relative_to(AI)} (sha256 {sha(S01_DECOUPLED)}) 의 base만, gate 제거",
        "policy": "trigger=user_check: 사용자가 작업을 마치고 손을 뗀 뒤 [상태 확인]을 누를 때 1회 판정. 자동 Step 전환 없음",
        "hand_detection": "필수 safety requirement 아님. ActorProvider/ObjectInteractionGate는 코드에 보존(선택). "
                          "MediaPipe를 쓰더라도 best-effort positive evidence: hand 미검출 ≠ hand 없음",
        "regression_reference": "legacy GDINO+Geometry와 같은 base: s01 test 0.786, false COMPLETE 0/8, coverage 0.786"}
    VerificationSpec.from_dict(s)
    PROTO.mkdir(parents=True, exist_ok=True)
    (PROTO / "s01.json").write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(PROTO / "s01.json", sha(PROTO / "s01.json"))


def rel(box, ref):
    rw = bbox.width(ref)
    return {"x0": (box[0] - ref[0]) / rw, "x1": (box[2] - ref[0]) / rw, "y0": (box[1] - ref[3]) / rw,
            "y1": (box[3] - ref[3]) / rw, "cx": (bbox.center(box)[0] - ref[0]) / rw,
            "cy": (bbox.center(box)[1] - ref[3]) / rw, "wr": bbox.width(box) / rw}


def calibrate():
    out = new_run("calibrate")
    det, sysinfo = detector()
    anns = json.loads((DEV / "annotations.json").read_text(encoding="utf-8"))["samples"]
    rows = []
    for a in anns:
        dets, ms = det.detect(_load_image(DEV / a["image"], CONFIG["input_max_edge"]), CONFIG["base_labels"])
        ref = max((d for d in dets if d.label == CONFIG["reference"]), key=lambda d: d.score, default=None)
        caps = [{**asdict(d), **{k: round(v, 4) for k, v in rel(d.box, ref.box).items()}} for d in dets
                if d.label == CONFIG["target"] and ref is not None]
        rows.append({"frame_id": a["frame_id"], "label": a["label"], "subtype": a["subtype"], "ms": ms,
                     "reference": asdict(ref) if ref else None, "capsules": caps})
    # 1) Focus Area: COMPLETE 프레임의 '홀더 안 캡슐' box 합집합 (전문가 reference)
    picks = []
    for r in rows:
        if r["label"] != "COMPLETE":
            continue
        cand = [c for c in r["capsules"] if REF_PICK["cx"][0] <= c["cx"] <= REF_PICK["cx"][1]
                and c["cy"] <= REF_PICK["cy_max"] and c["wr"] <= REF_PICK["wr_max"]]
        if cand:
            picks.append({"frame_id": r["frame_id"], **max(cand, key=lambda c: c["score"])})
    rng = {k: [min(p[k] for p in picks), max(p[k] for p in picks)] for k in ("x0", "x1", "y0", "y1", "wr")}
    roi = lambda m: {"x": [round(rng["x0"][0] - m, 3), round(rng["x1"][1] + m, 3)],  # noqa: E731
                     "y": [round(rng["y0"][0] - m, 3), round(rng["y1"][1] + m, 3)]}
    c = CONFIG
    spec = {
        "spec_version": "verification_spec/1", "spec_id": c["spec_id"], "procedure_id": c["procedure_id"],
        "step_id": c["step_id"], "verifier_type": "object_presence", "trigger": "user_check",
        "detector": {"name": "grounding-dino-tiny", "candidate_threshold": 0.2, "text_threshold": 0.2,
                     "input_max_edge": c["input_max_edge"]},
        "detection_groups": {"base": c["base_labels"]},
        "target_object": {"label": c["target"], "candidate_min_score": c["candidate_min_score"], "complete_min_score": None},
        "reference_object": {"label": c["reference"], "min_score": c["reference_min_score"]},
        "relation": {"type": "inside_roi", "roi_frame": "reference"},
        "reference_features": {"roi_inner": roi(c["roi_inner_margin"]), "roi_outer": roi(c["roi_outer_margin"]),
                               "size_inner": [round(rng["wr"][0] - c["size_inner_margin"], 3), round(rng["wr"][1] + c["size_inner_margin"], 3)],
                               "size_outer": [round(max(rng["wr"][0] - c["size_outer_margin"], 0.0), 3), round(rng["wr"][1] + c["size_outer_margin"], 3)],
                               "min_containment": c["min_containment"], "reference_capsule_range": rng},
        "safety_gates": [],
    }
    # 2) complete_min_score: dev 비-COMPLETE·비-작업중 프레임(빈 홀더 등)에서 inner ROI 안에 잡힌 후보의 최고 score보다 높게
    s_tmp = VerificationSpec.from_dict({**spec, "target_object": {**spec["target_object"], "complete_min_score": 1.01}})
    from whatnext.verifiers.object_presence import presence_decision
    from whatnext.gdino_detector import Detection
    neg_scores, comp_scores = [], []
    for r in rows:
        if r["reference"] is None:
            continue
        dets = [Detection(r["reference"]["label"], r["reference"]["score"], tuple(r["reference"]["box"]))] + \
               [Detection(x["label"], x["score"], tuple(x["box"])) for x in r["capsules"]]
        _, ev = presence_decision(s_tmp, dets, (576, 1024))
        inside = [t["score"] for t in ev["targets"] if t["center_inside_inner"] and t["containment_ratio"] >= c["min_containment"]
                  and t["size_inside_inner"]]
        if r["label"] == "INCOMPLETE" and r["subtype"] in ("target_missing", "outside_roi") and inside:
            neg_scores.append((r["frame_id"], max(inside)))
        if r["label"] == "COMPLETE":
            comp_scores.append((r["frame_id"], max(inside) if inside else None))
    max_neg = max((s for _, s in neg_scores), default=0.0)
    complete_min = round(floor_to(max_neg) + 0.05, 2) if max_neg else 0.30
    spec["target_object"]["complete_min_score"] = complete_min
    spec["provenance"] = {
        "status": "prototype v1 — dev에서만 결정, test 미사용",
        "dev_set": "server/data/dev/s04_expert_v1 (전수자 영상 24장)",
        "roi_method": "A: reference(머신) 기준 상대 좌표. 'capsule holder' label은 GDINO dev 검출 1건(0.21) → 방법 C 불가",
        "focus_area_reference": {"frames": [p["frame_id"] for p in picks], "pick_rule": REF_PICK, "range": rng},
        "complete_min_rule": "dev target_missing/outside_roi 프레임에서 inner ROI 안 후보 최고 score 초과(0.05 grid)",
        "dev_negative_scores_in_roi": neg_scores, "dev_complete_scores_in_roi": comp_scores,
        "scope": "완료 기준의 '은박 면이 위로'(방향)는 판정하지 않는다 (object_state 범위)",
        "created": time.strftime("%Y-%m-%d %H:%M:%S")}
    VerificationSpec.from_dict(spec)
    (S04_SPEC).write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "dev_detections.json").write_text(json.dumps({"system": sysinfo, "rows": rows}, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
    (out / "spec_snapshot.json").write_text((S04_SPEC).read_text(encoding="utf-8"), encoding="utf-8")
    print(out, "spec sha256", sha(S04_SPEC))
    print("picks", [(p["frame_id"][7:], p["score"]) for p in picks], "range", json.dumps({k: [round(x, 3) for x in v] for k, v in rng.items()}))
    print("neg in ROI", neg_scores, "complete in ROI", comp_scores, "→ complete_min", complete_min)


def subtype_table(rows):
    out = {}
    for r in rows:
        st = r.get("subtype") or r.get("condition")
        d = out.setdefault(st, {"n": 0, "gt": r["ground_truth"][:4], "pred": {}})
        d["n"] += 1
        d["pred"][r["predicted"]] = d["pred"].get(r["predicted"], 0) + 1
    return out


def evaluate(kind, samples, meta, dataset_id, hv):
    out = new_run(kind)
    spec_path = S04_SPEC
    spec_sha = sha(spec_path)
    spec = VerificationSpec.load(spec_path)
    det, sysinfo = detector()
    import torch
    torch.cuda.reset_peak_memory_stats()
    v = Recorder(build_verifier(spec, det))
    recs = run_evidence_benchmark(v, load_procedure(PROCEDURE), samples)
    rows = [{**asdict(r), "correct": r.correct, **meta.get(r.sample_id, {}), "evidence": v.per.get(r.sample_id)} for r in recs]
    rep = build_evidence_report(AblationConfig(f"{spec.spec_id}"), v.name,
                                {"dataset_id": dataset_id, "n_samples": len(samples), "human_verified": hv}, recs)
    res = {"kind": kind, "spec": str(spec_path.relative_to(AI)), "spec_sha256": spec_sha, "detector_system": sysinfo,
           "metrics_3way": three_way(recs), "latency_ms": rep["metrics"]["latency_ms"], "reliability": rep["metrics"]["reliability"],
           "subtypes": subtype_table(rows), "peak_cuda_allocated_mib": round(torch.cuda.max_memory_allocated() / 2**20),
           "gt_unknown_predictions": {r["sample_id"]: r["predicted"] for r in rows if r["ground_truth"] == "UNKNOWN"},
           "samples": rows}
    if kind == "test":
        res["vlm_s04_from_saved_runs"] = vlm_s04()
    assert sha(spec_path) == spec_sha
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)


def vlm_s04():
    """기존 VLM run의 저장된 결과에서 s04만 재집계 (재실행 없음)."""
    from s01_decoupled_experiment import latency_split  # noqa: F401  (형식 통일용 import 없음)
    res = {}
    for name, run in VLM_RUNS.items():
        rs = [s for s in json.loads((AI / "server/runs" / run / "result.json").read_text(encoding="utf-8"))["samples"] if s["step_id"] == "s04"]
        gc = [s for s in rs if s["ground_truth"] == "COMPLETE_EVIDENCE"]
        gi = [s for s in rs if s["ground_truth"] == "INCOMPLETE_EVIDENCE"]
        lat = sorted(s["latency_ms"] for s in rs)
        res[name] = {"n": len(rs), "accuracy": round(sum(s["correct"] for s in rs) / len(rs), 4),
                     "false_complete": sum(s["predicted"] == "COMPLETE_EVIDENCE" for s in gi), "n_incomplete": len(gi),
                     "complete_recall": round(sum(s["predicted"] == "COMPLETE_EVIDENCE" for s in gc) / len(gc), 4),
                     "incomplete_recall": round(sum(s["predicted"] == "INCOMPLETE_EVIDENCE" for s in gi) / len(gi), 4),
                     "coverage": 1.0, "latency_mean_ms": round(sum(lat) / len(lat), 1), "latency_max_ms": lat[-1],
                     "per_sample": {s["sample_id"]: s["predicted"] for s in rs}}
    return res


def dev():
    lab = {"COMPLETE": "COMPLETE_EVIDENCE", "INCOMPLETE": "INCOMPLETE_EVIDENCE", "UNKNOWN": "UNKNOWN"}
    anns = json.loads((DEV / "annotations.json").read_text(encoding="utf-8"))["samples"]
    samples = [ImageSample(a["frame_id"], "s04", DEV / a["image"], lab[a["label"]], condition=a["subtype"]) for a in anns]
    meta = {a["frame_id"]: {"dev_label": a["label"], "subtype": a["subtype"], "timestamp_s": a["timestamp_s"]} for a in anns}
    evaluate("dev", samples, meta, "s04_expert_v1 (dev)", 0)


def test():
    all_s, _ = load_image_dataset(TEST_DATASET)
    s04 = [s for s in all_s if s.step_id == "s04"]
    ds = {s["sample_id"]: s for s in json.loads(TEST_DATASET.read_text(encoding="utf-8"))["samples"]}
    meta = {s.sample_id: {"condition": ds[s.sample_id]["condition"], "photo_no": ds[s.sample_id]["photo_no"]} for s in s04}
    evaluate("test", s04, meta, f"static_spatial_v1 s04 (regression, {len(s04)}장)", len(s04))


if __name__ == "__main__":
    {"freeze_s01": freeze_s01, "calibrate": calibrate, "dev": dev, "test": test}[sys.argv[1]]()
