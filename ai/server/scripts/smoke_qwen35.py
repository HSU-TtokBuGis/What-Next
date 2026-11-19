"""Qwen3.5-2B Fast EvidenceVerifier smoke test (3장). 전체 29장 benchmark가 아니다.

  ai/.venv/Scripts/python server/scripts/smoke_qwen35.py

1) llama-server 시작 → /health ready까지 = cold startup (per-request latency에 섞지 않음)
2) 합성 이미지 1장으로 warmup (측정 제외)
3) 사람 검수 dataset의 대표 3장을 run_evidence_benchmark로 실행 → verifier end-to-end latency
   (이미지 읽기/전처리 → request → server(vision encode + 추론) → 응답 → parsing → EvidenceResult)
4) nvidia-smi로 VRAM polling, 서버 로그에서 GPU offload 확인 → server/runs/<run_id>/에 기록 후 서버 종료
"""

import base64
import io
import json
import re
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import qwen35_server as srv  # noqa: E402
from whatnext.benchmark import AblationConfig, build_evidence_report, load_image_dataset, run_evidence_benchmark  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.qwen35_verifier import (PROMPT_TEMPLATE, PROMPT_VERSION, InvalidModelOutput,  # noqa: E402
                                         LlamaServerClient, Qwen35EvidenceVerifier, build_prompt)

DATASET = AI / "server/data/benchmark/static_spatial_v1/dataset.json"
PROCEDURE = AI / "server/data/procedures/nespresso_coffee.v2.json"
SMOKE_IDS = ("s01_complete_02", "s04_incomplete_03", "s06_complete_01")  # 각 Step을 대표하는 명확한 사진


def gpu_mem_mib():
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True, timeout=10).stdout.strip().splitlines()[0]
    used, util = (int(x) for x in out.split(","))
    return used, util


class VramPoller(threading.Thread):
    def __init__(self, interval=0.2):
        super().__init__(daemon=True)
        self.interval, self.peak, self.max_util, self._stop = interval, 0, 0, threading.Event()

    def run(self):
        while not self._stop.is_set():
            used, util = gpu_mem_mib()
            self.peak, self.max_util = max(self.peak, used), max(self.max_util, util)
            time.sleep(self.interval)

    def stop(self):
        self._stop.set()
        self.join(5)


class RecordingClient(LlamaServerClient):
    """서버 응답의 timings / usage를 샘플별로 남긴다 (latency 분해용, 측정 경로는 동일)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.last_body = None

    def chat(self, payload):
        self.last_body = super().chat(payload)
        return self.last_body


class RecordingVerifier(Qwen35EvidenceVerifier):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.per_sample = {}

    def assess(self, step, sample):
        rec = {"raw_output": None, "parse_ok": False, "server_timings": None, "usage": None}
        self.per_sample[sample.sample_id] = rec
        self.client.last_body = None  # 이전 요청(warmup 등)의 timings가 섞이지 않게
        try:
            r = super().assess(step, sample)
            rec.update(raw_output=self.last_raw, parse_ok=True)
            return r
        except InvalidModelOutput as exc:
            rec["raw_output"] = exc.raw
            raise
        finally:
            body = self.client.last_body or {}
            rec.update(server_timings=body.get("timings"), usage=body.get("usage"))
            self.client.last_body = None


AVAST_CHEST = Path("C:/ProgramData/Avast Software/Avast/chest/index.xml")


def avast_chest_snapshot():
    """Avast 격리함 상태 (읽기 전용). 접근 불가/미설치면 None."""
    try:
        text = AVAST_CHEST.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    names = re.findall(r"<OrigFileName>([^<]*)</OrigFileName>", text)
    return {"entries": len(names), "llama_entries": [n for n in names if "llama" in n.lower()],
            "mtime": AVAST_CHEST.stat().st_mtime}


def synthetic_image_url():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (576, 768), (128, 128, 128)).save(buf, format="JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def main():
    run_id = time.strftime("qwen35_2b_smoke_%Y%m%d_%H%M%S")
    out = AI / "server" / "runs" / run_id
    out.mkdir(parents=True)
    proc_def = load_procedure(PROCEDURE)
    samples_all, meta = load_image_dataset(DATASET)
    samples = [s for sid in SMOKE_IDS for s in samples_all if s.sample_id == sid]
    assert len(samples) == 3

    vram_idle, _ = gpu_mem_mib()
    chest_before = avast_chest_snapshot()
    llama_present_before = srv.LLAMA.is_file()
    log_path = out / "llama_server.log"
    t0 = time.perf_counter()
    server = srv.start(log_path)
    result = {"run_id": run_id, "status": "started"}
    try:
        startup_s = srv.wait_ready(server)
        vram_loaded, _ = gpu_mem_mib()

        client = RecordingClient(timeout_s=60.0)
        verifier = RecordingVerifier(client)
        step0 = proc_def.step(samples[0].step_id)
        tw = time.perf_counter()
        warm_body = client.chat(verifier.request_payload(step0, synthetic_image_url()))
        warmup_ms = round((time.perf_counter() - tw) * 1000, 1)

        poller = VramPoller()
        poller.start()
        records = run_evidence_benchmark(verifier, proc_def, samples)
        poller.stop()
        server_alive_after = server.poll() is None

        report = build_evidence_report(AblationConfig("qwen35-2b-q4km_2class_baseline"), verifier.name,
                                       {**meta, "n_samples": len(samples), "human_verified": len(samples)}, records)
        log = log_path.read_text(encoding="utf-8", errors="replace")
        offload = re.findall(r"offloaded \d+/\d+ layers to GPU", log)
        cuda_dev = re.findall(r"CUDA\d+[^\n]*RTX[^\n]*", log)[:2]
        result = {
            "run_id": run_id, "status": "completed",
            "model": {"repo": "unsloth/Qwen3.5-2B-GGUF", "revision": "f6d5376be1edb4d416d56da11e5397a961aca8ae",
                      "file": srv.MODEL.name, "mmproj": srv.MMPROJ.name},
            "runtime": {"binary": str(srv.LLAMA.relative_to(AI)), "args": srv.SERVER_ARGS[2:]},
            "verifier": {"name": verifier.name, "allowed": list(verifier.allowed), "max_edge": verifier.max_edge,
                         "max_tokens": verifier.max_tokens, "temperature": 0.0,
                         "prompt_version": PROMPT_VERSION, "prompt_template": PROMPT_TEMPLATE,
                         "prompts": {s.step_id: build_prompt(proc_def.step(s.step_id)) for s in samples}},
            "startup": {"cold_startup_s": round(startup_s, 2), "process_start_to_result_s": round(time.perf_counter() - t0, 2)},
            "warmup": {"latency_ms": warmup_ms, "raw_output": warm_body["choices"][0]["message"].get("content"),
                       "server_timings": warm_body.get("timings"), "excluded_from_metrics": True},
            "gpu": {"vram_idle_mib": vram_idle, "vram_after_load_mib": vram_loaded,
                    "vram_peak_during_smoke_mib": poller.peak, "max_gpu_util_pct": poller.max_util,
                    "server_log_offload": offload, "server_log_cuda_device": cuda_dev},
            "server_alive_after_samples": server_alive_after,
            "server_exit_code": server.poll(),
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
                               "llama_exe_present_before": llama_present_before,
                               "llama_exe_present_after": srv.LLAMA.is_file()}
        (out / "smoke_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(out / "smoke_result.json")


if __name__ == "__main__":
    main()
