"""s04 P1 — Focus Area crop + d1-2B constrained choice (FocusAreaChoiceVerifier).

  ai/.venv/Scripts/python server/scripts/s04_focus_choice_experiment.py preview     # dev: crop margin 후보 contact sheet
  ai/.venv/Scripts/python server/scripts/s04_focus_choice_experiment.py dev         # dev: A(whole-image d1) + B(focus choice) 확률 수집
  ai/.venv/Scripts/python server/scripts/s04_focus_choice_experiment.py calibrate   # dev 결과만으로 C의 threshold → spec 확정
  ai/.venv/Scripts/python server/scripts/s04_focus_choice_experiment.py test        # regression 1회 (B·C 동시 산출)

- 이 스크립트와 생성되는 spec JSON에만 Step 고유 정보(머신·캡슐·홀더 문구)가 있다. verifier 코드는 범용.
- Focus Area 출발점: 기존 object_presence prototype의 Focus Area reference range(머신 기준 캡슐 box 합집합).
  그 range를 classifier 경계로 쓰지 않고, 주변 문맥을 위해 FOCUS_MARGIN만큼 넓힌 crop으로만 쓴다.
- C 정책 규칙 (dev 결과를 보기 전에 고정):
    complete_min_prob = max(0.50, floor_0.05(dev 음성 프레임 중 top1=COMPLETE choice인 것의 최대 p) + 0.05)
    음성 = dev GT INCOMPLETE 또는 UNKNOWN (그 프레임에서 COMPLETE는 위험). complete_min_margin / incomplete_min_prob = null
    (p_top1 ≥ 0.5이면 top1이 나머지 선택지 합보다 커서 별도 margin이 중복). test를 보고 바꾸지 않는다.
"""

import hashlib
import json
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import d1_server as srv  # noqa: E402
from s01_geometry_experiment import three_way  # noqa: E402
from s01_interaction_experiment import Recorder, floor_to  # noqa: E402
from smoke_qwen35 import VramPoller, avast_chest_snapshot, gpu_mem_mib  # noqa: E402
from whatnext.benchmark import (AblationConfig, EvidenceRecord, ImageSample, build_evidence_report,  # noqa: E402
                                   load_image_dataset, run_evidence_benchmark)
from whatnext.d1_verifier import D1EvidenceVerifier, D1ServerClient, decision_record  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import VerificationSpec, build_verifier  # noqa: E402
from whatnext.verifiers.choice_models import D1ChoiceModel  # noqa: E402
from whatnext.verifiers.focus_area_choice import PROMPT_VERSION, apply_policy, build_prompt, clip_box, focus_box  # noqa: E402
from whatnext.verifiers.spatial_relation import _load_image  # noqa: E402

DEV = AI / "server/data/dev/s04_expert_v1"
SPECS = AI / "server/data/verification_specs/nespresso_coffee"
SPEC_PATH = SPECS / "s04.focus_area_choice.json"
# 기존 object_presence prototype v1 (dd857166…). P1 PROTOTYPE-GO 후 prototype/s04.json은 focus_area_choice로 교체되어
# 원본은 같은 바이트로 이 경로에 보존한다.
OLD_S04 = SPECS / "s04.object_presence.prototype_v1.json"
TEST_DATASET = AI / "server/data/benchmark/static_spatial_v1/dataset.json"
PROCEDURE = AI / "server/data/procedures/nespresso_coffee.v2.json"
DETECTOR_DIR = AI / "models/grounding-dino-tiny"
PRESENCE_TEST_RUN = AI / "server/runs/s04_presence_test_20261105_110844"
PRESENCE_DEV_RUN = AI / "server/runs/s04_presence_dev_20261105_110824"
C, I, U = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN"
LAB = {"COMPLETE": C, "INCOMPLETE": I, "UNKNOWN": U}

MARGIN_CANDIDATES = (0.15, 0.30, 0.45)   # preview 전용
FOCUS_MARGIN = 0.30                      # preview(dev) contact sheet를 보고 결정 — analysis 기록

CHOICES = [
    {"id": "complete", "evidence": C,
     "description": "캡슐이 홀더 안에 안정적으로 놓여 있고 은박 면이 위로 보인다. 손이 캡슐을 만지고 있지 않다."},
    {"id": "incomplete", "evidence": I,
     "description": "홀더가 보이지만 비어 있거나, 캡슐이 홀더 밖에 있거나, 제대로 자리 잡지 않았거나, 은박 면이 위가 아니다."},
    {"id": "in_progress", "evidence": I,
     "description": "손이나 손가락이 캡슐을 잡고 있거나 홀더에 넣는 중이다."},
    {"id": "not_visible", "evidence": U,
     "description": "홀더가 가려져 있거나 각도 때문에 홀더 안 상태를 확인할 수 없다."},
]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def new_run(kind):
    out = AI / "server/runs" / time.strftime(f"s04_focus_choice_{kind}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    return out


def focus_range():
    """기존 prototype s04(object_presence)의 Focus Area reference range — 읽기만 한다."""
    old = json.loads(OLD_S04.read_text(encoding="utf-8"))
    return old["provenance"]["focus_area_reference"]["range"], sha(OLD_S04)


def focus_box_for(margin):
    rng, _ = focus_range()
    return {"x": [round(rng["x0"][0] - margin, 3), round(rng["x1"][1] + margin, 3)],
            "y": [round(rng["y0"][0] - margin, 3), round(rng["y1"][1] + margin, 3)]}


def spec_dict(policy=None, provenance=None):
    rng, old_sha = focus_range()
    return {
        "spec_version": "verification_spec/1", "spec_id": "nespresso_coffee.s04.focus_area_choice.v1",
        "procedure_id": "nespresso_coffee", "step_id": "s04", "verifier_type": "focus_area_choice", "trigger": "user_check",
        "detector": {"name": "grounding-dino-tiny", "candidate_threshold": 0.2, "text_threshold": 0.2, "input_max_edge": 1024},
        "detection_groups": {"base": ["coffee machine"]},
        "reference_object": {"label": "coffee machine", "min_score": 0.30},
        "target_object": {"label": "capsule", "note": "설명용. detector가 찾지 않는다"},
        "focus_area": {"frame": "reference", "box": focus_box_for(FOCUS_MARGIN), "min_visible_fraction": 0.5,
                       "source_max_edge": 2048, "description": "커피 머신 윗부분 캡슐 홀더 주변을 확대한 사진"},
        "choices": CHOICES,
        "confidence_policy": policy or {"complete_min_prob": None, "complete_min_margin": None, "incomplete_min_prob": None},
        "model": {"provider": "d1", "name": "d1-2b-q8_0", "endpoint": "/v1/systemone", "max_edge": 768},
        "provenance": {"focus_area_origin": {"from": str(OLD_S04.relative_to(AI)), "sha256": old_sha, "range": rng,
                                             "margin": FOCUS_MARGIN},
                       **(provenance or {})},
    }


def detector():
    from whatnext.gdino_detector import GroundingDinoDetector
    t0 = time.perf_counter()
    d = GroundingDinoDetector(DETECTOR_DIR, candidate_threshold=0.2, text_threshold=0.2)
    load_s = time.perf_counter() - t0
    warm = _load_image(next((DEV / "images").glob("*.jpg")), 1024)
    for _ in range(2):
        d.detect(warm, ["coffee machine"])
    return d, {"model_load_s": round(load_s, 2), "device": d.device}


def dev_samples():
    anns = json.loads((DEV / "annotations.json").read_text(encoding="utf-8"))["samples"]
    samples = [ImageSample(a["frame_id"], "s04", DEV / a["image"], LAB[a["label"]], condition=a["subtype"]) for a in anns]
    meta = {a["frame_id"]: {"dev_label": a["label"], "subtype": a["subtype"], "timestamp_s": a["timestamp_s"]} for a in anns}
    return samples, meta


def test_samples():
    all_s, _ = load_image_dataset(TEST_DATASET)
    s04 = [s for s in all_s if s.step_id == "s04"]
    ds = {s["sample_id"]: s for s in json.loads(TEST_DATASET.read_text(encoding="utf-8"))["samples"]}
    meta = {s.sample_id: {"subtype": ds[s.sample_id]["condition"], "photo_no": ds[s.sample_id]["photo_no"]} for s in s04}
    return s04, meta


# ---------------------------------------------------------------- preview (dev only)
def preview():
    from PIL import Image, ImageDraw
    out = new_run("preview")
    det, _ = detector()
    samples, meta = dev_samples()
    tiles = []
    for s in samples:
        img = _load_image(s.image, 2048)
        small = img.copy()
        small.thumbnail((1024, 1024))
        dets, _ = det.detect(small, ["coffee machine"])
        ref = max((d for d in dets if d.label == "coffee machine"), key=lambda d: d.score, default=None)
        row = []
        for m in MARGIN_CANDIDATES:
            sp = VerificationSpec.from_dict({**spec_dict(), "focus_area": {**spec_dict()["focus_area"], "box": focus_box_for(m)}})
            if ref is None:
                row.append(Image.new("RGB", (256, 256), "gray"))
                continue
            k = img.size[0] / small.size[0]
            crop = img.crop(tuple(round(v) for v in clip_box(focus_box(sp, tuple(v * k for v in ref.box), img.size), img.size)))
            crop.thumbnail((256, 256))
            t = Image.new("RGB", (256, 256), "black")
            t.paste(crop, (0, 0))
            row.append(t)
        tile = Image.new("RGB", (256 * len(row), 276), "white")
        for i, t in enumerate(row):
            tile.paste(t, (256 * i, 20))
        ImageDraw.Draw(tile).text((4, 4), f"{s.sample_id[7:]} {meta[s.sample_id]['dev_label']}/{meta[s.sample_id]['subtype']}  "
                                          f"margins {MARGIN_CANDIDATES}", fill="black")
        tiles.append(tile)
    for part in range(0, len(tiles), 12):
        sheet = Image.new("RGB", (tiles[0].size[0] * 2, 276 * 6), "white")
        for i, t in enumerate(tiles[part:part + 12]):
            sheet.paste(t, ((i % 2) * t.size[0], (i // 2) * 276))
        sheet.save(out / f"crops_{part // 12 + 1}.jpg", quality=88)
    print(out)


# ---------------------------------------------------------------- d1 server / run helpers
class Server:
    def __init__(self, out):
        self.out, self.proc = out, None

    def __enter__(self):
        self.chest_before, self.vram_idle = avast_chest_snapshot(), gpu_mem_mib()[0]
        t0 = time.perf_counter()
        self.proc = srv.start(self.out / "llama_server.log")
        self.startup_s = round(srv.wait_ready(self.proc), 2)
        self.t0 = t0
        return self

    def __exit__(self, *exc):
        self.alive = self.proc.poll() is None
        self.proc.terminate()
        try:
            self.proc.wait(15)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.antivirus = {"avast_chest_before": self.chest_before, "avast_chest_after": avast_chest_snapshot(),
                          "llama_exe_present_after": srv.LLAMA.is_file()}


class RecordingWholeImage(D1EvidenceVerifier):
    """A: 기존 whole-image d1 baseline (질문 d1-choice-2class-ko/1, 변경 없음). decision 기록만 추가."""

    def __init__(self, client):
        super().__init__(client)
        self.per = {}

    def assess(self, step, sample):
        try:
            return super().assess(step, sample)
        finally:
            self.per[sample.sample_id] = self.last_decision


def run_focus(samples, meta, spec, det, proc_def):
    model = D1ChoiceModel(D1ServerClient(timeout_s=60.0))
    v = Recorder(build_verifier(spec, det, choice_model=model))
    # warmup 2회 (첫 sample, 지표 제외)
    for _ in range(2):
        v.v.assess(proc_def.step("s04"), samples[0])
    import torch
    torch.cuda.reset_peak_memory_stats()
    poller = VramPoller()
    poller.start()
    recs = run_evidence_benchmark(v, proc_def, samples)
    poller.stop()
    rows = [{**asdict(r), "correct": r.correct, **meta.get(r.sample_id, {}), "evidence": v.per.get(r.sample_id)} for r in recs]
    gpu = {"vram_peak_total_mib_nvidia_smi": poller.peak, "torch_peak_allocated_mib": round(torch.cuda.max_memory_allocated() / 2**20)}
    return recs, rows, gpu, v.name


def relabel(rows, policy, choices):
    """같은 d1 확률에 다른 정책을 적용한 EvidenceRecord (B=정책 없음, C=spec 정책)."""
    out = []
    for r in rows:
        ev = r["evidence"] or {}
        dec = ev.get("decision")
        if dec is None:                      # reference 미검출 등 모델 호출 전 UNKNOWN
            label, rule = r["predicted"], ev.get("rule")
        else:
            label, rule, _ = apply_policy(dec["probabilities"], choices, policy)
        out.append((EvidenceRecord(r["sample_id"], r["step_id"], r["verifier"], r["ground_truth"], label, r["latency_ms"],
                                   r["status"], r.get("error")), rule))
    return out


def summarize(recs_rules, rows, meta):
    recs = [x for x, _ in recs_rules]
    lat = sorted(r.latency_ms for r in recs if r.status == "ok")
    pct = lambda q: lat[min(len(lat) - 1, int(round(q * (len(lat) - 1))))] if lat else None  # noqa: E731
    by_sub, conf = {}, {}
    for (r, rule), row in zip(recs_rules, rows):
        st = meta[r.sample_id]["subtype"]
        d = by_sub.setdefault(st, {"n": 0, "gt": r.ground_truth[:4], "pred": {}})
        d["n"] += 1
        d["pred"][r.predicted[:4]] = d["pred"].get(r.predicted[:4], 0) + 1
        top = ((row["evidence"] or {}).get("decision") or {}).get("top1", "(no_model_call)")
        conf.setdefault(r.ground_truth[:4], {}).setdefault(top, 0)
        conf[r.ground_truth[:4]][top] += 1
    ok = sum(r.status == "ok" for r in recs)
    return {"metrics_3way": three_way(recs),
            "gt_unknown_predictions": {r.sample_id: r.predicted for r in recs if r.ground_truth == U},
            "latency_ms": {"p50": pct(0.5), "p90": pct(0.9), "max": lat[-1] if lat else None,
                           "mean": round(sum(lat) / len(lat), 1) if lat else None,
                           "within_1s": round(sum(x <= 1000 for x in lat) / len(recs), 4),
                           "within_2s": round(sum(x <= 2000 for x in lat) / len(recs), 4)},
            "availability": round(ok / len(recs), 4), "subtypes": by_sub, "choice_confusion_gt_by_top1": conf,
            "per_sample": {r.sample_id: {"gt": r.ground_truth, "pred": r.predicted, "rule": rule} for r, rule in recs_rules}}


def whole_image_summary(recs, verifier, meta):
    rows = [{"sample_id": r.sample_id, "ground_truth": r.ground_truth, "predicted": r.predicted, "latency_ms": r.latency_ms,
             "status": r.status, "decision": verifier.per.get(r.sample_id), **meta[r.sample_id]} for r in recs]
    lat = sorted(r.latency_ms for r in recs if r.status == "ok")
    by_sub = {}
    for r in recs:
        d = by_sub.setdefault(meta[r.sample_id]["subtype"], {"n": 0, "gt": r.ground_truth[:4], "pred": {}})
        d["n"] += 1
        d["pred"][r.predicted[:4]] = d["pred"].get(r.predicted[:4], 0) + 1
    return {"metrics_3way": three_way(recs), "subtypes": by_sub,
            "gt_unknown_predictions": {r.sample_id: r.predicted for r in recs if r.ground_truth == U},
            "latency_ms": {"p50": lat[len(lat) // 2], "p90": lat[min(len(lat) - 1, int(round(0.9 * (len(lat) - 1))))]},
            "samples": rows}


# ---------------------------------------------------------------- dev
def dev():
    out = new_run("dev")
    spec_d = spec_dict(provenance={"status": "dev draft — 정책 없음 (B)"})
    spec = VerificationSpec.from_dict(spec_d)
    (out / "spec_draft.json").write_text(json.dumps(spec_d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    proc_def = load_procedure(PROCEDURE)
    samples, meta = dev_samples()
    det, dsys = detector()
    with Server(out) as s:
        vram_loaded = gpu_mem_mib()[0]
        recs, rows, gpu, name = run_focus(samples, meta, spec, det, proc_def)
        whole = RecordingWholeImage(D1ServerClient(timeout_s=60.0))
        whole_recs = run_evidence_benchmark(whole, proc_def, samples)
    crops = out / "crops"
    crops.mkdir()
    res = {"kind": "dev", "prompt_version": PROMPT_VERSION, "spec_draft_sha256": sha(out / "spec_draft.json"),
           "prompt_example": dict(zip(("state", "instructions", "criteria"), build_prompt(spec, proc_def.step("s04")))),
           "detector_system": dsys, "server": {"startup_s": s.startup_s, "alive_after": s.alive, "vram_idle_mib": s.vram_idle,
                                                "vram_after_d1_load_mib": vram_loaded}, "gpu": gpu, "antivirus": s.antivirus,
           "B_focus_choice_only": summarize(relabel(rows, None, CHOICES), rows, meta),
           "A_whole_image_d1_on_dev": whole_image_summary(whole_recs, whole, meta),
           "samples": rows}
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)


def latest(kind):
    return sorted((AI / "server/runs").glob(f"s04_focus_choice_{kind}_*"))[-1]


# ---------------------------------------------------------------- calibrate (dev 결과만)
def calibrate():
    dev_run = latest("dev")
    res = json.loads((dev_run / "result.json").read_text(encoding="utf-8"))
    rows, meta = res["samples"], dev_samples()[1]
    neg_p, pos_p = [], []
    for r in rows:
        dec = (r["evidence"] or {}).get("decision")
        if not dec:
            continue
        top_ev = dec["choice_evidence"]
        if top_ev == C:
            (pos_p if r["ground_truth"] == C else neg_p).append((r["sample_id"], round(dec["p_top1"], 4)))
    max_neg = max((p for _, p in neg_p), default=0.0)
    pmin = round(max(0.50, floor_to(max_neg) + 0.05), 2)
    policy = {"complete_min_prob": pmin, "complete_min_margin": None, "incomplete_min_prob": None}
    spec_d = spec_dict(policy, provenance={
        "status": "P1 candidate v1 — Focus Area·choice·정책 전부 dev에서만 결정, test 미사용",
        "dev_run": dev_run.name, "dev_set": str(DEV.relative_to(AI)),
        "policy_rule": "complete_min_prob = max(0.50, floor_0.05(dev 음성(GT INCOMPLETE/UNKNOWN) 중 top1=COMPLETE의 최대 p) + 0.05)",
        "dev_negative_complete_top1_p": neg_p, "dev_positive_complete_top1_p": pos_p,
        "focus_margin_reason": "preview contact sheet(dev, s04_focus_choice_preview_20261105_191416): 0.15는 헤드가 열린 "
                               "t013–t016에서 홀더 위쪽 테두리가 잘림, 0.45는 머신 헤드·배경 비중이 커져 홀더가 작아짐 → 0.30 "
                               "(24장 모두 홀더 전체 + 주변 손 위치가 보이는 최소 후보)",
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


# ---------------------------------------------------------------- test (regression 1회)
def saved_baselines():
    from s04_presence_experiment import vlm_s04
    pres = json.loads((PRESENCE_TEST_RUN / "result.json").read_text(encoding="utf-8"))
    return {"vlm_whole_image": vlm_s04(),
            "gdino_object_presence": {"run": PRESENCE_TEST_RUN.name, "metrics_3way": pres["metrics_3way"],
                                      "latency_ms": pres["latency_ms"],
                                      "per_sample": {s["sample_id"]: s["predicted"] for s in pres["samples"]}}}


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
        recs, rows, gpu, name = run_focus(samples, meta, spec, det, proc_def)
    assert sha(SPEC_PATH) == spec_sha
    res = {"kind": "test", "spec": str(SPEC_PATH.relative_to(AI)), "spec_sha256": spec_sha, "detector_system": dsys,
           "server": {"startup_s": s.startup_s, "alive_after": s.alive, "vram_idle_mib": s.vram_idle,
                      "vram_after_d1_load_mib": vram_loaded}, "gpu": gpu, "antivirus": s.antivirus,
           "B_focus_choice_only": summarize(relabel(rows, None, spec.choices), rows, meta),
           "C_focus_conservative": summarize(relabel(rows, spec.confidence_policy, spec.choices), rows, meta),
           "saved_baselines": saved_baselines(), "samples": rows}
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)


if __name__ == "__main__":
    {"preview": preview, "dev": dev, "calibrate": calibrate, "test": test}[sys.argv[1]]()
