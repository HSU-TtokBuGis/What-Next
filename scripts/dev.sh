#!/usr/bin/env bash
# What-Next 팀 개발 실행기 (macOS · Linux · Git Bash) — GPU 없어도 된다
#
#   ./scripts/dev.sh                                  # 가짜 AI 서버 + 백엔드
#   ./scripts/dev.sh --expo                           # + 앱(Expo Go, 같은 Wi-Fi 휴대폰)
#   ./scripts/dev.sh --ai https://xxxx.trycloudflare.com --ai-key wn-...     # 팀 공용 진짜 AI
#   ./scripts/dev.sh --reset                          # 가짜 AI 서버의 질문·요청·새 작업을 지우고 시작
#   ./scripts/dev.sh --check pass                     # 가짜 판정 시나리오 (normal | pass | never | error)
#
# 결과: 백엔드 http://127.0.0.1:8900 (앱은 이 주소 하나만 안다) · 가짜 AI 서버 http://127.0.0.1:8800
# 설명서: docs/TEAM_DEV.md   AI API: docs/AI_API_GUIDE.md
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
AI="mock"; AI_KEY_ARG=""; EXPO=0; RESET=0; CHECK=""; BE_PORT=8900; MOCK_PORT=8800
while [ $# -gt 0 ]; do
  case "$1" in
    --ai) AI="$2"; shift 2;;
    --ai-key) AI_KEY_ARG="$2"; shift 2;;
    --expo) EXPO=1; shift;;
    --reset) RESET=1; shift;;
    --check) CHECK="$2"; shift 2;;
    --backend-port) BE_PORT="$2"; shift 2;;
    --mock-port) MOCK_PORT="$2"; shift 2;;
    -h|--help) sed -n 2,11p "$0"; exit 0;;
    *) echo "모르는 옵션: $1"; exit 1;;
  esac
done
LOGS="$ROOT/scripts/.logs"; mkdir -p "$LOGS"
PIDS=()
cleanup() { for p in "${PIDS[@]:-}"; do [ -n "$p" ] && kill "$p" 2>/dev/null || true; done; }
trap cleanup EXIT INT TERM

wait_url() {  # url 횟수
  for _ in $(seq 1 "$2"); do curl -fsS -o /dev/null "$1" 2>/dev/null && return 0; sleep 0.5; done; return 1
}

# ---------- 1) AI 서버 ----------
if [ "$AI" = "mock" ]; then
  VENV="$ROOT/ai/mock/.venv"
  if [ -x "$VENV/bin/python" ]; then VPY="$VENV/bin/python"; elif [ -x "$VENV/Scripts/python.exe" ]; then VPY="$VENV/Scripts/python.exe"; else VPY=""; fi
  if [ -z "$VPY" ]; then
    PY=""
    for c in python3 python; do
      if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then PY="$c"; break; fi
    done
    [ -n "$PY" ] || { echo "Python 3.11 이상이 필요해요 (https://www.python.org/downloads/)"; exit 1; }
    echo "가짜 AI 서버용 Python 환경을 만드는 중 (처음 한 번, 1~2분)..."
    "$PY" -m venv "$VENV"
    if [ -x "$VENV/bin/python" ]; then VPY="$VENV/bin/python"; else VPY="$VENV/Scripts/python.exe"; fi
    "$VPY" -m pip install -q --disable-pip-version-check -r "$ROOT/ai/mock/requirements.txt"
  fi
  MARGS=(-u "$ROOT/ai/mock/mock_ai_server.py" --port "$MOCK_PORT")
  [ "$RESET" = 1 ] && MARGS+=(--reset)
  [ -n "$CHECK" ] && MARGS+=(--check "$CHECK")
  "$VPY" "${MARGS[@]}" >"$LOGS/mock_ai.log" 2>"$LOGS/mock_ai.err.log" &
  PIDS+=($!)
  AI_URL="http://127.0.0.1:$MOCK_PORT"
  wait_url "$AI_URL/mock" 60 || { echo "가짜 AI 서버가 뜨지 않았어요: scripts/.logs/mock_ai.err.log"; exit 1; }
  echo "가짜 AI 서버  $AI_URL   (시나리오 보기·바꾸기: $AI_URL/mock)"
else
  AI_URL="${AI%/}"
  [ -n "$AI_KEY_ARG" ] || echo "주의: --ai-key 없이 공용 AI 서버에 접속하면 401(접속 키)로 거절돼요."
  echo "공용 AI 서버  $AI_URL"
fi

# ---------- 2) 백엔드 ----------
command -v node >/dev/null || { echo "Node.js 22.13 이상이 필요해요 (https://nodejs.org)"; exit 1; }
PORT="$BE_PORT" HOST=0.0.0.0 AI_URL="$AI_URL" AI_KEY="$AI_KEY_ARG" \
  node --disable-warning=ExperimentalWarning "$ROOT/backend/src/server.js" >"$LOGS/backend.log" 2>"$LOGS/backend.err.log" &
PIDS+=($!)
wait_url "http://127.0.0.1:$BE_PORT/api/v1/health" 40 || { echo "백엔드가 뜨지 않았어요: scripts/.logs/backend.err.log"; exit 1; }
H="$(curl -s --max-time 20 "http://127.0.0.1:$BE_PORT/api/v1/health")"
case "$H" in
  *'"ai":true'*) S="AI 연결됨";;
  *AI_KEY*) S="AI 접속 키가 틀렸어요 (--ai-key 확인)";;
  *) S="AI 서버에 연결하지 못했어요 (주소·서버 켜짐 확인)";;
esac
echo "백엔드       http://127.0.0.1:$BE_PORT   ($S)"

# ---------- 3) 앱 ----------
if [ "$EXPO" = 1 ]; then
  IP="$( (ipconfig getifaddr en0 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}') | head -1)"
  [ -n "$IP" ] || IP="127.0.0.1"
  export EXPO_PUBLIC_API_URL="http://$IP:$BE_PORT"
  echo "앱 → 백엔드  $EXPO_PUBLIC_API_URL   (휴대폰과 PC가 같은 Wi-Fi여야 해요)"
  cd "$ROOT/frontend"
  [ -d node_modules ] || npm install
  npx expo start --lan --clear
else
  echo ""
  echo "앱 실행 (다른 터미널):  cd frontend && npx expo start --web   → http://localhost:8081/?api=http://127.0.0.1:$BE_PORT"
  echo "휴대폰으로 보려면:      ./scripts/dev.sh --expo"
  echo "끝내려면 Ctrl+C"
  while true; do
    for p in "${PIDS[@]}"; do kill -0 "$p" 2>/dev/null || { echo "프로세스가 멈췄어요 (scripts/.logs 확인)"; exit 1; }; done
    sleep 2
  done
fi
