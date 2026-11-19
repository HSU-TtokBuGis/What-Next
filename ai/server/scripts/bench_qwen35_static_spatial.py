"""Qwen3.5-2B × static_spatial_v1 (29장) baseline benchmark.

  ai/.venv/Scripts/python server/scripts/bench_qwen35_static_spatial.py

smoke_qwen35.py와 같은 조건: 같은 서버 옵션 / verifier / prompt evidence-2class-ko/1 / temperature 0 / max_tokens 16 /
이미지 전처리(EXIF 회전 + 긴 변 768) / client timeout 60s / runner timeout 없음(실제 latency 측정).
서버 1회 시작 → 합성 이미지 warmup 1회(metric 제외) → 29장 순차 처리 → 결과를 server/runs/<run_id>/에 저장.
결과를 보고 prompt나 설정을 바꾸지 않는다.
"""

import csv
import json
import re
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import qwen35_server as srv  # noqa: E402
from smoke_qwen35 import (RecordingClient, RecordingVerifier, VramPoller, avast_chest_snapshot,  # noqa: E402
                          gpu_mem_mib, synthetic_image_url)
from whatnext.benchmark import AblationConfig, build_evidence_report, load_image_dataset, run_evidence_benchmark  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.qwen35_verifier import PROMPT_TEMPLATE, PROMPT_VERSION, build_prompt  # noqa: E402

DATASET = AI / "server/data/benchmark/static_spatial_v1/dataset.json"
PROCEDURE = AI / "server/data/procedures/nespresso_coffee.v2.json"
CONFIG_NAME = "qwen35-2b-q4km_2class_baseline"


def main():
    run_id = time.strftime("qwen35_2b_static_spatial_v1_%Y%m%d_%H%M%S")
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
        "verifier": {"class": "Qwen35EvidenceVerifier", "allowed": ["COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE"],
                     "max_edge": 768, "max_tokens": 16, "temperature": 0.0, "client_timeout_s": 60.0,
                     "runner_timeout_s": None, "prompt_version": PROMPT_VERSION, "prompt_template": PROMPT_TEMPLATE,
                     "prompts": {sid: build_prompt(proc_def.step(sid)) for sid in ("s01", "s04", "s06")}},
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
        client = RecordingClient(timeout_s=60.0)
        verifier = RecordingVerifier(client)
        tw = time.perf_counter()
        warm = client.chat(verifier.request_payload(proc_def.step(samples[0].step_id), synthetic_image_url()))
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
        result = {
            "run_id": run_id, "status": "completed", "config": config,
            "startup": {"cold_startup_s": round(startup_s, 2), "process_start_to_result_s": round(time.perf_counter() - t0, 2)},
            "warmup": {"latency_ms": warmup_ms, "raw_output": warm["choices"][0]["message"].get("content"),
                       "excluded_from_metrics": True},
            "benchmark_wall_s": round(bench_wall_s, 2),
            "gpu": {"vram_idle_mib": vram_idle, "vram_after_load_mib": vram_loaded,
                    "vram_peak_during_benchmark_mib": poller.peak, "max_gpu_util_pct": poller.max_util},
            "server_alive_after_benchmark": alive, "server_exit_code": server.poll(),
            "server_log_error_lines": len(re.findall(r"(?im)\b(error|abort|exception)\b", log)),
            "server_log_completed_requests": len(re.findall(r"print_timing.*total time", log)),
            "metrics": report["metrics"], "ground_truth": report["ground_truth"],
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
    m, samples = result["metrics"], result["samples"]
    (out / "metrics.json").write_text(json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    cols = ["sample_id", "step_id", "ground_truth", "predicted", "correct", "latency_ms", "status", "parse_ok",
            "raw_output", "error", "robustness_tags", "condition", "photo_no"]
    with open(out / "per_sample.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for s in samples:
            w.writerow({**{c: s.get(c) for c in cols}, "robustness_tags": ",".join(s.get("robustness_tags") or [])})
    wrong = [s for s in samples if not s["correct"]]
    (out / "wrong_samples.json").write_text(json.dumps(wrong, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
