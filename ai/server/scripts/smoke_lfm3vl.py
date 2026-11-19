"""LiquidAI LFM3-VL-2B Fast EvidenceVerifier smoke test (3장, Qwen/d1 smoke와 같은 sample). 전체 29장이 아니다.

  ai/.venv/Scripts/python server/scripts/smoke_lfm3vl.py            # smoke 3장
  ai/.venv/Scripts/python server/scripts/smoke_lfm3vl.py --all      # 29장 baseline (사용자 확인 후 별도 실행)

같은 절차: 서버 시작 → ready = cold startup → 합성 이미지 warmup 1회(metric 제외) → run_evidence_benchmark →
VRAM polling, 서버 생존, Avast 격리함 기록 → 서버 종료. prediction = final answer label (reasoning은 저장만).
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
import lfm3vl_server as srv  # noqa: E402
from smoke_qwen35 import VramPoller, avast_chest_snapshot, gpu_mem_mib, synthetic_image_url  # noqa: E402
from whatnext.benchmark import AblationConfig, build_evidence_report, load_image_dataset, run_evidence_benchmark  # noqa: E402
from whatnext.lfm3vl_verifier import (MAX_TOKENS, SAMPLING, SEED, LFM3VLEvidenceVerifier,  # noqa: E402
                                         LFM3VLServerClient)
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.qwen35_verifier import PROMPT_TEMPLATE, PROMPT_VERSION, InvalidModelOutput, build_prompt  # noqa: E402

DATASET = AI / "server/data/benchmark/static_spatial_v1/dataset.json"
PROCEDURE = AI / "server/data/procedures/nespresso_coffee.v2.json"
SMOKE_IDS = ("s01_complete_02", "s04_incomplete_03", "s06_complete_01")  # Qwen / d1 smoke와 동일
CONFIG_NAME = "lfm3-vl-2b-q8_0_2class_think_baseline"
CLIENT_TIMEOUT_S = 180.0


class RecordingLFM3VLVerifier(LFM3VLEvidenceVerifier):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.per_sample = {}

    def assess(self, step, sample):
        rec = {"parse_ok": False}
        self.per_sample[sample.sample_id] = rec
        try:
            r = super().assess(step, sample)
            rec["parse_ok"] = True
            return r
        except InvalidModelOutput as exc:
            rec["parse_error"] = repr(exc.raw)[:500]
            raise
        finally:
            last = self.last or {}
            usage, timings = last.get("usage") or {}, last.get("timings") or {}
            rec.update(raw_content=last.get("raw_content"), final=last.get("final"), reasoning=last.get("reasoning"),
                       reasoning_chars=len(last.get("reasoning") or ""), finish_reason=last.get("finish_reason"),
                       completion_tokens=usage.get("completion_tokens"), prompt_tokens=usage.get("prompt_tokens"),
                       server_timings=timings or None)


def count_tokens(client, text):
    if not text:
        return 0
    try:
        status, body = client.transport(client.base_url + "/tokenize", {"content": text}, 30.0)
        return len(body["tokens"]) if status == 200 else None
    except Exception:
        return None


def render_check(client, payload):
    """서버가 실제로 렌더링한 prompt의 끝부분 (thinking ON이면 '<think>', OFF면 '<think></think>'로 끝남)."""
    try:
        status, body = client.transport(client.base_url + "/apply-template", {"messages": payload["messages"]}, 30.0)
        p = body.get("prompt", "") if status == 200 and isinstance(body, dict) else ""
        return {"status": status, "prompt_tail": p[-80:], "ends_with_empty_think": p.rstrip().endswith("<think></think>"),
                "ends_with_open_think": p.rstrip().endswith("<think>")}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def main(run_all=False, no_think=False):
    global CONFIG_NAME
    if no_think:  # 유일한 변경: 서버의 thinking mode (chat template enable_thinking=false)
        srv.SERVER_ARGS = srv.SERVER_ARGS + ["--reasoning", "off"]
        CONFIG_NAME = "lfm3-vl-2b-q8_0_2class_nothink_baseline"
    kind = "static_spatial_v1" if run_all else "smoke"
    run_id = time.strftime(f"lfm3vl_2b_{'nothink_' if no_think else ''}{kind}_%Y%m%d_%H%M%S")
    out = AI / "server" / "runs" / run_id
    out.mkdir(parents=True)
    proc_def = load_procedure(PROCEDURE)
    samples_all, meta = load_image_dataset(DATASET)
    samples = samples_all if run_all else [s for sid in SMOKE_IDS for s in samples_all if s.sample_id == sid]
    assert len(samples) == (29 if run_all else 3)
    ds_by_id = {s["sample_id"]: s for s in json.loads(DATASET.read_text(encoding="utf-8"))["samples"]}
    manifest = json.loads((srv.MODEL_DIR / "download_manifest.json").read_text(encoding="utf-8"))
    config = {
        "run_id": run_id, "config_name": CONFIG_NAME, "n_samples": len(samples), "model": manifest,
        "runtime": {"binary": str(srv.LLAMA.relative_to(AI)), "server_args": srv.SERVER_ARGS[2:]},
        "verifier": {"class": "LFM3VLEvidenceVerifier", "endpoint": "/v1/chat/completions",
                     "prompt_version": PROMPT_VERSION, "prompt_template": PROMPT_TEMPLATE,
                     "prompt_note": "Qwen3.5-2B baseline과 동일한 prompt 텍스트",
                     "prompts": {sid: build_prompt(proc_def.step(sid)) for sid in ("s01", "s04", "s06")},
                     "sampling": SAMPLING, "max_tokens": MAX_TOKENS, "seed": SEED,
                     "thinking": "off (--reasoning off)" if no_think else "default (on)",
                     "reasoning_format": "server default (auto) → reasoning_content", "prediction": "final answer label",
                     "allowed": ["COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE"], "max_edge": 768,
                     "client_timeout_s": CLIENT_TIMEOUT_S, "runner_timeout_s": None},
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
        verifier = RecordingLFM3VLVerifier(LFM3VLServerClient(timeout_s=CLIENT_TIMEOUT_S))
        tw = time.perf_counter()
        warm = verifier.client.chat(verifier.request_payload(proc_def.step("s01"), synthetic_image_url()))
        warmup_ms = round((time.perf_counter() - tw) * 1000, 1)
        wmsg = warm["choices"][0]["message"]
        template_check = render_check(verifier.client,
                                      verifier.request_payload(proc_def.step("s01"), synthetic_image_url()))

        poller = VramPoller()
        poller.start()
        tb = time.perf_counter()
        records = run_evidence_benchmark(verifier, proc_def, samples)
        bench_wall_s = time.perf_counter() - tb
        poller.stop()
        alive = server.poll() is None
        if alive:  # 기록용 token 수 (latency 측정 이후, 같은 tokenizer)
            for rec in verifier.per_sample.values():
                for key, text in (("reasoning_tokens", rec.get("reasoning")), ("final_tokens", rec.get("final"))):
                    rec[key] = count_tokens(verifier.client, text)
        report = build_evidence_report(AblationConfig(CONFIG_NAME), verifier.name,
                                       {**meta, "n_samples": len(samples), "human_verified": len(samples)}, records)
        log = log_path.read_text(encoding="utf-8", errors="replace")
        per_sample = []
        for r in records:
            d = ds_by_id[r.sample_id]
            per_sample.append({**asdict(r), "correct": r.correct, **verifier.per_sample.get(r.sample_id, {}),
                               "robustness_tags": d.get("robustness_tags", []), "condition": d.get("condition"),
                               "gt_reason": d.get("reason"), "photo_no": d.get("photo_no")})
        result = {
            "run_id": run_id, "status": "completed", "config": config,
            "startup": {"cold_startup_s": round(startup_s, 2), "process_start_to_result_s": round(time.perf_counter() - t0, 2)},
            "warmup": {"latency_ms": warmup_ms, "content": wmsg.get("content"),
                       "reasoning_chars": len(wmsg.get("reasoning_content") or ""),
                       "finish_reason": warm["choices"][0].get("finish_reason"), "usage": warm.get("usage"),
                       "excluded_from_metrics": True},
            "template_check": template_check,
            "benchmark_wall_s": round(bench_wall_s, 2),
            "gpu": {"vram_idle_mib": vram_idle, "vram_after_load_mib": vram_loaded,
                    "vram_peak_mib": poller.peak, "max_gpu_util_pct": poller.max_util},
            "server_alive_after_samples": alive, "server_exit_code": server.poll(),
            "server_log_error_lines": len(re.findall(r"(?im)\b(error|abort|exception)\b", log)),
            "metrics": report["metrics"], "samples": per_sample,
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
        chest_after = avast_chest_snapshot()
        time.sleep(15)  # Avast 격리 반영이 늦을 수 있음 (이전 run: 실행 직후 snapshot에는 미반영)
        result["antivirus"] = {"avast_chest_before": chest_before, "avast_chest_after": chest_after,
                               "avast_chest_after_15s": avast_chest_snapshot(),
                               "llama_exe_present_before": llama_before, "llama_exe_present_after_15s": srv.LLAMA.is_file()}
        (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if result.get("status") == "completed":
            (out / "metrics.json").write_text(json.dumps(result["metrics"], ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8")
            cols = ["sample_id", "step_id", "ground_truth", "predicted", "correct", "latency_ms", "status", "parse_ok",
                    "final", "finish_reason", "completion_tokens", "reasoning_tokens", "final_tokens", "reasoning_chars",
                    "error", "robustness_tags"]
            with open(out / "per_sample.csv", "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
                w.writeheader()
                for s in result["samples"]:
                    w.writerow({**s, "robustness_tags": ",".join(s.get("robustness_tags") or [])})
            (out / "wrong_samples.json").write_text(json.dumps([s for s in result["samples"] if not s["correct"]],
                                                               ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(out)


if __name__ == "__main__":
    main(run_all="--all" in sys.argv[1:], no_think="--no-think" in sys.argv[1:])
