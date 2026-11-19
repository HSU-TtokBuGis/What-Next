"""로컬 llama-server 실행기 (공용 runtime/models 읽기 전용). 모델별 스크립트 대신 한 곳에서 설정한다.

  ai/.venv/Scripts/python server/scripts/model_server.py start qwen3-vl-8b      # 전수자 offline 관찰·구조화 (8 GB GPU 단독)
  ai/.venv/Scripts/python server/scripts/model_server.py start qwen3.5-2b       # 수행자 Q&A (작고 빠름)
  ai/.venv/Scripts/python server/scripts/model_server.py start d1-2b            # Visual Check choice model
  ai/.venv/Scripts/python server/scripts/model_server.py health qwen3-vl-8b

RTX 3050 8 GB 기준: d1-2B(≈2.4 GB) + qwen3.5-2B(≈2 GB)는 함께 띄울 수 있다. qwen3-vl-8b(≈6 GB)는 단독으로 띄운다(offline job).
"""

import os
import subprocess
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
from whatnext.llm import OpenAICompatClient  # noqa: E402

# llama.cpp 실행 파일: Windows는 runtime/llama-b11960/llama.exe(serve 하위 명령). Linux GPU 서버는 설치 스크립트가 만든
# runtime/llama/llama-server를 쓴다. 다른 위치면 환경 변수 WHATNEXT_LLAMA_BIN.
RUNTIME = Path(os.environ.get("WHATNEXT_LLAMA_BIN") or (AI / "runtime" / "llama-b11960" / "llama.exe" if sys.platform == "win32"
                                                         else AI / "runtime" / "llama" / "llama-server"))
MODELS = {
    "qwen3-vl-8b": {"port": 8093, "model": "models/qwen3-vl-8b/Qwen3VL-8B-Instruct-Q4_K_M.gguf",
                    "mmproj": "models/qwen3-vl-8b/mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf", "ctx": 16384,
                    "extra": ["--reasoning", "off"]},
    "qwen3.5-2b": {"port": 8091, "model": "models/qwen3.5-2b/Qwen3.5-2B-Q4_K_M.gguf",
                   "mmproj": "models/qwen3.5-2b/mmproj-F16.gguf", "ctx": 8192, "extra": ["--reasoning", "off"]},
    "lfm3-vl-2b": {"port": 8094, "model": "models/lfm3-vl-2b/LFM3-VL-2B-Q8_0.gguf",
                   "mmproj": "models/lfm3-vl-2b/mmproj-LFM3-VL-2B-F16.gguf", "ctx": 8192, "extra": ["--reasoning", "off"]},   # reasoning 모델: 끄지 않으면 출력 예산을 생각에 다 씀 (E15)
    "d1-2b": {"port": 8092, "model": "models/d1-2b/d1-2B-Q8_0.gguf", "mmproj": "models/d1-2b/mmproj-d1-2B-F16.gguf",
              "ctx": 8192, "extra": ["-b", "8192", "-ub", "8192"]},
}


def url(name):
    """로컬 llama-server 또는 원격 GPU 서버(whatnext/remote.py가 설정된 경우)의 모델 주소."""
    from whatnext.remote import model_url
    return model_url(name, MODELS[name]["port"])


def is_remote(name):
    from whatnext.remote import is_remote as _r
    return _r(name)


def command(name):
    m = MODELS[name]
    for p in (RUNTIME, AI / m["model"], AI / m["mmproj"]):
        if not Path(p).is_file():
            raise FileNotFoundError(p)
    sub = [] if "llama-server" in RUNTIME.name else ["serve"]      # 통합 실행 파일(llama serve) / 예전 이름(llama-server)
    return [str(RUNTIME), *sub, "-m", str(AI / m["model"]), "--mmproj", str(AI / m["mmproj"]), "--mmproj-offload",
            "-ngl", "99", "-c", str(m["ctx"]), "-np", "1", *m["extra"], "--host", "127.0.0.1", "--port", str(m["port"])]


def start(name, log_path=None):
    out = open(log_path, "w", encoding="utf-8") if log_path else subprocess.DEVNULL
    proc = subprocess.Popen(command(name), stdout=out, stderr=subprocess.STDOUT, cwd=str(RUNTIME.parent))
    _bind_to_me(proc)
    return proc


# ---------- 남은 llama-server 정리 (2026-11-18) ----------
# AI 서버를 강제로 끄면(창 X, 작업 관리자, Stop-Process) 자식 llama-server가 남아 GPU 메모리를 잡고 있었다.
# 그러면 다음에 켠 서버가 남은 서버를 그대로 쓰거나(같은 포트), 전수자 분석용 Qwen3-VL-8B를 올리지 못했다
# ("qwen3-vl-8b: 300s 안에 ready 아님", GPU 7.8/8 GB). 두 가지로 막는다.
_JOB = None


def _bind_to_me(proc):
    """Windows: 이 Python 프로세스가 어떻게 끝나든 자식 llama-server도 함께 끝나게 Job Object에 넣는다."""
    global _JOB
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        if _JOB is None:
            class Basic(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

            class Io(ctypes.Structure):
                _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

            class Ext(ctypes.Structure):
                _fields_ = [("Basic", Basic), ("Io", Io), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                            ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]
            k.CreateJobObjectW.restype = wintypes.HANDLE
            k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
            k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            h = k.CreateJobObjectW(None, None)
            info = Ext()
            info.Basic.LimitFlags = 0x2000                     # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            k.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info))   # JobObjectExtendedLimitInformation
            _JOB = h                                           # 닫지 않는다: 이 프로세스가 끝날 때 OS가 닫으며 자식을 끝낸다
        k.AssignProcessToJobObject(_JOB, int(proc._handle))
    except Exception as e:  # noqa: BLE001 — 실패해도 서버는 뜬다 (예전처럼 정상 종료 때만 정리)
        print(f"llama-server 자식 묶기 실패 (무시): {e}", flush=True)


def kill_orphans():
    """부모(AI 서버)가 이미 없는 이 runtime의 llama-server를 끝낸다. 다른 AI 서버가 띄운 것(부모가 살아 있음)은 건드리지 않는다."""
    if sys.platform != "win32":
        return []
    ps = ("$r=@(); foreach($p in Get-CimInstance Win32_Process -Filter \"Name='llama.exe'\") {"
          f" if ($p.ExecutablePath -eq '{RUNTIME}' -and -not (Get-Process -Id $p.ParentProcessId -ErrorAction SilentlyContinue)) {{"
          " Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue; $r += $p.ProcessId } }; $r -join ','")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception:  # noqa: BLE001
        return []
    killed = [int(x) for x in out.split(",") if x.strip().isdigit()]
    if killed:
        print(f"남아 있던 llama-server {len(killed)}개를 정리했어요 (이전 AI 서버가 강제로 꺼짐): {killed}", flush=True)
        time.sleep(1.0)                                        # GPU 메모리가 풀릴 시간
    return killed


def wait_ready(name, proc=None, timeout_s=300):
    c, t0 = OpenAICompatClient(url(name)), time.perf_counter()
    while time.perf_counter() - t0 < timeout_s:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"{name} llama-server 종료 (exit {proc.returncode})")
        if c.health():
            return time.perf_counter() - t0
        time.sleep(0.5)
    raise TimeoutError(f"{name}: {timeout_s}s 안에 ready 아님")


if __name__ == "__main__":
    cmd, name = (sys.argv[1:3] + ["health", "qwen3-vl-8b"])[:2] if len(sys.argv) < 3 else sys.argv[1:3]
    if cmd == "health":
        ok = OpenAICompatClient(url(name)).health()
        print("ready" if ok else "not ready")
        sys.exit(0 if ok else 1)
    if cmd == "start":
        print(" ".join(command(name)), flush=True)
        sys.exit(subprocess.call(command(name), cwd=str(RUNTIME.parent)))
    sys.exit(f"unknown: {cmd}")
