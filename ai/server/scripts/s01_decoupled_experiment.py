"""Decoupled base/safety detection + monotonic safety gate 실험 (네스프레소 s01 = config 사례).

  ai/.venv/Scripts/python server/scripts/s01_decoupled_experiment.py calibrate   # dev만 → s01.decoupled.json
  ai/.venv/Scripts/python server/scripts/s01_decoupled_experiment.py dev         # A / B / C dev 비교
  ai/.venv/Scripts/python server/scripts/s01_decoupled_experiment.py test        # 고정 spec으로 s01 14장 regression

A. Base only          : detect(base labels) → SpatialRelationVerifier (legacy frozen reference 값)
B. Base + gate        : A와 같은 base + 필요할 때만 detect(actor labels) → monotonic ObjectInteractionGate
C. Shared-query (기존): s01.json (모든 label 한 번에 검출, gate는 COMPLETE만 검사) — 비교용 재실행

- base reference는 legacy frozen reference(s01_reference.json)를 읽기만 해서 spec에 옮긴다 (재계산 없음).
- actor-only 검출의 threshold는 dev temporal block A에서만 정하고 block B로 검증한다.
- UNKNOWN → INCOMPLETE(on_unknown_strong)는 dev에 'base UNKNOWN + GT action_in_progress + strong interaction'
  사례가 있고, base UNKNOWN + GT COMPLETE에서 strong이 없을 때만 켠다.
- test는 spec을 읽기만 한다. regression benchmark로 쓰며 결과로 아무것도 바꾸지 않는다.
"""

import hashlib
import json
import sys
import time
from collections import Counter
from dataclasses import asdict
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from s01_geometry_experiment import three_way  # noqa: E402
from s01_interaction_experiment import (INTERACTION_SUBTYPES, Recorder, block_of, floor_to)  # noqa: E402
from whatnext.benchmark import (AblationConfig, ImageSample, build_evidence_report, load_image_dataset,  # noqa: E402
                                   run_evidence_benchmark)
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import VerificationSpec, bbox, build_verifier  # noqa: E402
from whatnext.verifiers.spatial_relation import _load_image, base_decision  # noqa: E402

DEV = AI / "server/data/dev/s01_expert_v1"
LEGACY_REF = DEV / "s01_reference.json"                                    # frozen, 읽기만
SHARED_SPEC = AI / "server/data/verification_specs/nespresso_coffee/s01.json"  # 기존 shared-query spec, 읽기만
SPEC_PATH = AI / "server/data/verification_specs/nespresso_coffee/s01.decoupled.json"
TEST_DATASET = AI / "server/data/benchmark/static_spatial_v1/dataset.json"
PROCEDURE = AI / "server/data/procedures/nespresso_coffee.v2.json"
DETECTOR_DIR = AI / "models/grounding-dino-tiny"
LEGACY_DEV_RUN = AI / "server/runs/s01_gdino_geometry_dev_20261104_234607/result.json"
LEGACY_TEST_RUN = AI / "server/runs/s01_gdino_geometry_test_20261104_234723/result.json"

# ---- 네스프레소 s01 config: object 이름과 group 이름. 수치는 frozen reference / dev calibration에서 온다 ----
CONFIG = {"spec_id": "nespresso_coffee.s01.decoupled.v1", "procedure_id": "nespresso_coffee", "step_id": "s01",
          "target": "cup", "reference": "coffee machine", "actor": "human hand",
          "base_group": ["coffee machine", "cup"],          # legacy와 같은 query (순서 포함)
          "actor_group_name": "safety_actor",
          "actor_candidate_score": 0.30, "strong_score_margin": 0.05, "expand_x_margin": 0.25, "expand_y_margin": 0.10}
MAX_EDGE = 1024


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def new_run(kind):
    out = AI / "server" / "runs" / time.strftime(f"s01_decoupled_gate_{kind}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    return out


def detector():
    from whatnext.gdino_detector import GroundingDinoDetector
    t0 = time.perf_counter()
    d = GroundingDinoDetector(DETECTOR_DIR, candidate_threshold=0.2, text_threshold=0.2)
    load_s = time.perf_counter() - t0
    warm = _load_image(next((DEV / "images").glob("*.jpg")), MAX_EDGE)
    tw = time.perf_counter()
    for labels in (CONFIG["base_group"], [CONFIG["actor"]], CONFIG["base_group"] + [CONFIG["actor"]]):
        for _ in range(2):
            d.detect(warm, labels)
    return d, {"model_load_s": round(load_s, 2), "warmup_s": round(time.perf_counter() - tw, 2), "device": d.device}


def base_spec_dict():
    ref = json.loads(LEGACY_REF.read_text(encoding="utf-8"))
    c = CONFIG
    return {
        "spec_version": "verification_spec/1", "spec_id": c["spec_id"], "procedure_id": c["procedure_id"],
        "step_id": c["step_id"], "verifier_type": "spatial_relation",
        "detector": {"name": "grounding-dino-tiny", "candidate_threshold": 0.2, "text_threshold": 0.2,
                     "input_max_edge": ref["detector"]["input_max_edge"]},
        "detection_groups": {"base": c["base_group"]},
        "target_object": {"label": c["target"], "complete_min_score": ref["cup_complete_score"],
                          "candidate_min_score": ref["cup_candidate_score"]},
        "reference_object": {"label": c["reference"], "min_score": ref["machine_min_score"]},
        "relation": {"type": "target_zone", "features": ["dx", "dtop", "wr"], "normalize_by": "reference_width"},
        "reference_features": {"complete_feature_range": ref["complete_feature_range"],
                               "zone_inner": ref["zone_inner"], "zone_outer": ref["zone_outer"]},
        "safety_gates": [],
        "provenance": {"base_reference": f"{LEGACY_REF.relative_to(AI)} (sha256 {sha(LEGACY_REF)}) 값을 그대로 옮김, 재계산 없음"},
    }


def dev_anns():
    return json.loads((DEV / "annotations.json").read_text(encoding="utf-8"))["samples"]


def calibrate():
    out = new_run("calibrate")
    det, sysinfo = detector()
    base_spec = VerificationSpec.from_dict(base_spec_dict())
    rows = []
    for a in dev_anns():
        img = _load_image(DEV / a["image"], MAX_EDGE)
        bd, bms = det.detect(img, CONFIG["base_group"])
        ad, ams = det.detect(img, [CONFIG["actor"]])
        base, ev, tbox = base_decision(base_spec, bd)
        hands = sorted((h for h in ad if h.label == CONFIG["actor"] and h.score >= CONFIG["actor_candidate_score"]),
                       key=lambda h: -h.score)
        rows.append({"frame_id": a["frame_id"], "t": a["timestamp_s"], "block": block_of(a["timestamp_s"]),
                     "label": a["label"], "subtype": a["subtype"], "base": base, "target_box": list(tbox) if tbox else None,
                     "base_ms": bms, "actor_ms": ams,
                     "hands": [{"score": round(h.score, 4), "box": list(h.box),
                                "features": bbox.interaction_features(h.box, tbox) if tbox else None} for h in hands],
                     "base_detections": [asdict(d) for d in bd], "actor_detections": [asdict(d) for d in ad]})

    # gate threshold: block A interaction 프레임 (base COMPLETE 또는 UNKNOWN, target box 있음)에서만
    pos = [r for r in rows if r["block"] == "A" and r["subtype"] in INTERACTION_SUBTYPES and r["target_box"]
           and r["base"] in ("COMPLETE_EVIDENCE", "UNKNOWN") and r["hands"]]
    best = [r["hands"][0] for r in pos]
    need_x = max(max(0.0, -h["features"]["actor_center_rel_x"], h["features"]["actor_center_rel_x"] - 1.0) for h in best)
    need_y = max(max(0.0, -h["features"]["actor_center_rel_y"], h["features"]["actor_center_rel_y"] - 1.0) for h in best)
    thr = {"actor_candidate_score": CONFIG["actor_candidate_score"],
           "actor_strong_score": round(floor_to(min(h["score"] for h in best) - CONFIG["strong_score_margin"]), 2),
           "expand_x": round(need_x + CONFIG["expand_x_margin"], 3), "expand_y": round(need_y + CONFIG["expand_y_margin"], 3)}

    def level(r):
        if not r["target_box"]:
            return None
        lv = "none"
        for h in r["hands"]:
            f = bbox.interaction_features(tuple(h["box"]), tuple(r["target_box"]), expand_x=thr["expand_x"], expand_y=thr["expand_y"])
            if f["actor_center_in_expanded_target"]:
                lv = "strong" if h["score"] >= thr["actor_strong_score"] else ("ambiguous" if lv == "none" else lv)
        return lv
    for r in rows:
        r["level_with_calibrated_thresholds"] = level(r)
    unk_support = [r for r in rows if r["base"] == "UNKNOWN" and r["subtype"] in INTERACTION_SUBTYPES and r["level_with_calibrated_thresholds"] == "strong"]
    unk_harm = [r for r in rows if r["base"] == "UNKNOWN" and r["label"] == "COMPLETE" and r["level_with_calibrated_thresholds"] == "strong"]
    unk_support_a = [r for r in unk_support if r["block"] == "A"]
    enable_unknown = bool(unk_support_a) and not unk_harm
    gate = {"id": "interaction_gate_0", "type": "object_interaction", "actor": CONFIG["actor"], "target": CONFIG["target"],
            "detection_group": CONFIG["actor_group_name"], "thresholds": thr,
            "on_strong": "INCOMPLETE_EVIDENCE", "on_ambiguous": "UNKNOWN"}
    if enable_unknown:
        gate["on_unknown_strong"] = "INCOMPLETE_EVIDENCE"
    spec = base_spec_dict()
    spec["detection_groups"][CONFIG["actor_group_name"]] = [CONFIG["actor"]]
    spec["safety_gates"] = [gate]
    prev = json.loads(SHARED_SPEC.read_text(encoding="utf-8"))["safety_gates"][0]["thresholds"]
    spec["provenance"].update({
        "dev_set": "server/data/dev/s01_expert_v1 (전수자 영상 30장). static_spatial_v1 미사용",
        "gate_calibration": {
            "detector_request": "actor-only query (base query와 분리)", "block": "A (t < 7.25 s 또는 9.0 ≤ t < 25.0 s)",
            "positive_frames": [r["frame_id"] for r in pos],
            "measured": {"min_actor_score": min(h["score"] for h in best), "need_x": round(need_x, 3), "need_y": round(need_y, 3)},
            "rule": "strong = 최소 actor score − 0.05 (0.05 단위 내림), expand_x = 필요 x + 0.25, expand_y = 필요 y + 0.10, candidate 0.30",
            "previous_shared_query_thresholds": prev,
            "changed_vs_shared_query": {k: [prev.get(k), thr[k]] for k in thr if prev.get(k) != thr[k]}},
        "on_unknown_strong_justification": {
            "enabled": enable_unknown,
            "dev_support_frames(base UNKNOWN + action_in_progress + strong)": [r["frame_id"] for r in unk_support],
            "dev_support_in_calibration_block_A": [r["frame_id"] for r in unk_support_a],
            "dev_harm_frames(base UNKNOWN + GT COMPLETE + strong)": [r["frame_id"] for r in unk_harm]},
        "created": time.strftime("%Y-%m-%d %H:%M:%S")})
    VerificationSpec.from_dict(spec)
    SPEC_PATH.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "dev_probe.json").write_text(json.dumps({"system": sysinfo, "thresholds": thr, "rows": rows}, ensure_ascii=False,
                                                   indent=2) + "\n", encoding="utf-8")
    (out / "spec_snapshot.json").write_text(SPEC_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    print(out, "spec sha256", sha(SPEC_PATH))
    print("thresholds", json.dumps(thr), "changed vs shared", json.dumps(spec["provenance"]["gate_calibration"]["changed_vs_shared_query"]))
    print("unknown refine", json.dumps(spec["provenance"]["on_unknown_strong_justification"]))
    for r in rows:
        print(r["frame_id"][7:], r["block"], r["label"][:4], r["subtype"][:13].ljust(13), "base", r["base"][:4],
              "hands", [h["score"] for h in r["hands"]][:3], "->", r["level_with_calibrated_thresholds"], f'{r["base_ms"]}/{r["actor_ms"]}ms')


def transitions(rows):
    c = Counter()
    for r in rows:
        e = r["evidence"] or {}
        c[f'{(e.get("base_result") or "?")[:4]}→{(r["predicted"] or "?")[:4]}'] += 1
    return dict(c)


def gate_metrics(rows):
    ev = lambda r: r["evidence"] or {}  # noqa: E731
    g = lambda r: (ev(r).get("safety_gates") or [{}])[0]  # noqa: E731
    act = [r for r in rows if r.get("subtype") in INTERACTION_SUBTYPES]
    gen = [r for r in rows if r.get("dev_label") == "COMPLETE"]
    called = [r for r in rows if any(c["group"] != "base" for c in ev(r).get("detector_calls", []))]
    pair = lambda r, a, b: ev(r).get("base_result") == a and r["predicted"] == b  # noqa: E731
    return {
        "action_in_progress_count": len(act),
        "strong_interaction_recall_on_action": round(sum(g(r).get("result") == "strong" for r in act) / len(act), 4) if act else None,
        "base_complete_and_strong": sum(ev(r).get("base_result") == "COMPLETE_EVIDENCE" and g(r).get("result") == "strong" for r in rows),
        "base_unknown_and_strong": sum(ev(r).get("base_result") == "UNKNOWN" and g(r).get("result") == "strong" for r in rows),
        "COMPLETE→INCOMPLETE": sum(pair(r, "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE") for r in rows),
        "COMPLETE→UNKNOWN": sum(pair(r, "COMPLETE_EVIDENCE", "UNKNOWN") for r in rows),
        "UNKNOWN→INCOMPLETE": sum(pair(r, "UNKNOWN", "INCOMPLETE_EVIDENCE") for r in rows),
        "genuine_complete_false_block": sum(r["predicted"] != "COMPLETE_EVIDENCE" and ev(r).get("base_result") == "COMPLETE_EVIDENCE" for r in gen),
        "gate_caused_unknown": sum(pair(r, "COMPLETE_EVIDENCE", "UNKNOWN") for r in rows),
        "actor_detector_call_rate": round(len(called) / len(rows), 4) if rows else None,
        "actor_detector_calls": len(called),
    }


def latency_split(rows):
    import math
    def st(xs):
        if not xs:
            return None
        s = sorted(xs)
        return {"n": len(s), "mean": round(sum(s) / len(s), 1), "p50": s[max(0, math.ceil(.5 * len(s)) - 1)],
                "p90": s[max(0, math.ceil(.9 * len(s)) - 1)], "max": s[-1]}
    called = [r["latency_ms"] for r in rows if any(c["group"] != "base" for c in (r["evidence"] or {}).get("detector_calls", []))]
    skipped = [r["latency_ms"] for r in rows if r not in [] and not any(c["group"] != "base" for c in (r["evidence"] or {}).get("detector_calls", []))]
    actor_ms = [c["latency_ms"] for r in rows for c in (r["evidence"] or {}).get("detector_calls", []) if c["group"] != "base"]
    return {"with_actor_call": st(called), "without_actor_call": st(skipped), "actor_call_detector_ms": st(actor_ms)}


def evaluate(kind, samples, meta, dataset_id, hv, legacy_run):
    out = new_run(kind)
    specs = {"A_base_only": (SPEC_PATH, False), "B_base_plus_decoupled_gate": (SPEC_PATH, True),
             "C_shared_query_gate": (SHARED_SPEC, True)}
    shas = {k: sha(p) for k, (p, _) in specs.items()}
    det, sysinfo = detector()
    import torch
    torch.cuda.reset_peak_memory_stats()
    res = {"kind": kind, "spec_sha256": shas, "detector_system": sysinfo, "variants": {}}
    proc = load_procedure(PROCEDURE)
    for name, (path, use) in specs.items():
        spec = VerificationSpec.load(path)
        v = Recorder(build_verifier(spec, det, use_gates=use))
        recs = run_evidence_benchmark(v, proc, samples)
        rows = [{**asdict(r), "correct": r.correct, **meta.get(r.sample_id, {}), "evidence": v.per.get(r.sample_id)} for r in recs]
        rep = build_evidence_report(AblationConfig(f"{spec.spec_id}:{name}"), v.name,
                                    {"dataset_id": dataset_id, "n_samples": len(samples), "human_verified": hv}, recs)
        var = {"verifier": v.name, "spec": str(path.relative_to(AI)), "metrics_3way": three_way(recs),
               "latency_ms": rep["metrics"]["latency_ms"], "reliability": rep["metrics"]["reliability"],
               "transitions": transitions(rows), "gate": gate_metrics(rows), "latency_split": latency_split(rows), "samples": rows}
        if kind == "dev":
            var["blocks"] = {b: three_way([r for r in recs if meta[r.sample_id]["block"] == b]) for b in ("A", "B")}
            var["gate_blocks"] = {b: gate_metrics([r for r in rows if r["block"] == b]) for b in ("A", "B")}
        res["variants"][name] = var
    res["peak_cuda_allocated_mib"] = round(torch.cuda.max_memory_allocated() / 2**20)

    # Q1: A와 B의 base 결과·feature가 sample마다 같은가 / A가 legacy run과 같은가
    A, B = ({s["sample_id"]: s for s in res["variants"][k]["samples"]} for k in ("A_base_only", "B_base_plus_decoupled_gate"))
    key = lambda s: (s["evidence"]["base_result"], json.dumps(s["evidence"].get("selected", {}).get("features")),  # noqa: E731
                     json.dumps(s["evidence"].get("reference", {})))
    legacy = {s["sample_id"]: s for s in json.loads(Path(legacy_run).read_text(encoding="utf-8"))["samples"]}
    res["base_invariance"] = {
        "A_vs_B_base_identical": all(key(A[k]) == key(B[k]) for k in A),
        "A_vs_B_mismatches": [k for k in A if key(A[k]) != key(B[k])],
        "A_vs_legacy_prediction_identical": all(A[k]["predicted"] == legacy[k]["predicted"] for k in A),
        "A_vs_legacy_mismatches": [k for k in A if A[k]["predicted"] != legacy[k]["predicted"]],
        "legacy_run": str(Path(legacy_run).relative_to(AI))}
    for k, (p, _) in specs.items():
        assert sha(p) == shas[k], f"{k} spec이 평가 중 바뀌었다"
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)


def dev():
    anns = dev_anns()
    lab = {"COMPLETE": "COMPLETE_EVIDENCE", "INCOMPLETE": "INCOMPLETE_EVIDENCE", "UNKNOWN": "UNKNOWN"}
    samples = [ImageSample(a["frame_id"], "s01", DEV / a["image"], lab[a["label"]], condition=a["subtype"]) for a in anns]
    meta = {a["frame_id"]: {"dev_label": a["label"], "subtype": a["subtype"], "timestamp_s": a["timestamp_s"],
                            "block": block_of(a["timestamp_s"])} for a in anns}
    evaluate("dev", samples, meta, "s01_expert_v1 (dev)", 0, LEGACY_DEV_RUN)


def test():
    all_s, _ = load_image_dataset(TEST_DATASET)
    s01 = [s for s in all_s if s.step_id == "s01"]
    ds = {s["sample_id"]: s for s in json.loads(TEST_DATASET.read_text(encoding="utf-8"))["samples"]}
    meta = {s.sample_id: {"condition": ds[s.sample_id]["condition"], "robustness_tags": ds[s.sample_id].get("robustness_tags", []),
                          "photo_no": ds[s.sample_id]["photo_no"]} for s in s01}
    evaluate("test", s01, meta, "static_spatial_v1 s01 (regression benchmark, 14장)", 14, LEGACY_TEST_RUN)


if __name__ == "__main__":
    {"calibrate": calibrate, "dev": dev, "test": test}[sys.argv[1]]()
