# 휴대폰 실기기 테스트 방법

목적: 다른 사람이 휴대폰 카메라로 실제 장비 4종을 수행하게 하고, 판정 기록을 모아 **실제 환경 정확도**를 처음으로 잰다.
지금까지의 수치(완료 확인 7/17, 영역 정밀도 0.93 등)는 모두 전수자 본인 영상에서 낸 것이다.

## 1. 실행 (PC)

```powershell
cd What-Next\ai        # 저장소의 ai 폴더
powershell -ExecutionPolicy Bypass -File server/scripts/mobile_test.ps1               # A. 같은 네트워크 (기본)
powershell -ExecutionPolicy Bypass -File server/scripts/mobile_test.ps1 -Mode tunnel  # B. Cloudflare 터널
powershell -ExecutionPolicy Bypass -File server/scripts/mobile_test.ps1 -Extra "--preset","gpu8"   # 정확도 우선 구성 비교
```

스크립트가 하는 일:
1. `prepare_mobile_store.py`: 자동 생성 Skill 4개(네스프레소·다이슨·버즈·프린터)를 `runs/mobile_store`에 복사해 승인한다(처음 한 번만).
   원본 `data/store`는 초안 그대로 둔다. 이전 테스트의 QnA·요청까지 지우려면 `prepare_mobile_store.py --reset`.
2. 실제 모델(`--start-models`)과 판정 기록(`--experiment-log`)을 켜고 서버를 띄운다. 모델 적재에 1~2분이 걸린다.
3. 콘솔에 `skills: [...]`와 휴대폰 주소가 나오면 준비가 끝난 것이다. 종료는 **Ctrl+C**다(모델 프로세스까지 정리된다).

### A. 같은 네트워크 + 자체 서명 HTTPS (외부 서비스 없음)
- 서버를 `--host 0.0.0.0 --https`로 띄운다. 인증서는 `runs/certs`에 자동으로 생긴다(Git에 들어 있는 openssl 사용, PC IP 포함, 30일).
- 콘솔에 나온 `https://<PC IP>:8800/`을 휴대폰에서 연다.
  - **iPhone Safari**: '이 연결은 비공개 연결이 아닙니다' → 세부사항 보기 → '이 웹 사이트 방문'
  - **Android Chrome**: '연결이 비공개로 설정되어 있지 않습니다' → 고급 → '안전하지 않음으로 이동'
- 처음 실행할 때 Windows 방화벽 창이 뜨면 Python을 허용한다.
- **주의**: 이 PC는 이더넷에 공인 IP(121.161.73.20)가 바로 붙어 있다. 방화벽을 허용하면 서버가 켜져 있는 동안 인터넷에서도 접속될 수 있다.
  테스트할 때만 켜고, 끝나면 Ctrl+C로 끈다.
- 휴대폰에서 주소가 열리지 않으면(공유기가 다르거나 방화벽 문제) B를 쓴다.

### B. Cloudflare Quick Tunnel (무료, 계정 불필요, LTE에서도 접속)
- 한 번 설치: `winget install --id Cloudflare.cloudflared`
  또는 [릴리스](https://github.com/cloudflare/cloudflared/releases)의 `cloudflared-windows-amd64.exe`를 `ai\runtime\cloudflared\cloudflared.exe`나
  `다운로드\cloudflared-windows-amd64.exe`로 저장 (실행기가 PATH → 이 두 곳 순서로 찾는다. 이 PC는 다운로드 폴더에 2026.10.7이 있음).
- 실행하면 `https://xxxx.trycloudflare.com` 주소가 출력된다. 정식 인증서라 경고가 뜨지 않는다.
- 실행할 때마다 주소가 바뀐다. 주소를 아는 사람은 누구나 접속할 수 있으니 테스트가 끝나면 바로 끈다.
- 프레임이 인터넷을 거쳐 왕복하므로 A보다 확인 지연이 0.1~0.3초 정도 늘어난다.

## 2. 휴대폰 주소 옵션

| 주소 | 용도 |
|---|---|
| `/` | **레슨 화면 (기본, 10라운드)**: 배우기(전수자 시연 클립) → 해보기(카메라) → 통과 → 다음 Step |
| `/?skill=buds_auto` | 레슨을 바로 시작 (소개 화면) |
| `/demo` | 기존 연속 확인 화면 (`/demo?handsfree=1&tts`, `/demo?debug`) |
| `/expert` | 전수자 검토 화면 (PC에서 연다. A 모드는 `https://127.0.0.1:8800/expert`, B 모드는 `http://127.0.0.1:8800/expert`) |

권장: 레슨 화면(`/`)으로 진행한다. 판정 화면은 `runs/sessions_*/frames/`에 저장된다(참가자에게 알릴 것).

## 3. 테스트 진행 (수행자 1명 × 장비 4종)

수행자는 **전수자가 아닌 사람**이 맡는다. 영상을 미리 보지 않게 한다.

1. [📷 카메라로 장비 찾기] → 인식된 레슨 확인 (틀리면 기록). 또는 목록에서 고른다
2. Step마다: 시연 클립을 보고 [해볼게요] → **대상이 화면에 보이게 1초 비춘 뒤** 작업 → [다 했어요].
   AI가 확인하면 통과, 못 하면 내 화면·완료 장면을 비교해 [다시 해볼게요] 또는 [맞게 했어요]
3. Step마다 한 번 이상 질문한다(🎤 또는 입력). 예: "이거 얼마나 눌러야 해?", "불이 안 켜지면?"
4. 전수자에게 넘어간 질문은 PC의 `/expert`에서 답한다. 수행자 화면에 답이 오는지 확인한다.

관찰자는 Step마다 아래를 적는다(종이로 충분, 판정 수치는 서버 로그에 남는다).

| 장비 | Step | AI 완료 자동 확인 (O/X/늦음) | 잘못 넘어감 | 영역 상자 (맞음/틀림/없음) | 질문 → 답 품질 | 메모 |
|---|---|---|---|---|---|---|

## 4. 결과 수집

- 판정 기록: `ai\server\runs\sessions_YYYYMMDD_HHMMSS\` (check·client 이벤트 JSONL)
- 서버 콘솔 출력, 관찰자 기록표
- 전수자에게 넘어간 질문과 답: `runs\mobile_store\qna\`

이 세 가지를 주면 Step별로 실제 완료 확인률, 잘못 진행, 영역 정밀도, 질문 바로 답변률을 계산한다.
그 결과로 판정 기준값(selfcal margin, d1 p, 영역 inlier 등)을 다시 맞춘다.

## 5. 문제 해결

| 증상 | 원인·조치 |
|---|---|
| 카메라 버튼을 눌러도 '사용 불가' | http 주소로 열었다. https 주소로 연다 |
| 휴대폰에서 주소가 안 열림 | 방화벽에서 Python 허용, 또는 `-Mode tunnel` |
| PC 브라우저에서 https 인증서가 'Avast'로 보임 | Avast Web Shield가 PC 안 HTTPS를 가로채 다시 서명한다. 휴대폰과는 무관하다. A 모드에서 PC 전수자 화면은 `https://127.0.0.1:8800/expert`로 열고 경고를 넘긴다(B 모드는 `http://127.0.0.1:8800/expert`) |
| 'skills:' 줄이 안 나옴 | 모델 적재 실패. `runs\server_d1-2b.log` 확인 |
| 🎤가 안 보이거나 안 됨 | 브라우저가 음성 인식을 지원하지 않는다(일부 Android 브라우저). Chrome·Safari 사용 |
| 인식 목록에 Skill이 없음 | `prepare_mobile_store.py` 출력 확인, `--reset`으로 다시 |
