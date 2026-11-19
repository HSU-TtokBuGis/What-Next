"""Generic SpatialRelationVerifier + ObjectInteractionGate 실험 (네스프레소 s01 = 첫 config 사례).

  ai/.venv/Scripts/python server/scripts/s01_interaction_experiment.py calibrate   # dev만 → spec JSON 생성
  ai/.venv/Scripts/python server/scripts/s01_interaction_experiment.py dev         # dev 평가 (gate off / on, block A / B)
  ai/.venv/Scripts/python server/scripts/s01_interaction_experiment.py test        # 고정 spec으로 static_spatial_v1 s01 14장

데이터 분리:
- calibrate / dev는 server/data/dev/s01_expert_v1만 읽는다. static_spatial_v1은 열지 않는다.
- Target Zone: legacy와 같은 절차 (dev COMPLETE 전체의 feature 범위 ± 0.10 / ± 0.25) — 3-label 검출로 다시 계산.
- Interaction gate threshold: temporal block A(calibration)에서만 정하고 block B로 검증한다.
- test는 spec을 읽기만 하고 sha256을 기록한다. test 결과로 spec을 바꾸지 않는다.
네스프레소 고유 정보(object 이름·zone·threshold)는 이 스크립트의 CONFIG와 생성되는 spec JSON에만 있다.
verifier / gate / bbox 코드(whatnext/verifiers)는 범용이다.
"""

import hashlib
import json
import math
import sys
import time
from dataclasses import asdict
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from s01_geometry_experiment import three_way  # noqa: E402  (같은 3-way 지표 정의 재사용)
from whatnext.benchmark import (AblationConfig, ImageSample, build_evidence_report, load_image_dataset,  # noqa: E402
                                   run_evidence_benchmark)
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import VerificationSpec, build_verifier, bbox  # noqa: E402
from whatnext.verifiers.spatial_relation import _load_image, base_decision  # noqa: E402

DEV = AI / "server/data/dev/s01_expert_v1"
SPEC_PATH = AI / "server/data/verification_specs/nespresso_coffee/s01.json"
TEST_DATASET = AI / "server/data/benchmark/static_spatial_v1/dataset.json"
PROCEDURE = AI / "server/data/procedures/nespresso_coffee.v2.json"
DETECTOR_DIR = AI / "models/grounding-dino-tiny"

# ---- 네스프레소 s01 config (이 Step에 대한 사람의 선택. 코드가 아니라 spec으로 내보낸다) ----
CONFIG = {
    "spec_id": "nespresso_coffee.s01.v1", "procedure_id": "nespresso_coffee", "step_id": "s01",
    "verifier_type": "spatial_relation",
    "target": "cup", "reference": "coffee machine", "actor": "human hand",
    "relation_features": ["dx", "dtop", "wr"],
    "zone_inner_margin": 0.10, "zone_outer_margin": 0.25,            # legacy와 동일 절차
    "reference_min_score": 0.30, "target_complete_min_score": 0.45, "target_candidate_min_score": 0.30,
    "actor_candidate_score": 0.30,
    "strong_score_margin": 0.05, "expand_x_margin": 0.25, "expand_y_margin": 0.10,
    "detector": {"name": "grounding-dino-tiny", "candidate_threshold": 0.2, "text_threshold": 0.2, "input_max_edge": 1024},
}
INTERACTION_SUBTYPES = ("cup_moving", "approaching_target", "placing_cup")


def block_of(t):
    """temporal block: A = calibration, B = validation (같은 동작 인접 프레임이 양쪽에 섞이지 않게 시간 구간으로)."""
    return "A" if t < 7.25 or 9.0 <= t < 25.0 else "B"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def new_run(kind):
    out = AI / "server" / "runs" / time.strftime(f"s01_interaction_gate_{kind}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    return out


def detector(labels):
    from whatnext.gdino_detector import GroundingDinoDetector
    t0 = time.perf_counter()
    d = GroundingDinoDetector(DETECTOR_DIR, candidate_threshold=CONFIG["detector"]["candidate_threshold"],
                              text_threshold=CONFIG["detector"]["text_threshold"])
    load_s = time.perf_counter() - t0
    warm = _load_image(next((DEV / "images").glob("*.jpg")), CONFIG["detector"]["input_max_edge"])
    tw = time.perf_counter()
    for _ in range(2):
        d.detect(warm, labels)
    return d, {"model_load_s": round(load_s, 2), "warmup_s": round(time.perf_counter() - tw, 2), "device": d.device}


def dev_annotations():
    return json.loads((DEV / "annotations.json").read_text(encoding="utf-8"))["samples"]


def floor_to(x, step=0.05):
    return math.floor(x / step + 1e-9) * step


def draft_spec(zone_range, gate_thresholds, provenance):
    c = CONFIG
    return {
        "spec_version": "verification_spec/1", "spec_id": c["spec_id"], "procedure_id": c["procedure_id"],
        "step_id": c["step_id"], "verifier_type": c["verifier_type"],
        "detector": {**c["detector"], "labels": [c["reference"], c["target"], c["actor"]]},
        "target_object": {"label": c["target"], "complete_min_score": c["target_complete_min_score"],
                          "candidate_min_score": c["target_candidate_min_score"]},
        "reference_object": {"label": c["reference"], "min_score": c["reference_min_score"]},
        "relation": {"type": "target_zone", "features": c["relation_features"], "normalize_by": "reference_width"},
        "reference_features": {
            "complete_feature_range": zone_range,
            "zone_inner": {k: [round(lo - c["zone_inner_margin"], 3), round(hi + c["zone_inner_margin"], 3)]
                           for k, (lo, hi) in zone_range.items()},
            "zone_outer": {k: [round(lo - c["zone_outer_margin"], 3), round(hi + c["zone_outer_margin"], 3)]
                           for k, (lo, hi) in zone_range.items()},
        },
        "safety_gates": [] if gate_thresholds is None else [{
            "type": "object_interaction", "actor": c["actor"], "target": c["target"],
            "thresholds": gate_thresholds, "on_strong": "INCOMPLETE_EVIDENCE", "on_ambiguous": "UNKNOWN"}],
        "provenance": provenance,
    }


def calibrate():
    out = new_run("calibrate")
    labels = [CONFIG["reference"], CONFIG["target"], CONFIG["actor"]]
    det, sysinfo = detector(labels)
    anns = dev_annotations()
    rows = []
    for a in anns:
        dets, ms = det.detect(_load_image(DEV / a["image"], CONFIG["detector"]["input_max_edge"]), labels)
        rows.append({"a": a, "dets": dets, "ms": ms})

    # 1) Target Zone: dev COMPLETE 전체 (legacy와 동일 절차), 3-label 검출 기준
    feats = CONFIG["relation_features"]
    comp = []
    for r in rows:
        if r["a"]["label"] != "COMPLETE":
            continue
        ref = max((d for d in r["dets"] if d.label == CONFIG["reference"]), key=lambda d: d.score)
        tgt = max((d for d in r["dets"] if d.label == CONFIG["target"]), key=lambda d: d.score)
        f = bbox.relative_features(tgt.box, ref.box)
        comp.append({k: f[k] for k in feats})
    zone_range = {k: [min(f[k] for f in comp), max(f[k] for f in comp)] for k in feats}
    base_spec = VerificationSpec.from_dict(draft_spec(zone_range, None, {}))

    # 2) Interaction gate: block A의 action_in_progress 중 base가 COMPLETE 후보인 프레임에서 actor 관계를 측정
    calib, report = [], []
    for r in rows:
        a = r["a"]
        base, ev, tbox = base_decision(base_spec, r["dets"])
        hands = sorted((d for d in r["dets"] if d.label == CONFIG["actor"] and d.score >= CONFIG["actor_candidate_score"]),
                       key=lambda d: -d.score)
        hrows = []
        for h in hands:
            f = bbox.interaction_features(h.box, tbox) if tbox else None
            hrows.append({"score": round(h.score, 3), "box": list(h.box), "features": f})
        report.append({"frame_id": a["frame_id"], "t": a["timestamp_s"], "block": block_of(a["timestamp_s"]),
                       "label": a["label"], "subtype": a["subtype"], "base": base, "target_box": list(tbox) if tbox else None,
                       "hands": hrows, "detector_ms": r["ms"]})
        if block_of(a["timestamp_s"]) == "A" and a["subtype"] in INTERACTION_SUBTYPES and base == "COMPLETE_EVIDENCE":
            best_h = hrows[0] if hrows else None
            calib.append({"frame_id": a["frame_id"], "hand": best_h})
    pos = [c["hand"] for c in calib if c["hand"]]
    need_x = max(max(0.0, -h["features"]["actor_center_rel_x"], h["features"]["actor_center_rel_x"] - 1.0) for h in pos)
    need_y = max(max(0.0, -h["features"]["actor_center_rel_y"], h["features"]["actor_center_rel_y"] - 1.0) for h in pos)
    gate_t = {"actor_candidate_score": CONFIG["actor_candidate_score"],
              "actor_strong_score": round(floor_to(min(h["score"] for h in pos) - CONFIG["strong_score_margin"]), 2),
              "expand_x": round(need_x + CONFIG["expand_x_margin"], 3),
              "expand_y": round(need_y + CONFIG["expand_y_margin"], 3)}

    # block A 음성 사례(genuine COMPLETE + 손) 점검: 확장 영역에 손 중심이 들어오는지 (spec 확정 전 기록)
    a_neg = []
    for r in report:
        if r["block"] == "A" and r["label"] == "COMPLETE" and r["hands"] and r["target_box"]:
            for h in r["hands"]:
                f = bbox.interaction_features(tuple(h["box"]), tuple(r["target_box"]),
                                              expand_x=gate_t["expand_x"], expand_y=gate_t["expand_y"])
                a_neg.append({"frame_id": r["frame_id"], "score": h["score"], "center_in_region": f["actor_center_in_expanded_target"],
                              "actor_center_rel_y": f["actor_center_rel_y"]})
    provenance = {
        "dev_set": "server/data/dev/s01_expert_v1 (전수자 영상 30장). static_spatial_v1 Test Set 미사용",
        "zone": "dev COMPLETE 17장 feature 범위 ± 0.10(inner) / ± 0.25(outer), legacy s01_ref_v1과 같은 절차 (3-label 검출)",
        "gate_calibration": {
            "block": "A (t < 7.25 s 또는 9.0 ≤ t < 25.0 s)", "frames": [c["frame_id"] for c in calib],
            "rule": {"actor_strong_score": "block A interaction 프레임 최고 actor score의 최솟값 − 0.05 (0.05 단위 내림)",
                     "expand_x": "block A interaction 프레임에서 actor 중심을 포함하는 데 필요한 x 확장 + 0.25",
                     "expand_y": "같은 방식 y 확장 + 0.10",
                     "actor_candidate_score": "0.30 (target 후보 기준과 동일)"},
            "measured": {"min_actor_score": min(h["score"] for h in pos), "need_x": round(need_x, 3), "need_y": round(need_y, 3)},
            "block_a_complete_with_hand_check": a_neg,
        },
        "validation": "block B (7.25 ≤ t < 9.0 s 또는 t ≥ 25.0 s)로 검증. 한 번의 컵 놓기 동작만 있어 A/B interaction 프레임은 같은 동작의 다른 시점",
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    spec = draft_spec(zone_range, gate_t, provenance)
    VerificationSpec.from_dict(spec)  # schema 검증
    SPEC_PATH.parent.mkdir(parents=True, exist_ok=True)
    SPEC_PATH.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "dev_detections.json").write_text(json.dumps({"system": sysinfo, "labels": labels, "frames": report,
                                                         "raw": [{"frame_id": r["a"]["frame_id"], "detections": [asdict(d) for d in r["dets"]]} for r in rows]},
                                                        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "spec_snapshot.json").write_text(SPEC_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    print(out, "spec sha256", sha(SPEC_PATH))
    print(json.dumps(gate_t), json.dumps(provenance["gate_calibration"]["measured"]))
    print("block A COMPLETE+hand check:", json.dumps(a_neg))


class Recorder:
    """verifier.last evidence를 sample별로 모은다 (판정 경로 동일)."""

    def __init__(self, v):
        self.v, self.per, self.name = v, {}, v.name

    def assess(self, step, sample):
        try:
            return self.v.assess(step, sample)
        finally:
            self.per[sample.sample_id] = self.v.last


def interaction_metrics(rows):
    """dev 전용: interaction challenge / false block 지표. rows = gate-on 결과 (base_result, final, dev subtype)."""
    act = [r for r in rows if r.get("subtype") in INTERACTION_SUBTYPES]
    gen = [r for r in rows if r.get("dev_label") == "COMPLETE"]
    ev = lambda r: r["evidence"] or {}  # noqa: E731
    gate = lambda r: (ev(r).get("safety_gates") or [{}])[0]  # noqa: E731
    act_cand = [r for r in act if ev(r).get("base_result") == "COMPLETE_EVIDENCE"]
    detected = lambda r: any(d["label"] == "human hand" and d["score"] >= 0.30 for d in ev(r).get("detected_objects", []))  # noqa: E731
    return {
        "action_in_progress_count": len(act),
        "action_in_progress_base_complete": len(act_cand),
        "actor_detected_in_action_frames": sum(detected(r) for r in act),
        "interaction_detected": sum(gate(r).get("result") in ("strong", "ambiguous") for r in act_cand),
        "interaction_recall_on_base_complete": round(sum(gate(r).get("result") in ("strong", "ambiguous") for r in act_cand)
                                                     / len(act_cand), 4) if act_cand else None,
        "action_in_progress_false_complete": sum(r["predicted"] == "COMPLETE_EVIDENCE" for r in act),
        "action_in_progress_final": {lb: sum(r["predicted"] == lb for r in act)
                                     for lb in ("COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN")},
        "genuine_complete_count": len(gen),
        "genuine_complete_blocked": sum(gate(r).get("result") == "strong" for r in gen),
        "genuine_complete_held_unknown_by_gate": sum(gate(r).get("result") == "ambiguous" for r in gen),
        "false_block_rate": round(sum(gate(r).get("result") in ("strong", "ambiguous") for r in gen) / len(gen), 4) if gen else None,
        "interaction_unknown": sum(gate(r).get("result") == "ambiguous" for r in rows),
    }


def run_variant(spec, det, samples, use_gates, meta):
    v = Recorder(build_verifier(spec, det, use_gates=use_gates))
    recs = run_evidence_benchmark(v, load_procedure(PROCEDURE), samples)
    rows = [{**asdict(r), "correct": r.correct, **meta.get(r.sample_id, {}), "evidence": v.per.get(r.sample_id)} for r in recs]
    return recs, rows, v.name


def evaluate(kind, samples, meta, dataset_id, human_verified):
    out = new_run(kind)
    spec = VerificationSpec.load(SPEC_PATH)
    spec_sha = sha(SPEC_PATH)
    det, sysinfo = detector(spec.detection_labels())
    import torch
    res = {"kind": kind, "spec_path": str(SPEC_PATH.relative_to(AI)), "spec_sha256": spec_sha,
           "spec": json.loads(SPEC_PATH.read_text(encoding="utf-8")), "detector_system": sysinfo, "variants": {}}
    for name, use in (("geometry_only", False), ("geometry_plus_interaction_gate", True)):
        recs, rows, vname = run_variant(spec, det, samples, use, meta)
        rep = build_evidence_report(AblationConfig(f"{spec.spec_id}:{name}"), vname,
                                    {"dataset_id": dataset_id, "n_samples": len(samples), "human_verified": human_verified}, recs)
        var = {"verifier": vname, "metrics_3way": three_way(recs), "metrics_evidence": rep["metrics"], "samples": rows}
        if kind == "dev":
            var["blocks"] = {b: three_way([r for r in recs if meta[r.sample_id]["block"] == b]) for b in ("A", "B")}
            if use:
                var["interaction"] = interaction_metrics(rows)
                var["interaction_blocks"] = {b: interaction_metrics([r for r in rows if r["block"] == b]) for b in ("A", "B")}
        res["variants"][name] = var
    res["peak_cuda_allocated_mib"] = round(torch.cuda.max_memory_allocated() / 2**20) if torch.cuda.is_available() else None
    assert sha(SPEC_PATH) == spec_sha, "spec이 평가 중 바뀌었다"
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)


def dev():
    anns = dev_annotations()
    lab = {"COMPLETE": "COMPLETE_EVIDENCE", "INCOMPLETE": "INCOMPLETE_EVIDENCE", "UNKNOWN": "UNKNOWN"}
    samples = [ImageSample(a["frame_id"], "s01", DEV / a["image"], lab[a["label"]], condition=a["subtype"]) for a in anns]
    meta = {a["frame_id"]: {"dev_label": a["label"], "subtype": a["subtype"], "timestamp_s": a["timestamp_s"],
                            "block": block_of(a["timestamp_s"])} for a in anns}
    evaluate("dev", samples, meta, "s01_expert_v1 (dev)", 0)


def test():
    all_s, _ = load_image_dataset(TEST_DATASET)
    s01 = [s for s in all_s if s.step_id == "s01"]
    assert len(s01) == 14
    ds = {s["sample_id"]: s for s in json.loads(TEST_DATASET.read_text(encoding="utf-8"))["samples"]}
    meta = {s.sample_id: {"condition": ds[s.sample_id]["condition"], "robustness_tags": ds[s.sample_id].get("robustness_tags", []),
                          "photo_no": ds[s.sample_id]["photo_no"]} for s in s01}
    evaluate("test", s01, meta, "static_spatial_v1 s01 (Test Set, 14장)", 14)


if __name__ == "__main__":
    {"calibrate": calibrate, "dev": dev, "test": test}[sys.argv[1]]()
