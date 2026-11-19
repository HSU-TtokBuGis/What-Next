"""LiquidAI d1-2B llama-server 실행 / health check. (verifier client와 분리)

  python server/scripts/d1_server.py start     # foreground 실행 (Ctrl+C 종료)
  python server/scripts/d1_server.py health    # 0 = ready, 1 = not ready

공용 자산만 읽는다: ai/runtime/llama-b11960 (d1 전용 신규 runtime; 기존 llama-b11580은 사용·수정하지 않음),
ai/models/d1-2b.
"""

import subprocess
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
from whatnext.d1_verifier import DEFAULT_URL, D1ServerClient  # noqa: E402

LLAMA = AI / "runtime" / "llama-b11960" / "llama.exe"
MODEL_DIR = AI / "models" / "d1-2b"
MODEL = MODEL_DIR / "d1-2B-Q8_0.gguf"
MMPROJ = MODEL_DIR / "mmproj-d1-2B-F16.gguf"
HOST, PORT = "127.0.0.1", 8092

SERVER_ARGS = [
    "serve", "-m", str(MODEL), "--mmproj", str(MMPROJ), "--mmproj-offload",
    "-ngl", "99",                 # 전 layer GPU
    "-c", "8192",                 # state + 사진 1장 (사진 최대 4096 tokens)
    "-b", "8192", "-ub", "8192",  # model card: 질문을 한 batch로 읽음, 사진 최대 budget = ub/2
    "-np", "1",                   # slot 1개 (요청 직렬 처리)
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
    client, t0 = D1ServerClient(url), time.perf_counter()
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
        ok = D1ServerClient().health()
        print("ready" if ok else "not ready")
        sys.exit(0 if ok else 1)
    if cmd == "start":
        print(" ".join(command()), flush=True)
        sys.exit(subprocess.call(command(), cwd=str(LLAMA.parent)))
    sys.exit(f"unknown command: {cmd}")
