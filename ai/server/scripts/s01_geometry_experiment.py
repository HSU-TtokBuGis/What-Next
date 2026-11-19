"""s01 Detector + Geometry 실험 (Grounding DINO tiny + machine-relative Target Zone).

  ai/.venv/Scripts/python server/scripts/s01_geometry_experiment.py fit    # dev 검출 → s01_reference.json 생성
  ai/.venv/Scripts/python server/scripts/s01_geometry_experiment.py dev    # dev set 평가 (in-sample)
  ai/.venv/Scripts/python server/scripts/s01_geometry_experiment.py test   # 고정 reference로 static_spatial_v1 s01 14장 평가

데이터 분리:
- fit / dev는 server/data/dev/s01_expert_v1 (전수자 영상 프레임)만 읽는다. static_spatial_v1은 열지 않는다.
- test는 reference를 읽기만 하고 sha256을 기록한다. test 결과로 reference/threshold를 바꾸지 않는다.
"""

import hashlib
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
from whatnext.benchmark import (AblationConfig, ImageSample, build_evidence_report, load_image_dataset,  # noqa: E402
                                   run_evidence_benchmark)
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.s01_geometry import (COMPLETE, CUP, FEATURES, INCOMPLETE, MACHINE, UNKNOWN,  # noqa: E402
                                      S01CupPlacementVerifier, S01Reference, best, features, load_image)

DEV = AI / "server/data/dev/s01_expert_v1"
REFERENCE = DEV / "s01_reference.json"
TEST_DATASET = AI / "server/data/benchmark/static_spatial_v1/dataset.json"
PROCEDURE = AI / "server/data/procedures/nespresso_coffee.v2.json"
DETECTOR_DIR = AI / "models/grounding-dino-tiny"
MAX_EDGE = 1024
DEV_TO_EVIDENCE = {"COMPLETE": COMPLETE, "INCOMPLETE": INCOMPLETE, "UNKNOWN": None}

# dev에서만 정한 값 (fit 단계 근거는 reference JSON의 rationale에 기록)
INNER_MARGIN, OUTER_MARGIN = 0.10, 0.25
MACHINE_MIN_SCORE, CUP_COMPLETE_SCORE, CUP_CANDIDATE_SCORE = 0.30, 0.45, 0.30


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def new_run(kind):
    out = AI / "server" / "runs" / time.strftime(f"s01_gdino_geometry_{kind}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    return out


def detector():
    from whatnext.gdino_detector import GroundingDinoDetector
    t0 = time.perf_counter()
    d = GroundingDinoDetector(DETECTOR_DIR, queries=(MACHINE, CUP))  # legacy 실험과 동일 query (범용 wrapper에 기본값 없음)
    load_s = time.perf_counter() - t0
    warm = load_image(next((DEV / "images").glob("*.jpg")), MAX_EDGE)
    tw = time.perf_counter()
    for _ in range(2):  # CUDA warmup (metric 제외)
        d.detect(warm)
    return d, {"model_load_s": round(load_s, 2), "warmup_s": round(time.perf_counter() - tw, 2), "device": d.device}


def dev_samples():
    ann = json.loads((DEV / "annotations.json").read_text(encoding="utf-8"))
    return ann, [ImageSample(s["frame_id"], "s01", DEV / s["image"], DEV_TO_EVIDENCE[s["label"]] or UNKNOWN,
                             condition=s["subtype"]) for s in ann["samples"]]


def gpu_peak():
    import torch
    return round(torch.cuda.max_memory_allocated() / 2**20) if torch.cuda.is_available() else None


def fit():
    out = new_run("fit")
    ann, samples = dev_samples()
    det, sysinfo = detector()
    rows, comp = [], []
    for s, a in zip(samples, ann["samples"]):
        dets, ms = det.detect(load_image(s.image, MAX_EDGE))
        m, cups = best(dets, MACHINE), [d for d in dets if d.label == CUP]
        top = max(cups, key=lambda d: d.score) if cups else None
        f = features(m.box, top.box) if (m and top) else None
        rows.append({"frame_id": s.sample_id, "label": a["label"], "subtype": a["subtype"], "detector_ms": ms,
                     "machine": asdict(m) if m else None, "top_cup": asdict(top) if top else None, "top_cup_features": f,
                     "detections": [asdict(d) for d in dets]})
        if a["label"] == "COMPLETE":
            comp.append((f, top.score, m.score))
    rng = {k: [min(f[k] for f, _, _ in comp), max(f[k] for f, _, _ in comp)] for k in FEATURES}
    ref = {
        "version": "s01_ref_v1", "source": "server/data/dev/s01_expert_v1 COMPLETE 프레임 (전수자 영상). Test Set 미사용",
        "detector": {"model": "IDEA-Research/grounding-dino-tiny@a2bb814d", "queries": ["coffee machine", "cup"],
                     "candidate_threshold": 0.2, "text_threshold": 0.2, "input_max_edge": MAX_EDGE},
        "complete_feature_range": rng,
        "zone_inner": {k: [round(lo - INNER_MARGIN, 3), round(hi + INNER_MARGIN, 3)] for k, (lo, hi) in rng.items()},
        "zone_outer": {k: [round(lo - OUTER_MARGIN, 3), round(hi + OUTER_MARGIN, 3)] for k, (lo, hi) in rng.items()},
        "machine_min_score": MACHINE_MIN_SCORE, "cup_complete_score": CUP_COMPLETE_SCORE,
        "cup_candidate_score": CUP_CANDIDATE_SCORE,
        "dev_score_stats": {"complete_top_cup_score_min": round(min(c for _, c, _ in comp), 3),
                            "machine_score_min_all_dev": round(min(r["machine"]["score"] for r in rows if r["machine"]), 3)},
        "rationale": [
            "feature는 machine bbox 폭 단위. 컵 아랫변은 프레임 밖으로 잘려 사용하지 않음",
            "zone_inner = dev COMPLETE 17장의 feature 범위 ± 0.10, zone_outer = ± 0.25 (그 사이는 UNKNOWN)",
            "cup_complete_score 0.45: dev COMPLETE의 최저 cup score(0.51)보다 낮게",
            "cup_candidate_score 0.30: dev cup_missing 프레임의 드립 트레이 오검출(0.24)을 후보에서 제외",
            "machine_min_score 0.30: dev 30장 machine score 최저(0.38)보다 낮게",
            "캡슐 그릇 'cup' 오검출(score 최대 0.54)은 dx≈+0.4~+0.6, dtop≈−0.6~−0.9로 zone 밖 → geometry로 배제",
        ],
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    REFERENCE.write_text(json.dumps(ref, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "dev_detections.json").write_text(json.dumps({"system": sysinfo, "rows": rows}, ensure_ascii=False, indent=2)
                                             + "\n", encoding="utf-8")
    (out / "reference_snapshot.json").write_text(REFERENCE.read_text(encoding="utf-8"), encoding="utf-8")
    print(out, "reference sha256", sha(REFERENCE))


def three_way(records):
    """GT(COMPLETE/INCOMPLETE) 기준 3-way 지표. UNKNOWN 예측 = 판단 보류 (accuracy에서는 오답, coverage에서 제외)."""
    rs = [r for r in records if r.ground_truth in (COMPLETE, INCOMPLETE) and r.status == "ok"]
    n = len(rs)
    unk = [r for r in rs if r.predicted == UNKNOWN]
    covered = [r for r in rs if r.predicted != UNKNOWN]
    gt_c = [r for r in rs if r.ground_truth == COMPLETE]
    gt_i = [r for r in rs if r.ground_truth == INCOMPLETE]
    fc = [r for r in gt_i if r.predicted == COMPLETE]
    ratio = lambda a, b: round(a / b, 4) if b else None  # noqa: E731
    return {
        "n_evaluated": n, "accuracy": ratio(sum(r.correct for r in rs), n),
        "false_complete": len(fc), "false_complete_rate": ratio(len(fc), len(gt_i)),
        "complete_recall": ratio(sum(r.predicted == COMPLETE for r in gt_c), len(gt_c)),
        "incomplete_recall": ratio(sum(r.predicted == INCOMPLETE for r in gt_i), len(gt_i)),
        "unknown_count": len(unk), "unknown_rate": ratio(len(unk), n),
        "coverage": ratio(len(covered), n), "selective_accuracy": ratio(sum(r.correct for r in covered), len(covered)),
        "unknown_on_complete": sum(r.predicted == UNKNOWN for r in gt_c),
        "unknown_on_incomplete": sum(r.predicted == UNKNOWN for r in gt_i),
    }


def evaluate(kind, samples, extra):
    out = new_run(kind)
    ref = S01Reference.load(REFERENCE)
    ref_sha = sha(REFERENCE)
    det, sysinfo = detector()
    v = S01CupPlacementVerifier(det, ref, max_edge=MAX_EDGE)
    per = {}
    orig = v.assess

    def assess(step, sample):  # evidence 기록용 래퍼 (판정 경로 동일)
        try:
            return orig(step, sample)
        finally:
            per[sample.sample_id] = v.last
    v.assess = assess
    proc = load_procedure(PROCEDURE)
    records = run_evidence_benchmark(v, proc, samples)
    report = build_evidence_report(AblationConfig(f"s01_gdino_geometry_{kind}"), v.name,
                                   {"dataset_id": extra["dataset"], "n_samples": len(samples),
                                    "human_verified": extra.get("human_verified", 0)}, records)
    rows = [{**asdict(r), "correct": r.correct, **extra.get("meta", {}).get(r.sample_id, {}),
             "evidence": per.get(r.sample_id)} for r in records]
    result = {"kind": kind, "reference_path": str(REFERENCE.relative_to(AI)), "reference_sha256": ref_sha,
              "reference": asdict(ref), "detector_system": sysinfo, "peak_cuda_allocated_mib": gpu_peak(),
              "metrics_3way": three_way(records), "metrics_evidence": report["metrics"], "samples": rows, **extra}
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert sha(REFERENCE) == ref_sha, "reference가 평가 중 바뀌었다"
    print(out)
    return out, result


def dev():
    ann, samples = dev_samples()
    meta = {s["frame_id"]: {"dev_label": s["label"], "subtype": s["subtype"], "timestamp_s": s["timestamp_s"]}
            for s in ann["samples"]}
    evaluate("dev", samples, {"dataset": "s01_expert_v1 (dev, in-sample)", "meta": meta,
                              "note": "reference를 만든 데이터와 같은 데이터로 평가 → 낙관적(in-sample) 수치"})


def test():
    all_s, meta = load_image_dataset(TEST_DATASET)
    s01 = [s for s in all_s if s.step_id == "s01"]
    assert len(s01) == 14
    ds = {s["sample_id"]: s for s in json.loads(TEST_DATASET.read_text(encoding="utf-8"))["samples"]}
    m = {s.sample_id: {"condition": ds[s.sample_id]["condition"], "robustness_tags": ds[s.sample_id].get("robustness_tags", []),
                       "gt_reason": ds[s.sample_id]["reason"], "photo_no": ds[s.sample_id]["photo_no"]} for s in s01}
    evaluate("test", s01, {"dataset": "static_spatial_v1 s01 (Test Set, 14장)", "human_verified": 14, "meta": m,
                           "note": "reference/threshold 고정 후 1회 실행. 결과를 보고 수정하지 않는다"})


if __name__ == "__main__":
    {"fit": fit, "dev": dev, "test": test}[sys.argv[1]]()
