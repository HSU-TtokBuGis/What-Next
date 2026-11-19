#!/usr/bin/env bash
# What-Next GPU 서버 켜기 (setup_linux.sh 다음)
#
#   bash ai/scripts/gpu/start_gpu.sh analysis   # 분석 모델(Qwen3-VL-8B)만 GPU 서버에서 → AI 담당 PC의 AI 서버가 붙는다 (권장)
#   bash ai/scripts/gpu/start_gpu.sh full       # AI 서버 통째로 GPU 서버에서 → 팀 백엔드가 이 주소로 바로 붙는다
#   ... --no-tunnel                             # 터널 없이 (RunPod 공개 포트·학교 내부망처럼 이미 주소가 있을 때)
#
# 키는 ai/.gpu_key 에 만든다(처음 한 번, git 제외). 마지막에 연결 정보를 화면에 보여 준다.
set -euo pipefail
AI="$(cd "$(dirname "$0")/../.." && pwd)"
MODE="${1:-analysis}"; TUNNEL=1; [ "${2:-}" = "--no-tunnel" ] && TUNNEL=0
PY="$AI/.venv/bin/python"; [ -x "$PY" ] || { echo "먼저 bash ai/scripts/gpu/setup_linux.sh 를 실행해 주세요"; exit 1; }
CF="$(command -v cloudflared || echo "$AI/runtime/cloudflared")"
LOGS="$AI/server/runs"; mkdir -p "$LOGS"
KEYF="$AI/.gpu_key"; [ -s "$KEYF" ] || { "$PY" -c "import secrets; print('wn-gpu-' + secrets.token_urlsafe(24))" > "$KEYF"; chmod 600 "$KEYF"; }
KEY="$(cat "$KEYF")"
PIDS=(); cleanup() { for p in "${PIDS[@]:-}"; do kill "$p" 2>/dev/null || true; done; }; trap cleanup EXIT INT TERM

case "$MODE" in
  analysis|all)
    PORT=8890
    "$PY" -u "$AI/server/scripts/model_gateway.py" --models "$MODE" --key "$KEY" --start --port $PORT > "$LOGS/gateway.log" 2>&1 &
    PIDS+=($!); WHAT="모델 게이트웨이 ($MODE)";;
  full)
    PORT=8800
    STORE="$AI/server/runs/team_store"
    "$PY" "$AI/server/scripts/prepare_mobile_store.py" --store "$STORE" >/dev/null
    WHATNEXT_ACCESS_KEY="$KEY" "$PY" -u "$AI/server/scripts/whatnext_server.py" --start-models --host 127.0.0.1 --port $PORT \
      --store "$STORE" --experiment-log > "$LOGS/ai_server.log" 2>&1 &
    PIDS+=($!); WHAT="AI 서버 통째로";;
  *) echo "모드: analysis · all · full"; exit 1;;
esac

echo "$WHAT 켜는 중 (모델 올리는 데 1~3분)… 로그: $LOGS"
for i in $(seq 1 360); do
  curl -fsS -o /dev/null "http://127.0.0.1:$PORT/health" 2>/dev/null && break
  curl -fsS -o /dev/null -H "X-Access-Key: $KEY" "http://127.0.0.1:$PORT/api/skills" 2>/dev/null && break
  kill -0 "${PIDS[0]}" 2>/dev/null || { echo "서버가 멈췄어요. 로그를 보세요:"; tail -30 "$LOGS"/*.log; exit 1; }
  sleep 2
done
# 분석 모델이 올라올 때까지 (게이트웨이는 --start로 모델을 다 띄운 뒤 열린다)
URL="http://<이 서버 주소>:$PORT"
if [ $TUNNEL = 1 ]; then
  "$CF" tunnel --no-autoupdate --url "http://127.0.0.1:$PORT" > "$LOGS/gpu_tunnel.log" 2>&1 &
  PIDS+=($!)
  for i in $(seq 1 60); do URL="$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOGS/gpu_tunnel.log" | head -1 || true)"; [ -n "$URL" ] && break; sleep 1; done
  for i in $(seq 1 30); do curl -fsS -o /dev/null "$URL/health" 2>/dev/null && break; sleep 2; done
fi

echo
echo "================ 연결 정보 (메신저로 보내기, git에는 올리지 않기) ================"
if [ "$MODE" = full ]; then
  echo "AI_URL=$URL"
  echo "AI_KEY=$KEY"
  echo "→ 팀 백엔드: AI 서버 주소를 AI_URL로, 모든 요청에 헤더 X-Access-Key: AI_KEY"
else
  echo "REMOTE_GPU=$URL"
  echo "REMOTE_KEY=$KEY"
  echo "→ AI 담당 PC: ai\\.venv\\Scripts\\python server\\scripts\\whatnext_server.py --start-models --remote-gpu $URL --remote-key $KEY --remote-models $MODE"
  echo "   (공용 서버로 열 때: start_shared_ai.ps1 -RemoteGpu $URL -RemoteKey $KEY)"
fi
echo "=========================================================================="
echo "끄기: Ctrl+C (GPU 클라우드는 작업이 끝나면 인스턴스도 꼭 멈추세요 — 켜 둔 시간만큼 요금)"
wait "${PIDS[0]}"
