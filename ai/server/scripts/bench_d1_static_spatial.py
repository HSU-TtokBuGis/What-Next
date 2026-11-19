"""LiquidAI d1-2B × static_spatial_v1 (29장) baseline benchmark.

  ai/.venv/Scripts/python server/scripts/bench_d1_static_spatial.py

smoke_d1.py와 같은 조건: 같은 서버 옵션(b11960, Q8_0 + mmproj-F16) / /v1/systemone choice 질문
d1-choice-2class-ko/1 / 이미지 전처리(EXIF 회전 + 긴 변 768) / client timeout 60s / runner timeout 없음.
prediction = d1의 choice 그대로 (threshold 없음). 확률 진단은 기록용이며 prediction을 바꾸지 않는다.
결과를 보고 질문·설정을 바꾸지 않는다.
"""

import csv
import json
import math
import re
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import d1_server as srv  # noqa: E402
from smoke_d1 import RecordingD1Verifier  # noqa: E402
from smoke_qwen35 import VramPoller, avast_chest_snapshot, gpu_mem_mib, synthetic_image_url  # noqa: E402
from whatnext.benchmark import AblationConfig, build_evidence_report, load_image_dataset, run_evidence_benchmark  # noqa: E402
from whatnext.d1_verifier import (CHOICE_CRITERIA, QUESTION_INSTRUCTIONS, QUESTION_VERSION,  # noqa: E402
                                     STATE_TEMPLATE, D1ServerClient, build_state)
from whatnext.procedure import load_procedure  # noqa: E402

DATASET = AI / "server/data/benchmark/static_spatial_v1/dataset.json"
PROCEDURE = AI / "server/data/procedures/nespresso_coffee.v2.json"
QWEN_RUN = AI / "server/runs/qwen35_2b_static_spatial_v1_20261104_223645"
CONFIG_NAME = "d1-2b-q8_0_2class_baseline"
C = "COMPLETE_EVIDENCE"


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 4) if xs else None


def probability_diagnostics(samples):
    """진단용. threshold/calibration/cutoff를 만들지 않는다."""
    ok = [s for s in samples if s["status"] == "ok" and s.get("decision")]
    right, wrong = [s for s in ok if s["correct"]], [s for s in ok if not s["correct"]]
    eps = 1e-15
    y = [1.0 if s["ground_truth"] == C else 0.0 for s in ok]
    p = [s["decision"]["p_complete"] for s in ok]
    brier = _mean([(pi - yi) ** 2 for pi, yi in zip(p, y)])
    logloss = _mean([-(yi * math.log(max(pi, eps)) + (1 - yi) * math.log(max(1 - pi, eps))) for pi, yi in zip(p, y)])
    return {
        "n": len(ok),
        "mean_p_correct_class": _mean([s["decision"]["probabilities"][s["ground_truth"]] for s in ok]),
        "mean_confidence_correct": _mean([s["decision"]["selected_probability"] for s in right]),
        "mean_confidence_incorrect": _mean([s["decision"]["selected_probability"] for s in wrong]),
        "mean_margin_correct": _mean([s["decision"]["margin"] for s in right]),
        "mean_margin_incorrect": _mean([s["decision"]["margin"] for s in wrong]),
        "brier_score": brier,
        "binary_log_loss": logloss,
        "reference_constant_0.5": {"brier_score": 0.25, "binary_log_loss": round(math.log(2), 4)},
        "choice_matches_argmax_all": all(s["decision"]["choice_matches_argmax"] for s in ok),
        "note": "positive class = COMPLETE_EVIDENCE, p = P(COMPLETE_EVIDENCE). 진단용, prediction 변경 없음",
    }


def qwen_comparison(d1_m, d1_gpu):
    q = json.loads((QWEN_RUN / "result.json").read_text(encoding="utf-8"))
    qm = q["metrics"]

    def row(name, f):
        return {"metric": name, "qwen3.5-2b": f(qm, q["gpu"].get("vram_peak_during_benchmark_mib")),
                "d1-2b": f(d1_m, d1_gpu)}

    rows = [
        row("accuracy", lambda m, g: m["accuracy"]),
        row("effective_accuracy", lambda m, g: m["effective_accuracy"]),
        row("false_complete_count", lambda m, g: m["false_complete_count"]),
        row("false_complete_rate", lambda m, g: m["false_complete_rate"]),
        row("complete_precision", lambda m, g: m["per_class"][C]["precision"]),
        row("complete_recall", lambda m, g: m["per_class"][C]["recall"]),
        row("incomplete_precision", lambda m, g: m["per_class"]["INCOMPLETE_EVIDENCE"]["precision"]),
        row("incomplete_recall", lambda m, g: m["per_class"]["INCOMPLETE_EVIDENCE"]["recall"]),
        row("macro_f1", lambda m, g: m["macro"]["f1"]),
        row("s01_accuracy", lambda m, g: m["step_accuracy"]["s01"]["accuracy"]),
        row("s04_accuracy", lambda m, g: m["step_accuracy"]["s04"]["accuracy"]),
        row("s06_accuracy", lambda m, g: m["step_accuracy"]["s06"]["accuracy"]),
        row("latency_mean_ms", lambda m, g: m["latency_ms"]["mean"]),
        row("latency_p50_ms", lambda m, g: m["latency_ms"]["p50"]),
        row("latency_p90_ms", lambda m, g: m["latency_ms"]["p90"]),
        row("latency_max_ms", lambda m, g: m["latency_ms"]["max"]),
        row("correct_within_1s_rate", lambda m, g: m["correct_within_1s_rate"]),
        row("correct_within_2s_rate", lambda m, g: m["correct_within_2s_rate"]),
        row("availability", lambda m, g: m["reliability"]["availability"]),
        row("peak_vram_mib", lambda m, g: g),
    ]
    return {"qwen_run": QWEN_RUN.name, "rows": rows,
            "caveat": "Qwen3.5-2B는 Q4_K_M, d1-2B는 Q8_0. 양자화 수준이 다르다. runtime도 b11580 vs b11960"}


def main():
    run_id = time.strftime("d1_2b_static_spatial_v1_%Y%m%d_%H%M%S")
    out = AI / "server" / "runs" / run_id
    out.mkdir(parents=True)
    proc_def = load_procedure(PROCEDURE)
    samples, meta = load_image_dataset(DATASET)
    assert meta["n_samples"] == 29 and meta["human_verified"] == 29, meta
    ds = json.loads(DATASET.read_text(encoding="utf-8"))
    ds_by_id = {s["sample_id"]: s for s in ds["samples"]}
    manifest = json.loads((srv.MODEL_DIR / "download_manifest.json").read_text(encoding="utf-8"))
    config = {
        "run_id": run_id, "config_name": CONFIG_NAME,
        "dataset": {"id": meta["dataset_id"], "path": str(DATASET.relative_to(AI)), "n_samples": 29,
                    "human_verified": 29, "schema_version": ds.get("schema_version")},
        "model": manifest,
        "runtime": {"binary": str(srv.LLAMA.relative_to(AI)), "server_args": srv.SERVER_ARGS[2:],
                    "llama_version": subprocess.run([str(srv.LLAMA), "--version"], capture_output=True, text=True,
                                                    cwd=str(srv.LLAMA.parent)).stdout.strip().splitlines()[:1]},
        "verifier": {"class": "D1EvidenceVerifier", "endpoint": "/v1/systemone", "question_type": "choice",
                     "question_version": QUESTION_VERSION, "state_template": STATE_TEMPLATE,
                     "question_instructions": QUESTION_INSTRUCTIONS, "choice_criteria": CHOICE_CRITERIA,
                     "allowed": ["COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE"], "prediction": "model choice (argmax)",
                     "threshold": None, "max_edge": 768, "client_timeout_s": 60.0, "runner_timeout_s": None,
                     "states": {sid: build_state(proc_def.step(sid)) for sid in ("s01", "s04", "s06")}},
    }
    (out / "config.json").write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    vram_idle, _ = gpu_mem_mib()
    chest_before, llama_before = avast_chest_snapshot(), srv.LLAMA.is_file()
    log_path = out / "llama_server.log"
    t0 = time.perf_counter()
    server = srv.start(log_path)
    result = {"run_id": run_id, "status": "started"}
    try:
        startup_s = srv.wait_ready(server)
        vram_loaded, _ = gpu_mem_mib()
        verifier = RecordingD1Verifier(D1ServerClient(timeout_s=60.0))
        tw = time.perf_counter()
        warm = verifier.client.systemone(verifier.request_payload(proc_def.step("s01"), synthetic_image_url()))
        warmup_ms = round((time.perf_counter() - tw) * 1000, 1)

        poller = VramPoller()
        poller.start()
        tb = time.perf_counter()
        records = run_evidence_benchmark(verifier, proc_def, samples)
        bench_wall_s = time.perf_counter() - tb
        poller.stop()
        alive = server.poll() is None

        report = build_evidence_report(AblationConfig(CONFIG_NAME), verifier.name, meta, records)
        per_sample = []
        for r in records:
            d = ds_by_id[r.sample_id]
            per_sample.append({**asdict(r), "correct": r.correct, **verifier.per_sample.get(r.sample_id, {}),
                               "robustness_tags": d.get("robustness_tags", []), "condition": d.get("condition"),
                               "gt_reason": d.get("reason"), "photo_no": d.get("photo_no"), "image": d.get("image")})
        log = log_path.read_text(encoding="utf-8", errors="replace")
        gpu = {"vram_idle_mib": vram_idle, "vram_after_load_mib": vram_loaded,
               "vram_peak_during_benchmark_mib": poller.peak, "max_gpu_util_pct": poller.max_util}
        result = {
            "run_id": run_id, "status": "completed", "config": config,
            "startup": {"cold_startup_s": round(startup_s, 2), "process_start_to_result_s": round(time.perf_counter() - t0, 2)},
            "warmup": {"latency_ms": warmup_ms, "raw_response": warm, "excluded_from_metrics": True},
            "benchmark_wall_s": round(bench_wall_s, 2), "gpu": gpu,
            "server_alive_after_benchmark": alive, "server_exit_code": server.poll(),
            "server_log_error_lines": len(re.findall(r"(?im)\b(error|abort|exception)\b", log)),
            "metrics": report["metrics"], "ground_truth": report["ground_truth"],
            "probability_diagnostics": probability_diagnostics(per_sample),
            "qwen_comparison": qwen_comparison(report["metrics"], poller.peak),
            "samples": per_sample,
        }
    except Exception as exc:
        result.update(status="failed", error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        server.terminate()
        try:
            server.wait(15)
        except subprocess.TimeoutExpired:
            server.kill()
        result["antivirus"] = {"avast_chest_before": chest_before, "avast_chest_after": avast_chest_snapshot(),
                               "llama_exe_present_before": llama_before, "llama_exe_present_after": srv.LLAMA.is_file()}
        (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if result.get("status") == "completed":
            write_outputs(out, result)
        print(out)


def write_outputs(out, result):
    dump = lambda name, obj: (out / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")  # noqa: E731
    dump("metrics.json", result["metrics"])
    dump("probability_diagnostics.json", result["probability_diagnostics"])
    dump("qwen_comparison.json", result["qwen_comparison"])
    cols = ["sample_id", "step_id", "ground_truth", "predicted", "correct", "latency_ms", "status", "parse_ok",
            "p_complete", "p_incomplete", "selected_probability", "margin", "error", "robustness_tags", "condition",
            "photo_no"]
    with open(out / "per_sample.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for s in result["samples"]:
            d = s.get("decision") or {}
            w.writerow({**{c: s.get(c) for c in cols}, **{k: d.get(k) for k in
                        ("p_complete", "p_incomplete", "selected_probability", "margin")},
                        "robustness_tags": ",".join(s.get("robustness_tags") or [])})
    dump("wrong_samples.json", [s for s in result["samples"] if not s["correct"]])


if __name__ == "__main__":
    main()
