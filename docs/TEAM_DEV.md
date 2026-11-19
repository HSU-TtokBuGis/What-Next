# What-Next 팀 개발 설명서

> 대상: 프론트(앱)·백엔드 팀원. **GPU가 없어도** 앱 전체 기능을 개발·테스트할 수 있게 하는 방법이다.
> AI 서버가 무엇을 받고 무엇을 돌려주는지는 [AI_API_GUIDE.md](AI_API_GUIDE.md)에 따로 자세히 정리했다.

---

## 1. 한눈에 보기

```text
 휴대폰 앱 (frontend/, Expo)
     │  주소 하나만 안다: 백엔드
     ▼
 백엔드 (backend/, Node + SQLite)  :8900
     │  /api/v1/*  → 백엔드가 직접 처리 (사용자·북마크·저장한 답변·보낸 도움 요청·내 작업·레슨 기록)
     │  /api/*     → AI 서버로 그대로 중계 (판정·"여기"·질문·장비 인식·전수자 영상 분석)
     ▼
 AI 서버  :8800  ── 둘 중 하나를 고른다
     ├─ 가짜 AI 서버 (ai/mock)    : 내 PC에서. GPU·모델 없음. 평소 개발용
     └─ 진짜 AI 서버 (공용)        : AI 담당 PC(GPU)에서. 인터넷 주소 + 접속 키. 통합 테스트·시연용
```

- **앱 코드는 어느 AI 서버든 똑같이 동작한다.** 가짜 AI 서버는 진짜 AI 서버 코드를 그대로 쓰고, GPU 모델이 하던 일만 정해진 시나리오로 바꿨다. 그래서 응답 형식이 같다.
- 판정 규칙(통과 확정, 잘못된 행동 안내, AI 참고 의견)은 **AI 서버가 정한다.** 앱은 받은 값대로 그리기만 한다.

| 누가 | 평소 | 통합 테스트·시연 |
|---|---|---|
| 프론트 | 가짜 AI + 내 백엔드 | 공용 진짜 AI + 내 백엔드 |
| 백엔드 | 가짜 AI | 공용 진짜 AI |
| AI 담당 | 진짜 AI (자기 PC) | 공용 진짜 AI를 켜서 주소·키를 공유 |

---

## 2. 준비물 (처음 한 번)

| 필요한 것 | 버전 | 확인 명령 | 받는 곳 |
|---|---|---|---|
| Node.js | 22.13 이상 (백엔드가 내장 SQLite를 쓴다) | `node -v` | https://nodejs.org |
| Python | 3.11 이상 (가짜 AI 서버) | `python --version` 또는 `py -3 --version` | https://www.python.org/downloads/ (Windows는 설치 때 **Add to PATH** 체크) |
| Expo Go | 휴대폰 앱 | — | Play 스토어 / App Store |
| 앱 패키지 | — | — | `cd frontend` → `npm install` |

- 가짜 AI 서버의 Python 패키지(numpy, pillow, opencv-python-headless, 합쳐서 약 60 MB)는 실행기가 **처음 한 번 자동으로** `ai/mock/.venv`에 설치한다.
- GPU, CUDA, torch, AI 모델 파일은 **필요 없다.**

---

## 3. 평소 개발: 가짜 AI 서버로

### 3-1. 켜기

```powershell
# Windows (저장소 맨 위 폴더에서)
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
```
```bash
# macOS · Linux
./scripts/dev.sh
```

이렇게 나오면 준비 완료다.
```text
가짜 AI 서버  http://127.0.0.1:8800   (시나리오 보기·바꾸기: http://127.0.0.1:8800/mock)
백엔드       http://127.0.0.1:8900   (AI 연결됨)
```

로그는 `scripts/.logs/`에 남는다. 끌 때는 Ctrl+C를 누른다.

### 3-2. 앱 보기

| 방법 | 명령 | 비고 |
|---|---|---|
| 브라우저 (가장 빠름) | 다른 창에서 `cd frontend` → `npx expo start --web` → `http://localhost:8081/?api=http://127.0.0.1:8900` | 카메라는 PC 웹캠이다. 화면 개발용 |
| 휴대폰 (Expo Go) | `scripts\dev.ps1 -Expo` (macOS: `./scripts/dev.sh --expo`) → 나오는 QR 스캔 | 휴대폰과 PC가 **같은 Wi-Fi**여야 한다. Windows 방화벽이 물으면 '허용' |

- 앱 안 오른쪽 위 ⚙ 설정에서 서버 주소를 바꾸거나 연결을 시험할 수 있다.
- 백엔드만 개발할 때는 앱 없이 `curl`이나 Postman으로 `http://127.0.0.1:8900`을 부르면 된다.

### 3-3. 가짜 AI 서버에 들어 있는 것

| Skill | 상태 | 쓰임 |
|---|---|---|
| `buds_auto` 버즈 충전 (5단계) | 승인됨 | 수행자 레슨. 모든 Step이 AI 확인 Step(`AI_ASSIST`)이다 |
| `nespresso_auto` 네스프레소 (11단계) | 승인됨 | s06~s08은 직접 확인 Step(`ASSISTED_MANUAL`)이다. AI 참고 의견 화면을 확인할 수 있다 |
| `printer_auto` 프린터 조립 (4단계) | 승인됨 | 수행자 레슨 |
| `dyson_auto` 다이슨 드라이기 (7단계) | **검토 대기** | 전수자 '초안 검토 → 수정 → 승인' 흐름. s02·s05에 Figma '완료 기준 경고'(촬영 방향·여러 조건)가 일부러 들어 있다 |

- 전수자 시연 영상 클립, 완료 장면 사진, 시작 전 사진, 전수자 발화(질문 답변 근거), 설명서 내용은 진짜 데이터다.
- 설명서 제안은 미리 승인되어 있다. 배우기 화면의 "주의 · 설명서"와 질문 답 출처 "설명서"를 볼 수 있다.
- **Figma 화면을 하나씩 앱에서 보는 방법**은 [ai/mock/README.md §3](../ai/mock/README.md#3-figma-화면별로-보는-법)에 표로 정리했다.
- 전수자가 **새 영상을 올리면** 분석 단계가 약 20초에 걸쳐 진행되고, 다이슨 Skill 모양의 '검토 대기' 초안이 새 이름으로 만들어진다.
- 질문, 도움 요청, 전수자 답변, 승인, 새 작업은 `ai/mock/.state/`에 저장되어 껐다 켜도 남는다. 처음 상태로 돌리려면 `-Reset`(macOS: `--reset`)을 붙이거나 `POST /mock/reset`을 보낸다.

### 3-4. 가짜 AI 서버의 시나리오 (상황 바꿔 보기)

기본 동작은 이렇다.

| 기능 | 기본 시나리오 |
|---|---|
| 자동 확인 (`/check`, 화면이 멈췄을 때) | 각 Step에서 1번째 '아직'(작업 전과 같음), 2번째 '진행 중', 3번째 '거의', **4번째부터 '완료'**. 연속 2번 완료면 `confirmed: true`가 되어 통과 화면이 뜬다. 카메라를 2~4초 비추고 있으면 자동 통과된다 |
| [다 했어요] (`trigger_reason: user_claim`) | 너무 일찍(자동 확인 3번 전) 누르면 '아직' + 잘못된 행동 안내(`hint.code = NO_CHANGE`). 조금 비춘 뒤 누르면 통과 |
| 직접 확인 Step | `status: MANUAL`. 확인 3번째부터 `assist.similar = true`(AI가 보기에 완료 장면과 비슷해요) |
| "여기" (`/locate`) | 전수자가 확인한 작업 위치 상자를 돌려준다 (조금씩 흔들림). 작업 위치가 없는 Step(버즈 s04)은 상자가 없다. 가짜 카메라 화면의 물체와는 위치가 안 맞을 수 있다 |
| 장비 인식 (`/recognize`) | 승인된 첫 Skill(버즈)로 인식 |
| 질문 (`/ask`) | 진짜 서버 규칙 그대로다. "다음 단계는?", "이거 어떻게 해요?", "다 됐는지 어떻게 알아요?"는 바로 답한다. 전수자 발화·설명서에 있으면 원문으로 답하고, 없는 질문은 전수자에게 전달 |
| 시연 영상 (`lesson_clip`) | Step마다 있다. `clips: off`면 없음 → 앱은 사진 두 장으로 대신한다 |
| 전수자 영상 분석 | 약 20초 동안 단계별 진행 후 초안 완성 |
| 응답 지연 | 판정·위치·인식·질문에 약 150 ms (진짜 서버와 비슷). 2000으로 올리면 로딩 화면을 보기 쉽다 |

**실행 중에 바꾸기** (서버를 다시 켤 필요 없음):

```bash
# 지금 설정과 설명 보기
curl http://127.0.0.1:8800/mock

# 항상 완료 / 항상 아직 / 판정 오류
curl -X POST http://127.0.0.1:8800/mock/config -H "Content-Type: application/json" -d "{\"check\": \"pass\"}"
curl -X POST http://127.0.0.1:8800/mock/config -H "Content-Type: application/json" -d "{\"check\": \"never\"}"
curl -X POST http://127.0.0.1:8800/mock/config -H "Content-Type: application/json" -d "{\"check\": \"error\"}"

# "여기" 상자 못 찾음, 장비 인식 실패, 영상 분석 실패, 느린 서버(2초)
curl -X POST http://127.0.0.1:8800/mock/config -H "Content-Type: application/json" -d "{\"locate\": \"none\", \"recognize\": \"none\", \"analysis\": \"fail\", \"latency_ms\": 2000}"

# 처음 상태로 (질문·요청·새 작업 지우기)
curl -X POST http://127.0.0.1:8800/mock/reset
```

PowerShell이면 이렇게 한다.
```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8800/mock/config -ContentType "application/json" -Body '{"check":"pass"}'
```

| 설정 | 값 |
|---|---|
| `check` | `normal`(기본) · `pass` · `never` · `error` |
| `pass_after` | `normal`에서 몇 번째 자동 확인부터 완료인지 (기본 4) |
| `locate` | `box`(기본) · `none` |
| `recognize` | `auto`(기본) · `none` · `ambiguous`(후보 둘이 비슷) · `buds_auto` 같은 skill_id |
| `analysis` | `normal`(기본) · `fail` |
| `analysis_seconds` | 분석에 걸리는 시간 (기본 20) |
| `latency_ms` | 응답 지연 (기본 150) |
| `clips` | `on`(기본) · `off` (시연 영상 없음) |

> `/mock/*`은 가짜 AI 서버에만 있다. 백엔드를 거치지 않고 8800 포트로 직접 보낸다.

### 3-5. 가짜와 진짜가 다른 점 (알고 쓰기)

| | 가짜 | 진짜 |
|---|---|---|
| 응답 형식 (키·값 종류) | **같다** (아래 §6에서 자동 비교로 확인) | |
| 판정 결과 | 시나리오대로 (화면 내용과 무관) | 카메라 화면을 실제로 본다 |
| "여기" 상자 | 전수자 상자 위치 그대로 | 화면에서 물체를 찾는다. 못 찾으면 없음 |
| 질문 답 | 전수자 발화 **원문 인용**만 (문장 생성 모델 없음). 그래서 진짜보다 전수자 전달이 조금 많다 | 생성 모델이 근거 안에서 문장을 만든다 |
| 전수자 영상 분석 | 20초, 항상 같은 모양의 초안 | 수 분, 영상 내용으로 초안 |
| 예전 방식 Skill (`nespresso_coffee`) | 없음 | 목록에 하나 더 있다 (`legacy: true`, 앱은 전수자 '내 작업'에서 숨긴다) |

---

## 4. 통합 테스트·시연: 팀 공용 진짜 AI 서버로

### 4-1. AI 담당이 할 일

```powershell
powershell -ExecutionPolicy Bypass -File ai\scripts\start_shared_ai.ps1
```

1. AI 서버 창이 따로 열리고 모델을 준비한다(1~2분).
2. 마지막에 아래 내용이 나온다. 이 두 줄을 팀 메신저로 보낸다. **깃에는 올리지 않는다.**
   ```text
   AI_URL=https://xxxx-xxxx.trycloudflare.com
   AI_KEY=wn-XXXXXXXXXXXXXXXXXXXXXXXXXXXX
   ```
3. 시연·통합 테스트가 끝나면 Ctrl+C로 끈다. AI 서버 창도 닫는다.

- **터널 주소는 켤 때마다 바뀐다.** 다시 켰으면 새 주소를 다시 알린다. 키는 그대로다.
- 키가 새어 나갔으면 `-NewKey`로 새 키를 만들고 다시 알린다. 예전 키는 바로 막힌다.
- 키는 `ai/.shared_ai_key`에 저장된다(git 제외).

### 4-2. 팀원이 할 일

```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -Ai https://xxxx-xxxx.trycloudflare.com -AiKey wn-XXXX
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -Ai https://xxxx-xxxx.trycloudflare.com -AiKey wn-XXXX -Expo   # 휴대폰까지
```
```bash
./scripts/dev.sh --ai https://xxxx-xxxx.trycloudflare.com --ai-key wn-XXXX
```

`백엔드 ... (AI 연결됨)`이 나오면 성공이다.

| 나온 말 | 뜻 |
|---|---|
| `AI 접속 키가 틀렸어요` | 키 오타이거나, AI 담당이 키를 바꿨다 |
| `AI 서버에 연결하지 못했어요` | 주소 오타이거나, 공용 서버가 꺼져 있거나, 주소가 바뀌었다 |

### 4-3. 공용 서버 쓸 때 주의

- **GPU가 하나다.** 판정은 한 번에 하나씩 처리한다. 2~3명이 동시에 레슨을 하면 서로 느려진다. 시간을 정해서 쓴다.
- 공용 서버에서 한 질문, 승인, 새 작업은 **모두가 같이 보는 데이터**다(AI 담당 PC의 `runs/team_store`).
- 전수자 영상 분석은 진짜로 수 분 걸리고, 그동안 GPU를 독차지해서 다른 사람의 판정이 멈춘다.
- 접속 키는 **백엔드만** 가진다(환경 변수 `AI_KEY`). 앱 코드나 앱 설정에는 절대 넣지 않는다.

---

## 5. 팀별 참고

### 백엔드 팀
- 백엔드 실행 환경 변수는 아래와 같다.

  | 변수 | 기본값 | 설명 |
  |---|---|---|
  | `PORT` | 8900 | |
  | `HOST` | 0.0.0.0 | |
  | `AI_URL` | `http://127.0.0.1:8800` | `https://` 주소도 된다 (공용 서버 터널) |
  | `AI_KEY` | (없음) | 있으면 AI 서버로 가는 **모든** 요청에 `X-Access-Key` 헤더를 붙인다 |
  | `DB_PATH` | `backend/data/whatnext.db` | |

- `GET /api/v1/health` → `{ok, ai, ai_error, ai_url}`. `ai_error`는 `AI_KEY`(키 틀림) 또는 `AI_UNAVAILABLE`(연결 안 됨)이다.
- 백엔드 API(`/api/v1/*`)는 [backend/README.md](../backend/README.md), AI API(`/api/*`)는 [AI_API_GUIDE.md](AI_API_GUIDE.md)에 있다.
- 테스트: `cd backend` → `npm test`.

### 프론트 팀
- 앱은 백엔드 주소 하나만 쓴다. AI 서버 주소와 키를 몰라도 된다.
- 판정 화면은 서버 값만 보고 그린다. 규칙은 [AI_API_GUIDE.md §6](AI_API_GUIDE.md#6-판정-결과를-화면으로-바꾸는-규칙)에 있다.
- 검사: `cd frontend` → `npx tsc --noEmit` · `npx eslint .` · `node --test "test/*.test.mjs"`.

---

## 6. 검증 (가짜 AI 서버가 진짜와 같은지)

| 검사 | 명령 | 누가 |
|---|---|---|
| 앱 전체 흐름 E2E (가짜 AI) | `cd frontend` → `npx expo export --platform web --output-dir dist` → `python test/e2e/run_e2e.py --ai mock` (Chrome·ffmpeg 필요) | 누구나 |
| 진짜 ↔ 가짜 응답 형식 비교 | ① 진짜 서버(버릴 store)에 `python ai/mock/contract_probe.py <진짜주소> real.json --key <키>` ② 가짜에 `python ai/mock/contract_probe.py http://127.0.0.1:8800 mock.json` ③ `python ai/mock/compare_contract.py real.json mock.json` | AI 담당 (서버를 바꿨을 때마다) |
| 가짜 서버 단위 테스트 (16개) | `ai/mock/.venv` 의 python으로 `python -m unittest ai/mock/test_mock.py` | 누구나 |
| Figma 화면 상태 점검 (44개) | `ai/mock/.venv` 의 python으로 `python ai/mock/check_ui_states.py` (node 필요). 앱 → 백엔드 → 가짜 서버로 화면 상태마다 응답을 만들고, 앱 화면 규칙(`frontend/src/logic`)에 넣어 기대한 Figma 화면이 나오는지 본다 | 누구나 (화면 규칙·백엔드를 바꿨을 때) |

마지막 비교 결과는 [ai/mock/CONTRACT_REPORT.md](../ai/mock/CONTRACT_REPORT.md)에 있다.

---

## 7. 문제 해결

**먼저 볼 곳:** 요청이 실패하면 **백엔드 창**(`scripts/dev.ps1`·`dev.sh`로 켰으면 `scripts/.logs/backend.err.log`)에 `[시각] 400 POST /api/sessions/s1/check 6ms — image_base64 또는 demo_image 필요 (AI 서버)`처럼 한 줄이 남는다. 앱이 받은 `error` 문구와 같고, 끝의 `(AI 서버)`는 AI 서버가 거절했다는 뜻이다. 모든 요청을 보고 싶으면 백엔드를 `LOG_REQUESTS=1`로 켠다. AI 서버 창에도 같은 오류가 한 줄씩 남는다(공용 서버면 AI 담당이 본다).

| 증상 | 해결 |
|---|---|
| `Python 3.11 이상이 필요해요` | Python을 설치한다(Windows는 **Add to PATH**). 설치 후 새 터미널에서 다시 실행 |
| 가짜 AI 서버가 안 뜬다 | `scripts/.logs/mock_ai.err.log`를 본다. 패키지 설치가 꼬였으면 `ai/mock/.venv` 폴더를 지우고 다시 실행 |
| `8800`/`8900` 포트를 이미 쓰고 있다 | 켜 둔 서버를 끈다. 또는 `-MockPort 8801 -BackendPort 8901`(macOS: `--mock-port`, `--backend-port`) |
| 휴대폰에서 '서버에 연결하지 못했어요' | 휴대폰과 PC가 같은 Wi-Fi인지, Windows 방화벽에서 Node를 허용했는지 확인한다. 앱 ⚙ → 서버 주소가 `http://<PC IP>:8900`인지 본다 |
| iPhone Expo Go에서 '로그인이 필요하다' | 같은 Wi-Fi(LAN)로 열면 로그인이 필요 없다. `-Expo`는 LAN 방식이다. 인터넷 터널로 열 때만 Expo 무료 계정이 필요하다 |
| 질문·요청이 계속 쌓여 헷갈린다 | `-Reset` 또는 `POST /mock/reset` |
| 공용 서버가 `401` | 키가 틀렸다. AI 담당에게 지금 키를 다시 받는다 |
