"""ActorProvider 비교: GDINO actor vs MediaPipe Hand Landmarker (같은 base, 같은 frozen geometry).

  ai/.venv/Scripts/python server/scripts/s01_actor_provider_experiment.py prepare   # s01.mediapipe.json 생성
  ai/.venv/Scripts/python server/scripts/s01_actor_provider_experiment.py dev
  ai/.venv/Scripts/python server/scripts/s01_actor_provider_experiment.py test      # regression benchmark (14장)

A. base only               : s01.decoupled.json, gate off
B. base + GDINO actor      : s01.decoupled.json (기존 C3 방식, actor-only GDINO query)
C. base + MediaPipe hands  : s01.mediapipe.json (base·정책은 B와 동일, gate의 actor_source만 MediaPipe)

C의 gate threshold는 데이터로 calibration하지 않았다: dev block A의 interaction 프레임에서 MediaPipe 검출이 0건이라
calibration 근거가 없다. MediaPipe 기본 confidence(0.5)와 사전에 정한 접촉 규칙을 결과를 보기 전에 고정했다.
"""

import ctypes
import ctypes.wintypes
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from s01_decoupled_experiment import (DEV, LEGACY_DEV_RUN, LEGACY_TEST_RUN, PROCEDURE, SPEC_PATH as DECOUPLED_SPEC,  # noqa: E402
                                      TEST_DATASET, dev_anns, detector, gate_metrics, latency_split, sha, transitions)
from s01_geometry_experiment import three_way  # noqa: E402
from s01_interaction_experiment import INTERACTION_SUBTYPES, Recorder, block_of  # noqa: E402
from whatnext.benchmark import (AblationConfig, ImageSample, build_evidence_report, load_image_dataset,  # noqa: E402
                                   run_evidence_benchmark)
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import VerificationSpec, bbox, build_verifier  # noqa: E402
from whatnext.verifiers.spatial_relation import _load_image  # noqa: E402

MP_SPEC = AI / "server/data/verification_specs/nespresso_coffee/s01.mediapipe.json"
MP_MODEL = AI / "models/mediapipe-hand-landmarker/hand_landmarker.task"
SOURCE = "hand_landmarks"
FINGERTIPS, PALM = [4, 8, 12, 16, 20], [0, 5, 9, 13, 17]   # MediaPipe hand landmark index (provider 고유 순서)
PROVIDER_CONFIG = {"num_hands": 2, "min_detection_confidence": 0.5, "min_presence_confidence": 0.5,
                   "min_tracking_confidence": 0.5}        # MediaPipe 기본값


def peak_rss_mib():
    """현재 프로세스 peak working set (Windows, 표준 라이브러리)."""
    class PMC(ctypes.Structure):
        _fields_ = [("cb", ctypes.wintypes.DWORD), ("PageFaultCount", ctypes.wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    c = PMC()
    c.cb = ctypes.sizeof(PMC)
    k32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
    k32.GetCurrentProcess.restype = ctypes.wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [ctypes.wintypes.HANDLE, ctypes.POINTER(PMC), ctypes.wintypes.DWORD]
    psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return round(c.PeakWorkingSetSize / 2**20)


def provider():
    from whatnext.mediapipe_hands import HandLandmarkActorProvider
    t0 = time.perf_counter()
    p = HandLandmarkActorProvider(MP_MODEL, **PROVIDER_CONFIG)
    return p, round(time.perf_counter() - t0, 2)


def prepare():
    spec = json.loads(DECOUPLED_SPEC.read_text(encoding="utf-8"))
    g = dict(spec["safety_gates"][0])
    g.pop("detection_group")
    g.update({"id": "interaction_gate_mediapipe", "actor_source": SOURCE,
              "thresholds": {"actor_candidate_score": 0.5, "actor_strong_score": 0.5, "expand_x": 0.25, "expand_y": 0.25},
              "keypoint_rule": {"contact_keypoints": FINGERTIPS, "palm_keypoints": PALM,
                                "min_contact_strong": 2, "min_contact_ambiguous": 1}})
    spec["spec_id"] = "nespresso_coffee.s01.mediapipe.v1"
    spec["detection_groups"] = {"base": spec["detection_groups"]["base"]}
    spec["safety_gates"] = [g]
    spec["provenance"] = {
        **{k: spec["provenance"][k] for k in ("base_reference", "dev_set")},
        "base_and_policy": f"base와 on_unknown_strong 정책은 {DECOUPLED_SPEC.name}와 동일 (actor provider만 교체)",
        "actor_provider": {"type": "MediaPipe Hand Landmarker float16/1", "model": str(MP_MODEL.relative_to(AI)),
                           "model_sha256": sha(MP_MODEL), "config": PROVIDER_CONFIG, "runtime": "mediapipe 1.2.2, CPU"},
        "thresholds_not_calibrated": ("dev block A interaction 프레임(6.25/6.5/6.75/7.0 s)에서 MediaPipe 검출 0건 → 데이터 calibration 불가. "
                                      "MediaPipe 기본 confidence 0.5 + 접촉 규칙(손가락 끝 ≥2개가 target box ±0.25 확장 영역 안 = strong, "
                                      "≥1 = ambiguous)을 결과를 보기 전에 고정"),
        "dev_feasibility_probe": ("dev interaction 프레임 8장 중 검출 1장(8.0 s). confidence 0.1, 원본 해상도 1080x1920에서도 1/8 "
                                  "(진단 전용, test 미사용)"),
        "created": time.strftime("%Y-%m-%d %H:%M:%S")}
    VerificationSpec.from_dict(spec)
    MP_SPEC.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(MP_SPEC, sha(MP_SPEC))


def observe_all(prov, samples, target_boxes):
    """조건부 호출과 별개로 모든 프레임을 1회 관측 (hand recall·오검출 측정 전용, 판정에 쓰지 않음)."""
    out = {}
    for s in samples:
        actors, ms = prov.observe(_load_image(s.image, 1024), ["actor"])
        tb = target_boxes.get(s.sample_id)
        out[s.sample_id] = {"n": len(actors), "ms": ms,
                            "max_iou_with_target": max((bbox.iou(a.box, tb) for a in actors), default=0.0) if tb else None,
                            "scores": [round(a.score, 3) for a in actors]}
    return out


def evaluate(kind, samples, meta, dataset_id, hv, legacy_run):
    out = AI / "server" / "runs" / time.strftime(f"s01_actor_provider_{kind}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    det, sysinfo = detector()
    prov, prov_load_s = provider()
    import torch
    torch.cuda.reset_peak_memory_stats()
    variants = {"A_base_only": (DECOUPLED_SPEC, False), "B_base_plus_gdino_actor": (DECOUPLED_SPEC, True),
                "C_base_plus_mediapipe_hands": (MP_SPEC, True)}
    shas = {k: sha(p) for k, (p, _) in variants.items()}
    res = {"kind": kind, "spec_sha256": shas, "detector_system": sysinfo, "provider_load_s": prov_load_s,
           "provider_config": PROVIDER_CONFIG, "variants": {}}
    proc = load_procedure(PROCEDURE)
    for name, (path, use) in variants.items():
        spec = VerificationSpec.load(path)
        v = Recorder(build_verifier(spec, det, use_gates=use, actor_providers={SOURCE: prov}))
        recs = run_evidence_benchmark(v, proc, samples)
        rows = [{**asdict(r), "correct": r.correct, **meta.get(r.sample_id, {}), "evidence": v.per.get(r.sample_id)} for r in recs]
        rep = build_evidence_report(AblationConfig(f"{spec.spec_id}:{name}"), v.name,
                                    {"dataset_id": dataset_id, "n_samples": len(samples), "human_verified": hv}, recs)
        var = {"verifier": v.name, "spec": str(path.relative_to(AI)), "metrics_3way": three_way(recs),
               "latency_ms": rep["metrics"]["latency_ms"], "reliability": rep["metrics"]["reliability"],
               "transitions": transitions(rows), "gate": gate_metrics(rows), "latency_split": latency_split(rows), "samples": rows}
        if kind == "dev":
            var["blocks"] = {b: three_way([r for r in recs if meta[r.sample_id]["block"] == b]) for b in ("A", "B")}
        res["variants"][name] = var
    res["peak_cuda_allocated_mib"] = round(torch.cuda.max_memory_allocated() / 2**20)

    # provider 전수 관측 (판정과 무관): hand recall, cup-missing 프레임 오검출, target 중복 검출
    A = {s["sample_id"]: s for s in res["variants"]["A_base_only"]["samples"]}
    tboxes = {k: tuple((s["evidence"].get("selected") or {}).get("box")) for k, s in A.items() if (s["evidence"].get("selected") or {}).get("box")}
    mp_obs = observe_all(prov, samples, tboxes)
    gd_obs = {}
    for s in samples:
        dets, _ = det.detect(_load_image(s.image, 1024), ["human hand"])
        hands = [d for d in dets if d.score >= 0.30]
        tb = tboxes.get(s.sample_id)
        gd_obs[s.sample_id] = {"n": len(hands), "max_iou_with_target": max((bbox.iou(d.box, tb) for d in hands), default=0.0) if tb else None}
    res["provider_observation"] = {"mediapipe": mp_obs, "gdino_actor_ge_0.30": gd_obs}
    if kind == "dev":
        act = [k for k in A if meta[k].get("subtype") in INTERACTION_SUBTYPES]
        nohand = [k for k in A if meta[k].get("subtype") == "cup_missing"]   # dev 0–6.0 s: 화면에 손 없음
        comp = [k for k in A if meta[k].get("dev_label") == "COMPLETE"]

        def summary(obs):
            return {"hand_recall_on_action_frames": f"{sum(obs[k]['n'] > 0 for k in act)}/{len(act)}",
                    "false_detection_on_no_hand_frames": f"{sum(obs[k]['n'] > 0 for k in nohand)}/{len(nohand)}",
                    "target_duplicate_as_actor(IoU≥0.9) on genuine COMPLETE": f"{sum((obs[k]['max_iou_with_target'] or 0) >= 0.9 for k in comp)}/{len(comp)}"}
        res["provider_summary"] = {"mediapipe": summary(mp_obs), "gdino_actor": summary(gd_obs)}
    else:
        comp = [k for k in A if A[k]["ground_truth"] == "COMPLETE_EVIDENCE"]
        res["provider_summary"] = {n: {"target_duplicate_as_actor(IoU≥0.9) on GT COMPLETE":
                                       f"{sum((o[k]['max_iou_with_target'] or 0) >= 0.9 for k in comp)}/{len(comp)}",
                                       "frames_with_actor": sum(o[k]["n"] > 0 for k in A)}
                                   for n, o in (("mediapipe", mp_obs), ("gdino_actor", gd_obs))}
    res["peak_process_rss_mib"] = peak_rss_mib()

    key = lambda s: (s["evidence"]["base_result"], json.dumps((s["evidence"].get("selected") or {}).get("features")))  # noqa: E731
    V = {n: {s["sample_id"]: s for s in v["samples"]} for n, v in res["variants"].items()}
    legacy = {s["sample_id"]: s for s in json.loads(Path(legacy_run).read_text(encoding="utf-8"))["samples"]}
    res["base_invariance"] = {
        "A_B_C_base_identical": all(key(V["A_base_only"][k]) == key(V[n][k]) for n in V for k in V[n]),
        "A_vs_legacy_prediction_identical": all(V["A_base_only"][k]["predicted"] == legacy[k]["predicted"] for k in legacy)}
    for k, (p, _) in variants.items():
        assert sha(p) == shas[k], f"{k} spec이 평가 중 바뀌었다"
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)


def dev():
    lab = {"COMPLETE": "COMPLETE_EVIDENCE", "INCOMPLETE": "INCOMPLETE_EVIDENCE", "UNKNOWN": "UNKNOWN"}
    anns = dev_anns()
    samples = [ImageSample(a["frame_id"], "s01", DEV / a["image"], lab[a["label"]], condition=a["subtype"]) for a in anns]
    meta = {a["frame_id"]: {"dev_label": a["label"], "subtype": a["subtype"], "timestamp_s": a["timestamp_s"],
                            "block": block_of(a["timestamp_s"])} for a in anns}
    evaluate("dev", samples, meta, "s01_expert_v1 (dev)", 0, LEGACY_DEV_RUN)


def test():
    all_s, _ = load_image_dataset(TEST_DATASET)
    s01 = [s for s in all_s if s.step_id == "s01"]
    ds = {s["sample_id"]: s for s in json.loads(TEST_DATASET.read_text(encoding="utf-8"))["samples"]}
    meta = {s.sample_id: {"condition": ds[s.sample_id]["condition"], "photo_no": ds[s.sample_id]["photo_no"]} for s in s01}
    evaluate("test", s01, meta, "static_spatial_v1 s01 (regression benchmark, 14장)", 14, LEGACY_TEST_RUN)


if __name__ == "__main__":
    {"prepare": prepare, "dev": dev, "test": test}[sys.argv[1]]()
