"""LiquidAI d1-2B Fast EvidenceVerifier smoke test (3장, Qwen smoke와 같은 sample). 전체 29장이 아니다.

  ai/.venv/Scripts/python server/scripts/smoke_d1.py

Qwen smoke와 같은 절차: 서버 시작 → /health ready = cold startup → 합성 이미지 warmup 1회(측정 제외) →
3장 run_evidence_benchmark (verifier end-to-end latency) → VRAM polling, 서버 생존, Avast 격리함 기록 → 서버 종료.
prediction = d1의 choice 그대로. 확률은 기록만 한다 (threshold 없음).
"""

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
import d1_server as srv  # noqa: E402
from smoke_qwen35 import VramPoller, avast_chest_snapshot, gpu_mem_mib, synthetic_image_url  # noqa: E402
from whatnext.benchmark import AblationConfig, build_evidence_report, load_image_dataset, run_evidence_benchmark  # noqa: E402
from whatnext.d1_verifier import (CHOICE_CRITERIA, QUESTION_INSTRUCTIONS, QUESTION_VERSION,  # noqa: E402
                                     STATE_TEMPLATE, D1EvidenceVerifier, D1ServerClient, InvalidDecision,
                                     build_state)
from whatnext.procedure import load_procedure  # noqa: E402

DATASET = AI / "server/data/benchmark/static_spatial_v1/dataset.json"
PROCEDURE = AI / "server/data/procedures/nespresso_coffee.v2.json"
SMOKE_IDS = ("s01_complete_02", "s04_incomplete_03", "s06_complete_01")  # Qwen smoke와 동일


class RecordingD1Verifier(D1EvidenceVerifier):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.per_sample = {}

    def assess(self, step, sample):
        rec = {"decision": None, "raw_response": None, "parse_ok": False}
        self.per_sample[sample.sample_id] = rec
        try:
            r = super().assess(step, sample)
            rec.update(decision=self.last_decision, parse_ok=True)
            return r
        except InvalidDecision as exc:
            rec["parse_error"] = exc.reason
            raise
        finally:
            rec["raw_response"] = self.last_body


def main():
    run_id = time.strftime("d1_2b_smoke_%Y%m%d_%H%M%S")
    out = AI / "server" / "runs" / run_id
    out.mkdir(parents=True)
    proc_def = load_procedure(PROCEDURE)
    samples_all, meta = load_image_dataset(DATASET)
    samples = [s for sid in SMOKE_IDS for s in samples_all if s.sample_id == sid]
    assert len(samples) == 3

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
        records = run_evidence_benchmark(verifier, proc_def, samples)
        poller.stop()
        alive = server.poll() is None
        report = build_evidence_report(AblationConfig("d1-2b-q8_0_2class_baseline"), verifier.name,
                                       {**meta, "n_samples": 3, "human_verified": 3}, records)
        manifest = json.loads((srv.MODEL_DIR / "download_manifest.json").read_text(encoding="utf-8"))
        log = log_path.read_text(encoding="utf-8", errors="replace")
        result = {
            "run_id": run_id, "status": "completed",
            "model": manifest,
            "runtime": {"binary": str(srv.LLAMA.relative_to(AI)), "args": srv.SERVER_ARGS[2:]},
            "verifier": {"name": verifier.name, "allowed": list(verifier.allowed), "max_edge": verifier.max_edge,
                         "endpoint": "/v1/systemone", "question_type": "choice", "question_version": QUESTION_VERSION,
                         "state_template": STATE_TEMPLATE, "question_instructions": QUESTION_INSTRUCTIONS,
                         "choice_criteria": CHOICE_CRITERIA, "threshold": None,
                         "states": {s.step_id: build_state(proc_def.step(s.step_id)) for s in samples}},
            "startup": {"cold_startup_s": round(startup_s, 2), "process_start_to_result_s": round(time.perf_counter() - t0, 2)},
            "warmup": {"latency_ms": warmup_ms, "raw_response": warm, "excluded_from_metrics": True},
            "gpu": {"vram_idle_mib": vram_idle, "vram_after_load_mib": vram_loaded,
                    "vram_peak_during_smoke_mib": poller.peak, "max_gpu_util_pct": poller.max_util},
            "server_alive_after_samples": alive, "server_exit_code": server.poll(),
            "server_log_error_lines": len(re.findall(r"(?im)\b(error|abort|exception)\b", log)),
            "samples": [{**asdict(r), "correct": r.correct, **verifier.per_sample.get(r.sample_id, {})} for r in records],
            "metrics": report["metrics"],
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
        (out / "smoke_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(out / "smoke_result.json")


if __name__ == "__main__":
    main()
