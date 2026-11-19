#!/usr/bin/env bash
# What-Next GPU 서버 준비 (Ubuntu 22.04/24.04 + NVIDIA GPU. RunPod·Vast.ai의 PyTorch 템플릿, 학교 GPU 서버 등)
#
#   git clone -b feature/ai-server https://github.com/HSU-TtokBuGis/What-Next.git && cd What-Next
#   bash ai/scripts/gpu/setup_linux.sh            # 처음 한 번 (15~30분: 패키지 설치 + llama.cpp CUDA 빌드)
#
# 하는 일: 시스템 패키지(ffmpeg 등) → Python 가상환경 ai/.venv + 패키지 → llama.cpp(b11960, CUDA) 빌드 → cloudflared → 모델 확인
# 모델 파일은 git에 없다 → AI 담당 PC에서 ai/scripts/gpu/push_to_gpu.ps1 로 보낸다 (아래 마지막 안내).
# 환경 변수: LLAMA_TAG(기본 b11960) · TORCH_INDEX(기본 CUDA 12.6 휠) · SKIP_TORCH=1(torch가 이미 있으면 건너뜀)
set -euo pipefail
AI="$(cd "$(dirname "$0")/../.." && pwd)"
LLAMA_TAG="${LLAMA_TAG:-b11960}"
TORCH_INDEX="${TORCH_INDEX:-https://download.pytorch.org/whl/cu126}"
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
SUDO=""; [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null && SUDO="sudo"

say "GPU 확인"
command -v nvidia-smi >/dev/null || { echo "nvidia-smi가 없어요. NVIDIA 드라이버가 있는 GPU 서버에서 실행해 주세요."; exit 1; }
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

say "시스템 패키지 (ffmpeg, 빌드 도구)"
$SUDO apt-get update -qq
DEBIAN_FRONTEND=noninteractive $SUDO apt-get install -y -qq ffmpeg git cmake build-essential python3-venv python3-dev curl ca-certificates libgl1 >/dev/null
command -v nvcc >/dev/null || [ -x /usr/local/cuda/bin/nvcc ] || {
  echo "CUDA 컴파일러(nvcc)가 없어 설치해요 (cuda-toolkit)"; DEBIAN_FRONTEND=noninteractive $SUDO apt-get install -y -qq nvidia-cuda-toolkit >/dev/null; }
export PATH="/usr/local/cuda/bin:$PATH"

say "Python 가상환경 ai/.venv"
[ -x "$AI/.venv/bin/python" ] || python3 -m venv "$AI/.venv"
PY="$AI/.venv/bin/python"
"$PY" -m pip install -q --upgrade pip
if [ "${SKIP_TORCH:-0}" != "1" ]; then
  "$PY" -m pip install -q torch==2.14.1 torchvision==0.29.1 --index-url "$TORCH_INDEX" \
    || "$PY" -m pip install -q torch torchvision --index-url "$TORCH_INDEX"     # 같은 버전이 없으면 그 CUDA의 최신
fi
# 서버에는 화면이 없으므로 opencv는 headless로 (나머지는 requirements.txt 그대로)
sed 's/^opencv-contrib-python==/opencv-contrib-python-headless==/' "$AI/server/requirements.txt" > /tmp/wn_requirements.txt
"$PY" -m pip install -q -r /tmp/wn_requirements.txt
"$PY" -c "import torch; print('torch', torch.__version__, 'CUDA', torch.cuda.is_available())"

say "llama.cpp $LLAMA_TAG (CUDA) 빌드 → ai/runtime/llama/llama-server"
if [ ! -x "$AI/runtime/llama/llama-server" ]; then
  SRC="$AI/runtime/llama.cpp"
  [ -d "$SRC" ] || git clone -q --depth 1 --branch "$LLAMA_TAG" https://github.com/ggml-org/llama.cpp "$SRC" \
    || { echo "태그 $LLAMA_TAG 를 못 받아 최신으로 받아요 (d1의 /v1/systemone이 있는지 확인 필요)"; git clone -q --depth 1 https://github.com/ggml-org/llama.cpp "$SRC"; }
  cmake -S "$SRC" -B "$SRC/build" -DGGML_CUDA=ON -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF >/dev/null
  cmake --build "$SRC/build" --config Release -j "$(nproc)" --target llama-server
  mkdir -p "$AI/runtime/llama"
  cp "$SRC/build/bin/llama-server" "$AI/runtime/llama/"
  cp "$SRC"/build/bin/*.so* "$AI/runtime/llama/" 2>/dev/null || true
fi
"$AI/runtime/llama/llama-server" --version 2>&1 | head -2 || true
strings "$AI/runtime/llama/llama-server" 2>/dev/null | grep -q systemone && echo "d1 판정용 /v1/systemone 지원: 예" || echo "주의: /v1/systemone 문자열을 못 찾음 (d1 판정을 원격으로 돌릴 때 확인)"

say "cloudflared (인터넷 주소용 무료 터널)"
if ! command -v cloudflared >/dev/null && [ ! -x "$AI/runtime/cloudflared" ]; then
  curl -fsSL -o "$AI/runtime/cloudflared" https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64
  chmod +x "$AI/runtime/cloudflared"
fi

say "모델 파일 확인 (ai/models)"
need_analysis=(qwen3-vl-8b)
need_full=(d1-2b qwen3.5-2b qwen3-vl-8b grounding-dino-tiny dinov2-base dinov2-small mediapipe-hand-landmarker)
missing=(); for m in "${need_full[@]}"; do [ -d "$AI/models/$m" ] || missing+=("$m"); done
if [ ${#missing[@]} -eq 0 ]; then echo "모델 모두 있음"; else
  echo "아직 없는 모델: ${missing[*]}"
  echo "→ AI 담당 PC에서 보내기:  powershell -ExecutionPolicy Bypass -File ai\\scripts\\gpu\\push_to_gpu.ps1 -Target <사용자>@<서버IP> -Port <SSH포트> -Mode analysis|full"
fi
echo
echo "준비 끝. 켜기:  bash ai/scripts/gpu/start_gpu.sh analysis   (분석 모델만, 권장)"
echo "              bash ai/scripts/gpu/start_gpu.sh full       (AI 서버 통째로)"
