#!/usr/bin/env bash
# 가짜 AI 서버 실행기 (macOS · Linux · Git Bash) — GPU 없어도 된다
#
#   ./ai/mock/run_mock.sh                         # http://127.0.0.1:8800
#   ./ai/mock/run_mock.sh --reset                 # 질문·요청·새 작업을 지우고 처음 상태로
#   ./ai/mock/run_mock.sh --port 8801 --check pass --latency-ms 2000
#   ./ai/mock/run_mock.sh --host 0.0.0.0          # 다른 기기(휴대폰·다른 PC)에서도 접속
#
# 처음 한 번은 ai/mock/.venv에 패키지 3개(numpy, pillow, opencv-python-headless)를 설치한다.
# 뒤에 붙인 옵션은 그대로 mock_ai_server.py에 넘긴다 (전체 옵션: --help). 끄기: Ctrl+C
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="$HERE/.venv"
pick_vpy() { if [ -x "$VENV/bin/python" ]; then echo "$VENV/bin/python"; elif [ -x "$VENV/Scripts/python.exe" ]; then echo "$VENV/Scripts/python.exe"; fi; }
VPY="$(pick_vpy)"
if [ -z "$VPY" ]; then
  PY=""
  for c in python3 python; do
    if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then PY="$c"; break; fi
  done
  [ -n "$PY" ] || { echo "Python 3.11 이상이 필요해요 (https://www.python.org/downloads/)"; exit 1; }
  echo "가짜 AI 서버용 Python 환경을 만드는 중 (처음 한 번, 1~2분)..."
  "$PY" -m venv "$VENV"
  VPY="$(pick_vpy)"
  "$VPY" -m pip install -q --disable-pip-version-check -r "$HERE/requirements.txt" || { rm -rf "$VENV"; echo "패키지 설치에 실패했어요. 인터넷 연결을 확인하고 다시 실행해 주세요."; exit 1; }
fi
export PYTHONIOENCODING=utf-8
exec "$VPY" -u "$HERE/mock_ai_server.py" "$@"
