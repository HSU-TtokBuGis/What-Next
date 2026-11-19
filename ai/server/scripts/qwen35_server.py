"""Qwen3.5-2B llama-server 실행 / health check. (verifier client와 분리)

  python server/scripts/qwen35_server.py start     # foreground 실행 (Ctrl+C 종료)
  python server/scripts/qwen35_server.py health    # 0 = ready, 1 = not ready

공용 자산만 읽는다: ai/runtime/llama-b11580 (기존 runtime, 수정하지 않음), ai/models/qwen3.5-2b.
"""

import subprocess
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
from whatnext.qwen35_verifier import DEFAULT_URL, LlamaServerClient  # noqa: E402

LLAMA = AI / "runtime" / "llama-b11580" / "llama.exe"
MODEL_DIR = AI / "models" / "qwen3.5-2b"
MODEL = MODEL_DIR / "Qwen3.5-2B-Q4_K_M.gguf"
MMPROJ = MODEL_DIR / "mmproj-F16.gguf"
HOST, PORT = "127.0.0.1", 8091

SERVER_ARGS = [
    "serve", "-m", str(MODEL), "--mmproj", str(MMPROJ), "--mmproj-offload",
    "-ngl", "99",          # 전 layer GPU
    "-c", "4096",          # 이미지 1장 + 짧은 prompt
    "-np", "1",            # slot 1개 (요청 직렬 처리)
    "--reasoning", "off",  # thinking 비활성
    "--host", HOST, "--port", str(PORT),
]


def command():
    for p in (LLAMA, MODEL, MMPROJ):
        if not p.is_file():
            raise FileNotFoundError(p)
    return [str(LLAMA), *SERVER_ARGS]


def start(log_path=None):
    """서버 프로세스를 띄우고 Popen을 반환한다 (ready를 기다리지 않음)."""
    out = open(log_path, "w", encoding="utf-8") if log_path else None
    return subprocess.Popen(command(), stdout=out or subprocess.DEVNULL, stderr=subprocess.STDOUT,
                            cwd=str(LLAMA.parent))


def wait_ready(proc=None, timeout_s=180, url=DEFAULT_URL):
    """/health가 ok가 될 때까지 기다린다. 반환: 걸린 초 (cold startup time)."""
    client, t0 = LlamaServerClient(url), time.perf_counter()
    while time.perf_counter() - t0 < timeout_s:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"llama-server가 종료됨 (exit {proc.returncode})")
        if client.health():
            return time.perf_counter() - t0
        time.sleep(0.25)
    raise TimeoutError(f"{timeout_s}s 안에 ready가 아님")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "health"
    if cmd == "health":
        ok = LlamaServerClient().health()
        print("ready" if ok else "not ready")
        sys.exit(0 if ok else 1)
    if cmd == "start":
        print(" ".join(command()), flush=True)
        sys.exit(subprocess.call(command(), cwd=str(LLAMA.parent)))
    sys.exit(f"unknown command: {cmd}")
