"""LiquidAI LFM3-VL-2B llama-server 실행 / health check. (verifier client와 분리)

  python server/scripts/lfm3vl_server.py start | health

runtime: ai/runtime/llama-b11960 (d1과 공유, 수정하지 않음. model card: b11960 이상 지원). model: ai/models/lfm3-vl-2b.
옵션은 model card의 llama.cpp 예시(--temp 0.1 --top-p 1.0 --top-k 50 --min-p 0.0 --repeat-penalty 1.1
--no-reasoning-preserve)를 따른다. reasoning-format은 기본값(auto).
"""

import subprocess
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
from whatnext.lfm3vl_verifier import DEFAULT_URL, MAX_TOKENS, LFM3VLServerClient  # noqa: E402

LLAMA = AI / "runtime" / "llama-b11960" / "llama.exe"
MODEL_DIR = AI / "models" / "lfm3-vl-2b"
MODEL = MODEL_DIR / "LFM3-VL-2B-Q8_0.gguf"
MMPROJ = MODEL_DIR / "mmproj-LFM3-VL-2B-F16.gguf"
HOST, PORT = "127.0.0.1", 8093

SERVER_ARGS = [
    "serve", "-m", str(MODEL), "--mmproj", str(MMPROJ), "--mmproj-offload",
    "-ngl", "99",
    "-c", str(MAX_TOKENS + 4096),   # 사진(~432 tokens) + prompt + 최대 reasoning/answer
    "-np", "1",
    "--temp", "0.1", "--top-p", "1.0", "--top-k", "50", "--min-p", "0.0", "--repeat-penalty", "1.1",
    "--no-reasoning-preserve",
    "--host", HOST, "--port", str(PORT),
]


def command():
    for p in (LLAMA, MODEL, MMPROJ):
        if not p.is_file():
            raise FileNotFoundError(p)
    return [str(LLAMA), *SERVER_ARGS]


def start(log_path=None):
    out = open(log_path, "w", encoding="utf-8") if log_path else None
    return subprocess.Popen(command(), stdout=out or subprocess.DEVNULL, stderr=subprocess.STDOUT,
                            cwd=str(LLAMA.parent))


def wait_ready(proc=None, timeout_s=180, url=DEFAULT_URL):
    client, t0 = LFM3VLServerClient(url), time.perf_counter()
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
        ok = LFM3VLServerClient().health()
        print("ready" if ok else "not ready")
        sys.exit(0 if ok else 1)
    if cmd == "start":
        print(" ".join(command()), flush=True)
        sys.exit(subprocess.call(command(), cwd=str(LLAMA.parent)))
    sys.exit(f"unknown command: {cmd}")
