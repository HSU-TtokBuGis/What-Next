"""s06 — 기존 FocusAreaChoiceVerifier를 object state Step(레버 잠금)에 spec만 바꿔 재사용하는 실험.

  ai/.venv/Scripts/python server/scripts/s06_focus_choice_experiment.py focus      # dev: dial range 측정 + crop margin contact sheet
  ai/.venv/Scripts/python server/scripts/s06_focus_choice_experiment.py dev        # dev: A(whole-image d1) + B(focus choice)
  ai/.venv/Scripts/python server/scripts/s06_focus_choice_experiment.py calibrate  # dev 결과만으로 C 정책 → spec 확정
  ai/.venv/Scripts/python server/scripts/s06_focus_choice_experiment.py test       # regression 1회 (B·C 동시)

- core 코드(verifiers/*)는 s04와 같다. 이 스크립트와 spec JSON에만 Step 고유 문구가 있다.
- Focus Area: reference(머신) 기준. 출발점 = dev에서 GDINO가 'lever' query로 잡은 넓은 box(= 상단 dial ring, 폭 ≥ 0.6 ref)의
  합집합 (머신 위쪽, 폭 0.6–0.95 ref인 것만; calibration 보조용으로만 사용, 판정에는 쓰지 않음). 문맥을 위해 FOCUS_MARGIN만큼 넓힌다.
- C 정책 규칙: s04와 같은 규칙을 그대로 쓴다 (dev 결과를 보기 전에 고정).
    complete_min_prob = max(0.50, floor_0.05(dev 음성(GT INCOMPLETE/UNKNOWN) 중 top1=COMPLETE의 최대 p) + 0.05)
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
from s01_interaction_experiment import Recorder, floor_to  # noqa: E402
from s04_focus_choice_experiment import (RecordingWholeImage, Server, relabel, summarize,  # noqa: E402
                                         whole_image_summary)
from smoke_qwen35 import VramPoller, gpu_mem_mib  # noqa: E402
from whatnext.benchmark import ImageSample, load_image_dataset, run_evidence_benchmark  # noqa: E402
from whatnext.d1_verifier import D1ServerClient  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import VerificationSpec, build_verifier  # noqa: E402
from whatnext.verifiers.choice_models import D1ChoiceModel  # noqa: E402
from whatnext.verifiers.focus_area_choice import PROMPT_VERSION, build_prompt, clip_box, focus_box  # noqa: E402
from whatnext.verifiers.spatial_relation import _load_image  # noqa: E402

STEP = "s06"
DEV = AI / "server/data/dev/s06_expert_v1"
SPECS = AI / "server/data/verification_specs/nespresso_coffee"
SPEC_PATH = SPECS / "s06.focus_area_choice.json"
TEST_DATASET = AI / "server/data/benchmark/static_spatial_v1/dataset.json"
PROCEDURE = AI / "server/data/procedures/nespresso_coffee.v2.json"
DETECTOR_DIR = AI / "models/grounding-dino-tiny"
VLM_RUNS = {"qwen3.5-2b": "qwen35_2b_static_spatial_v1_20261104_223645", "d1-2b": "d1_2b_static_spatial_v1_20261104_224921",
            "lfm3-vl-2b no-thinking": "lfm3vl_2b_nothink_static_spatial_v1_20261104_231713"}
C, I, U = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN"
LAB = {"COMPLETE": C, "INCOMPLETE": I, "UNKNOWN": U}
REFERENCE = "coffee machine"
DIAL_QUERY, DIAL_WR, DIAL_MAX_Y1 = "lever", (0.6, 0.95), -0.5   # calibration 보조: 머신 위쪽의 넓은 box = dial ring
MARGIN_CANDIDATES = (0.10, 0.20, 0.30)
FOCUS_MARGIN = 0.20                             # focus contact sheet(dev)를 보고 결정 — provenance에 기록
DIAL_RANGE_FILE = "dial_range.json"

CHOICES = [
    {"id": "locked", "evidence": C,
     "description": "헤드가 닫혀 있고 검은 레버가 화면 기준 왼쪽(약 9시 방향)을 가리킨다. 손이 레버를 잡고 있지 않다."},
    {"id": "not_locked", "evidence": I,
     "description": "레버가 화면 아래쪽이나 오른쪽(약 5–8시 방향)을 가리키거나, 헤드가 열려 있다."},
    {"id": "in_progress", "evidence": I,
     "description": "손이 레버를 잡고 돌리는 중이거나 헤드를 누르고 있다."},
    {"id": "not_visible", "evidence": U,
     "description": "손이나 다른 물체가 레버를 가려 레버 방향을 확인할 수 없다."},
]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def new_run(kind):
    out = AI / "server/runs" / time.strftime(f"s06_focus_choice_{kind}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    return out


def latest(kind):
    return sorted((AI / "server/runs").glob(f"s06_focus_choice_{kind}_*"))[-1]


def dial_range():
    p = latest("focus") / DIAL_RANGE_FILE
    return json.loads(p.read_text(encoding="utf-8")), p


def box_for(rng, m):
    return {"x": [round(rng["x0"][0] - m, 3), round(rng["x1"][1] + m, 3)],
            "y": [round(rng["y0"][0] - m, 3), round(rng["y1"][1] + m, 3)]}


def spec_dict(rng, margin=FOCUS_MARGIN, policy=None, provenance=None):
    return {
        "spec_version": "verification_spec/1", "spec_id": "nespresso_coffee.s06.focus_area_choice.v1",
        "procedure_id": "nespresso_coffee", "step_id": STEP, "verifier_type": "focus_area_choice", "trigger": "user_check",
        "semantic_task": "object_state",
        "detector": {"name": "grounding-dino-tiny", "candidate_threshold": 0.2, "text_threshold": 0.2, "input_max_edge": 1024},
        "detection_groups": {"base": [REFERENCE]},
        "reference_object": {"label": REFERENCE, "min_score": 0.30},
        "target_object": {"label": "lever", "note": "설명용. detector가 찾지 않는다"},
        "focus_area": {"frame": "reference", "box": box_for(rng, margin), "min_visible_fraction": 0.5,
                       "source_max_edge": 2048, "description": "커피 머신 상단 원형 다이얼과 검은 레버 주변을 확대한 사진"},
        "choices": CHOICES,
        "confidence_policy": policy or {"complete_min_prob": None, "complete_min_margin": None, "incomplete_min_prob": None},
        "model": {"provider": "d1", "name": "d1-2b-q8_0", "endpoint": "/v1/systemone", "max_edge": 768},
        "provenance": {"focus_area_origin": {"dial_range": rng, "margin": margin}, **(provenance or {})},
    }


def detector():
    from whatnext.gdino_detector import GroundingDinoDetector
    t0 = time.perf_counter()
    d = GroundingDinoDetector(DETECTOR_DIR, candidate_threshold=0.2, text_threshold=0.2)
    load_s = time.perf_counter() - t0
    warm = _load_image(next((DEV / "images").glob("*.jpg")), 1024)
    for _ in range(2):
        d.detect(warm, [REFERENCE])
    return d, {"model_load_s": round(load_s, 2), "device": d.device}


def dev_samples():
    anns = json.loads((DEV / "annotations.json").read_text(encoding="utf-8"))["samples"]
    samples = [ImageSample(a["frame_id"], STEP, DEV / a["image"], LAB[a["label"]], condition=a["subtype"]) for a in anns]
    meta = {a["frame_id"]: {"dev_label": a["label"], "subtype": a["subtype"], "timestamp_s": a["timestamp_s"]} for a in anns}
    return samples, meta


def test_samples():
    all_s, _ = load_image_dataset(TEST_DATASET)
    ss = [s for s in all_s if s.step_id == STEP]
    ds = {s["sample_id"]: s for s in json.loads(TEST_DATASET.read_text(encoding="utf-8"))["samples"]}
    meta = {s.sample_id: {"subtype": ds[s.sample_id]["condition"], "photo_no": ds[s.sample_id]["photo_no"]} for s in ss}
    return ss, meta


# ---------------------------------------------------------------- focus (dev only)
def focus():
    from PIL import Image, ImageDraw
    out = new_run("focus")
    det, _ = detector()
    samples, meta = dev_samples()
    rows, dials = [], []
    imgs = {}
    for s in samples:
        img = _load_image(s.image, 2048)
        small = img.copy()
        small.thumbnail((1024, 1024))
        dets, _ = det.detect(small, [REFERENCE, DIAL_QUERY])
        k = img.size[0] / small.size[0]
        ref = max((d for d in dets if d.label == REFERENCE), key=lambda d: d.score, default=None)
        row = {"frame_id": s.sample_id, "label": meta[s.sample_id]["dev_label"], "ref": asdict(ref) if ref else None, "dial": None}
        if ref is not None:
            rb = ref.box
            rw = rb[2] - rb[0]
            wide = [d for d in dets if d.label == DIAL_QUERY and DIAL_WR[0] <= (d.box[2] - d.box[0]) / rw <= DIAL_WR[1]
                    and (d.box[3] - rb[3]) / rw <= DIAL_MAX_Y1]
            if wide:
                b = max(wide, key=lambda d: d.score).box
                row["dial"] = {"x0": (b[0] - rb[0]) / rw, "x1": (b[2] - rb[0]) / rw, "y0": (b[1] - rb[3]) / rw, "y1": (b[3] - rb[3]) / rw}
                dials.append(row["dial"])
        rows.append(row)
        imgs[s.sample_id] = (img, tuple(v * k for v in ref.box) if ref else None)
    rng = {k: [round(min(d[k] for d in dials), 3), round(max(d[k] for d in dials), 3)] for k in ("x0", "x1", "y0", "y1")}
    rng["n_frames"] = len(dials)
    (out / DIAL_RANGE_FILE).write_text(json.dumps(rng, indent=2) + "\n", encoding="utf-8")
    (out / "detections.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tiles = []
    for s in samples:
        img, rb = imgs[s.sample_id]
        row = []
        for m in MARGIN_CANDIDATES:
            if rb is None:
                row.append(Image.new("RGB", (220, 220), "gray"))
                continue
            sp = VerificationSpec.from_dict(spec_dict(rng, m))
            crop = img.crop(tuple(round(v) for v in clip_box(focus_box(sp, rb, img.size), img.size)))
            crop.thumbnail((220, 220))
            t = Image.new("RGB", (220, 220), "black")
            t.paste(crop, (0, 0))
            row.append(t)
        tile = Image.new("RGB", (220 * len(row), 238), "white")
        for i, t in enumerate(row):
            tile.paste(t, (220 * i, 18))
        ImageDraw.Draw(tile).text((3, 3), f"{s.sample_id[7:]} {meta[s.sample_id]['dev_label']}/{meta[s.sample_id]['subtype']}",
                                  fill="black")
        tiles.append(tile)
    for part in range(0, len(tiles), 14):
        sheet = Image.new("RGB", (tiles[0].size[0] * 2, 238 * 7), "white")
        for i, t in enumerate(tiles[part:part + 14]):
            sheet.paste(t, ((i % 2) * t.size[0], (i // 2) * 238))
        sheet.save(out / f"crops_{part // 14 + 1}.jpg", quality=88)
    print(out, rng)


# ---------------------------------------------------------------- runs
def run_focus(samples, meta, spec, det, proc_def):
    model = D1ChoiceModel(D1ServerClient(timeout_s=60.0))
    v = Recorder(build_verifier(spec, det, choice_model=model))
    for _ in range(2):  # warmup (지표 제외)
        v.v.assess(proc_def.step(STEP), samples[0])
    import torch
    torch.cuda.reset_peak_memory_stats()
    poller = VramPoller()
    poller.start()
    recs = run_evidence_benchmark(v, proc_def, samples)
    poller.stop()
    rows = [{**asdict(r), "correct": r.correct, **meta.get(r.sample_id, {}), "evidence": v.per.get(r.sample_id)} for r in recs]
    gpu = {"vram_peak_total_mib_nvidia_smi": poller.peak, "torch_peak_allocated_mib": round(torch.cuda.max_memory_allocated() / 2**20),
           "max_gpu_util_pct": poller.max_util}
    return recs, rows, gpu


def dev():
    out = new_run("dev")
    rng, rng_path = dial_range()
    spec_d = spec_dict(rng, provenance={"status": "dev draft — 정책 없음 (B)", "dial_range_file": str(rng_path.relative_to(AI))})
    spec = VerificationSpec.from_dict(spec_d)
    (out / "spec_draft.json").write_text(json.dumps(spec_d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    proc_def = load_procedure(PROCEDURE)
    samples, meta = dev_samples()
    det, dsys = detector()
    with Server(out) as s:
        vram_loaded = gpu_mem_mib()[0]
        recs, rows, gpu = run_focus(samples, meta, spec, det, proc_def)
        whole = RecordingWholeImage(D1ServerClient(timeout_s=60.0))
        whole_recs = run_evidence_benchmark(whole, proc_def, samples)
    res = {"kind": "dev", "prompt_version": PROMPT_VERSION, "spec_draft_sha256": sha(out / "spec_draft.json"),
           "prompt_example": dict(zip(("state", "instructions", "criteria"), build_prompt(spec, proc_def.step(STEP)))),
           "detector_system": dsys, "server": {"startup_s": s.startup_s, "alive_after": s.alive, "vram_idle_mib": s.vram_idle,
                                                "vram_after_d1_load_mib": vram_loaded}, "gpu": gpu, "antivirus": s.antivirus,
           "B_focus_choice_only": summarize(relabel(rows, None, spec.choices), rows, meta),
           "A_whole_image_d1_on_dev": whole_image_summary(whole_recs, whole, meta), "samples": rows}
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)


def calibrate():
    dev_run = latest("dev")
    res = json.loads((dev_run / "result.json").read_text(encoding="utf-8"))
    rows, meta = res["samples"], dev_samples()[1]
    neg_p, pos_p = [], []
    for r in rows:
        dec = (r["evidence"] or {}).get("decision")
        if dec and dec["choice_evidence"] == C:
            (pos_p if r["ground_truth"] == C else neg_p).append((r["sample_id"], round(dec["p_top1"], 4)))
    max_neg = max((p for _, p in neg_p), default=0.0)
    pmin = round(max(0.50, floor_to(max_neg) + 0.05), 2)
    policy = {"complete_min_prob": pmin, "complete_min_margin": None, "incomplete_min_prob": None}
    rng, rng_path = dial_range()
    spec_d = spec_dict(rng, policy=policy, provenance={
        "status": "s06 candidate v1 — Focus Area·choice·정책 전부 dev에서만 결정, test 미사용",
        "dev_run": dev_run.name, "dev_set": str(DEV.relative_to(AI)), "dial_range_file": str(rng_path.relative_to(AI)),
        "focus_area_rule": f"dev에서 '{DIAL_QUERY}' query 중 폭 {DIAL_WR} ref, 아랫변 ≤ {DIAL_MAX_Y1} ref인 box(상단 dial ring) 합집합 ± {FOCUS_MARGIN}",
        "focus_margin_reason": FOCUS_MARGIN_REASON,
        "policy_rule": "complete_min_prob = max(0.50, floor_0.05(dev 음성(GT INCOMPLETE/UNKNOWN) 중 top1=COMPLETE의 최대 p) + 0.05) — s04와 같은 규칙",
        "dev_negative_complete_top1_p": neg_p, "dev_positive_complete_top1_p": pos_p,
        "created": time.strftime("%Y-%m-%d %H:%M:%S")})
    VerificationSpec.from_dict(spec_d)
    SPEC_PATH.write_text(json.dumps(spec_d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    c = summarize(relabel(rows, policy, CHOICES), rows, meta)
    out = new_run("calibrate")
    (out / "spec_snapshot.json").write_text(SPEC_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    (out / "result.json").write_text(json.dumps({"dev_run": dev_run.name, "spec_sha256": sha(SPEC_PATH), "policy": policy,
                                                 "dev_negative_complete_top1_p": neg_p, "dev_positive_complete_top1_p": pos_p,
                                                 "C_focus_conservative_on_dev": c}, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8")
    print(out, "spec sha256", sha(SPEC_PATH), "policy", policy)
    print("neg", neg_p, "pos", pos_p)


FOCUS_MARGIN_REASON = ("focus contact sheet(dev, s06_focus_choice_focus_20261105_202030): 세 후보 모두 dial·레버 전체가 보임. "
                       "0.10은 9시 레버 끝이 crop 왼쪽 경계에 붙음(t026.75, t030), 0.30은 머신 몸체·배경 비중 증가 → 0.20")


def vlm_step():
    """기존 VLM run의 저장된 결과에서 이 Step만 재집계 (재실행 없음)."""
    res = {}
    for name, run in VLM_RUNS.items():
        rs = [s for s in json.loads((AI / "server/runs" / run / "result.json").read_text(encoding="utf-8"))["samples"]
              if s["step_id"] == STEP]
        gc = [s for s in rs if s["ground_truth"] == C]
        gi = [s for s in rs if s["ground_truth"] == I]
        lat = sorted(s["latency_ms"] for s in rs)
        res[name] = {"n": len(rs), "accuracy": round(sum(s["correct"] for s in rs) / len(rs), 4),
                     "false_complete": sum(s["predicted"] == C for s in gi), "n_incomplete": len(gi),
                     "complete_recall": round(sum(s["predicted"] == C for s in gc) / len(gc), 4),
                     "incomplete_recall": round(sum(s["predicted"] == I for s in gi) / len(gi), 4),
                     "latency_mean_ms": round(sum(lat) / len(lat), 1), "latency_max_ms": lat[-1],
                     "per_sample": {s["sample_id"]: s["predicted"] for s in rs}}
    return res


def test():
    out = new_run("test")
    spec_sha = sha(SPEC_PATH)
    spec = VerificationSpec.load(SPEC_PATH)
    (out / "spec_snapshot.json").write_text(SPEC_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    proc_def = load_procedure(PROCEDURE)
    samples, meta = test_samples()
    det, dsys = detector()
    with Server(out) as s:
        vram_loaded = gpu_mem_mib()[0]
        recs, rows, gpu = run_focus(samples, meta, spec, det, proc_def)
    assert sha(SPEC_PATH) == spec_sha
    res = {"kind": "test", "spec": str(SPEC_PATH.relative_to(AI)), "spec_sha256": spec_sha, "detector_system": dsys,
           "server": {"startup_s": s.startup_s, "alive_after": s.alive, "vram_idle_mib": s.vram_idle,
                      "vram_after_d1_load_mib": vram_loaded}, "gpu": gpu, "antivirus": s.antivirus,
           "B_focus_choice_only": summarize(relabel(rows, None, spec.choices), rows, meta),
           "C_focus_conservative": summarize(relabel(rows, spec.confidence_policy, spec.choices), rows, meta),
           "vlm_whole_image_saved": vlm_step(), "samples": rows}
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)


if __name__ == "__main__":
    {"focus": focus, "dev": dev, "calibrate": calibrate, "test": test}[sys.argv[1]]()
