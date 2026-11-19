# What-Next AI 파트

> **전수자**(일을 잘 아는 사람)가 작업 영상을 **한 번** 찍어 올리면, AI가 단계별 레슨을 만들어요.
> **수행자**(처음 하는 사람)가 휴대폰 카메라로 장비를 비추면, AI가 **지금 단계를 끝냈는지 실시간으로 확인**하고 **"여기"** 작업 위치를 표시해 줘요.
> 모르는 게 생기면 전수자 영상과 설명서를 근거로 답하고, 답할 수 없으면 전수자에게 질문을 넘겨요.

- 모든 AI 모델은 **무료**이고, **GPU 한 장(RTX 3050 8 GB)** 으로 돌아가요. 클라우드(Gemini 무료 등급)는 선택 사항이에요.
- 프론트·백엔드 팀원은 **GPU가 없어도 돼요.** 평소에는 가짜 AI 서버(`mock/`)로 개발하고, 통합 테스트 때만 AI 담당 PC의 진짜 서버에 붙어요.

### 누가 무엇을 읽으면 되나요

| 나는 | 먼저 읽을 것 |
|---|---|
| 프론트(앱) 팀원 | [§2 빠르게 실행하기](#2-빠르게-실행하기) → [§3 연결 흐름](#3-앱백엔드ai-서버는-이렇게-연결돼요) → [가짜 서버로 Figma 화면 보기](mock/README.md#3-figma-화면별로-보는-법) → [AI API 가이드](../docs/AI_API_GUIDE.md) |
| 백엔드 팀원 | [§2](#2-빠르게-실행하기) → [§3 연결 흐름](#3-앱백엔드ai-서버는-이렇게-연결돼요) (특히 §3-2, §3-8) → [AI API 가이드 §9](../docs/AI_API_GUIDE.md#9-백엔드가-덧붙이는-것-백엔드-팀-필독) → [backend/README.md](../backend/README.md) |
| AI가 어떻게 동작하는지 궁금해요 | [§4 기능별 알고리즘](#4-기능별-알고리즘) → [§5 사용 모델](#5-사용-모델) |
| 실험 결과·수치가 궁금해요 | [§6 현재 성능](#6-현재-성능) → [§7 발전 과정](#7-v1--v2--server-이렇게-발전했어요) |

---

## 목차

1. [폴더 지도](#1-폴더-지도)
2. [빠르게 실행하기](#2-빠르게-실행하기)
3. [앱·백엔드·AI 서버는 이렇게 연결돼요](#3-앱백엔드ai-서버는-이렇게-연결돼요) ★ 프론트·백엔드 필독
4. [기능별 알고리즘](#4-기능별-알고리즘)
5. [사용 모델](#5-사용-모델)
6. [현재 성능](#6-현재-성능)
7. [v1 → v2 → server, 이렇게 발전했어요](#7-v1--v2--server-이렇게-발전했어요)
8. [테스트와 검증](#8-테스트와-검증)
9. [AI가 지키는 안전 원칙](#9-ai가-지키는-안전-원칙)
10. [한계와 다음 할 일](#10-한계와-다음-할-일)
11. [문서 지도](#11-문서-지도)

---

## 1. 폴더 지도

```text
ai/
├─ server/        ★ 진짜 AI 서버 — 앱이 실제로 쓰는 것 (예전 이름 v2_branch)
│  ├─ whatnext/      서버 코드 (전수자 분석 · 완료 판정 · "여기" · 장비 인식 · 질문 답변 · API)
│  ├─ scripts/       서버 실행기, 모델 실행기, 실험 스크립트(exp_*)
│  ├─ data/          시연 레슨 4개(store/skills), 평가 세트, 설명서
│  ├─ docs/          라운드별 실험 기록, 설계 결정, 백엔드 계약
│  └─ tests/         Python 278개 + JS 48개 (GPU·네트워크 없이 돌아가요)
├─ mock/          ★ 가짜 AI 서버 — 팀원용 (GPU 없음, 응답 형식은 진짜와 같음)
├─ scripts/       start_shared_ai.ps1 — 팀 공용 진짜 AI 서버 열기 (cloudflared + 접속 키)
│
│  ── 아래는 git에 올리지 않아요 (AI 담당 PC에만 있어요) ──
├─ v1/, v2/       지난 실험 기록 (결과 요약은 §7)
├─ models/        모델 파일 (약 15 GB)
├─ runtime/       llama.cpp 서버 (llama-b11960)
├─ test/inputs/   전수자 원본 영상
├─ .venv/         Python 가상환경
└─ .env           GEMINI_API_KEY (선택, 절대 커밋하지 않아요)
```

| 폴더 | 한 줄 설명 | 고쳐도 되나요 |
|---|---|---|
| `server/` | 모든 AI 기능이 여기 있어요 | ✅ |
| `mock/` | `server/` 코드를 그대로 쓰고, GPU 모델만 시나리오로 바꾼 서버 | ✅ (서버 API를 바꾸면 같이 맞춰요, [§8](#8-테스트와-검증)) |

> **왜 이름이 `server`인가요?** `mock/`(가짜 AI 서버)과 짝을 이루는 **진짜 AI 서버**라는 뜻이에요. v2를 복사해서 전수자 → 수행자 시나리오 전체를 이어 만든 폴더라 예전에는 `v2_branch`라고 불렀어요. 옛 기록에 `v2_branch`가 나오면 지금의 `server/`를 뜻해요.

---

## 2. 빠르게 실행하기

### 2-1. 팀원 (GPU 없음) — 가짜 AI 서버로

저장소 맨 위에서 한 줄이면 가짜 AI 서버(:8800)와 백엔드(:8900)가 같이 켜져요. 처음 한 번은 필요한 패키지를 자동으로 설치해요.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1          # Windows
./scripts/dev.sh                                                  # macOS · Linux
```

- 앱 보기, 휴대폰으로 열기, 문제 해결: [docs/TEAM_DEV.md](../docs/TEAM_DEV.md)
- 시나리오 바꾸기(항상 통과, 판정 오류, 느린 서버 …)와 **Figma 화면별로 보는 법**: [mock/README.md](mock/README.md)

### 2-2. 팀원 — 공용 진짜 AI 서버에 붙기 (통합 테스트·시연)

AI 담당이 메신저로 보내 준 주소와 키를 넣어요.

```powershell
scripts\dev.ps1 -Ai https://xxxx.trycloudflare.com -AiKey <키>
```

### 2-3. AI 담당 (GPU PC)

```powershell
cd ai
# 팀 공용 서버 열기: 키 만들기 → 진짜 AI 서버 → cloudflared 터널 → 주소·키 출력
powershell -ExecutionPolicy Bypass -File scripts\start_shared_ai.ps1

# 혼자 쓸 때: 통합 서버 + 실시간 모델
.\.venv\Scripts\python server/scripts/whatnext_server.py --start-models
#   수행자 웹 시험 화면 http://127.0.0.1:8800/   ·   전수자 http://127.0.0.1:8800/expert

# 휴대폰 앱까지 한 번에 (Expo Go)
powershell -ExecutionPolicy Bypass -File ..\frontend\scripts\start_phone.ps1
```

진짜 서버를 새 PC에 처음 준비하는 방법은 [server/README.md §2](server/README.md#2-처음-준비하기-새-gpu-pc)에 있어요.

---

## 3. 앱·백엔드·AI 서버는 이렇게 연결돼요

> 이 장의 요청·응답은 짧게 줄인 거예요. 필드 하나하나의 뜻과 전체 예시는 [AI API 가이드](../docs/AI_API_GUIDE.md)에 있어요.

### 3-1. 세 서버가 맡는 일

| | 앱 (`frontend/`, Expo) | 백엔드 (`backend/`, Node + SQLite) | AI 서버 (`ai/server` 또는 `ai/mock`) |
|---|---|---|---|
| 아는 것 | 백엔드 주소 하나 | 사용자, 역할, 북마크, 저장한 답, 보낸 도움 요청, 내 작업, 레슨 기록 | 레슨(Skill), 세션(지금 몇 단계인지), 질문 요청, 분석 작업 |
| 하는 일 | 화면 그리기, 카메라 사진 찍기, 화면이 멈췄는지 보기 | `/api/v1/*` 직접 처리, `/api/*`는 AI 서버로 **그대로 중계** | 판정, "여기", 장비 인식, 질문 답, 영상 분석, **통과 확정** |
| 하지 않는 일 | 통과 여부를 스스로 정하지 않아요 | 판정 값을 바꾸지 않아요 | 사람이 누구인지 몰라요 |

### 3-2. 요청이 지나가는 길

```text
 앱 ──(X-User-Id)──▶ 백엔드 :8900
                      ├─ /api/v1/*  → 백엔드가 직접 답해요 (SQLite)
                      └─ /api/*     → AI 서버로 그대로 전달 ──(X-Access-Key, 공용 서버일 때만)──▶ AI 서버 :8800
                                      응답도 그대로 앱에 돌려줘요
                                      (몇 개는 기록만 덧붙여요: 세션 주인, 보낸 질문, 업로드 작업)
```

- 앱이 부르는 주소는 언제나 `백엔드주소 + 경로`예요. 예: `http://192.168.0.2:8900/api/sessions/s5/check`
- 영상·사진 URL(`/api/skills/.../clip/...mp4`, `.../reference.jpg`)도 백엔드 주소를 앞에 붙여서 써요. 영상은 Range(부분 요청)를 지원해요.
- 접속 키(`AI_KEY`)는 **백엔드에만** 있어요. 앱 코드나 앱 설정에는 넣지 않아요.
- AI 서버가 꺼져 있으면 백엔드가 `502 {code: "AI_UNAVAILABLE"}`, 키가 틀리면 `502 {code: "AI_KEY"}`로 바꿔 줘요.

### 3-3. 흐름 ① 앱 시작

```mermaid
sequenceDiagram
  participant A as 앱
  participant B as 백엔드
  participant AI as AI 서버
  A->>B: GET /api/v1/health
  B->>AI: GET /api/skills (살아 있나 확인)
  B-->>A: {ok: true, ai: true, ai_error: null}
  alt 저장된 사용자가 있음
    A->>B: GET /api/v1/me (X-User-Id)
    B-->>A: {user_id, role}
  else 처음
    A->>B: POST /api/v1/users {role: "performer"}
    B-->>A: {user_id: "u-…", role: "performer"}
  end
```

`ai: false`면 "AI 서버 꺼짐"을 보여 주고, 레슨 목록 같은 백엔드 기능은 계속 쓸 수 있어요.

### 3-4. 흐름 ② 수행자 레슨 — 한 단계가 도는 순서

```mermaid
sequenceDiagram
  participant A as 앱
  participant B as 백엔드
  participant AI as AI 서버
  A->>B: POST /api/v1/sessions {skill_id}
  B->>AI: POST /api/sessions
  AI-->>A: view (지금 단계 안내, 시연 영상, 완료 기준)
  Note over A: [배우기] lesson_clip 영상 재생
  A->>AI: POST /sessions/{sid}/baseline (카메라 첫 장 = '작업 전')
  loop 화면이 멈춰 있을 때마다
    A->>AI: POST /sessions/{sid}/check (사진, trigger_reason: stream)
    AI-->>A: status, confirmed, evidence
    A->>AI: POST /sessions/{sid}/locate (사진)
    AI-->>A: guidance.target_region ("여기" 상자)
  end
  alt confirmed == true
    Note over A: 통과 시트 (AI가 확인했어요)
  else 사용자가 [다 했어요]
    A->>AI: POST /check (trigger_reason: user_claim)
    AI-->>A: confirmed / hint / assist
  end
  A->>AI: POST /sessions/{sid}/next
  AI-->>A: 다음 단계 view
```

(그림의 앱 → AI 화살표는 모두 백엔드를 거쳐요.)

**레슨 시작** `POST /api/v1/sessions` → AI 서버의 **view**

```json
{"session_id": "s5", "skill_id": "buds_auto", "step_index": 0, "n_steps": 5, "is_last": false,
 "step": {"step_id": "s01", "instruction": "케이스를 열어주세요.",
          "completion_criteria": ["케이스 뚜껑이 열려 있다."],
          "capability": "AI_ASSIST", "visual_check": {"available": true}, "check_input": "frame",
          "target": {"locatable": true, "label": "earbuds case"},
          "lesson_clip": {"start": 11.0, "end": 22.1, "url": "/api/skills/buds_auto/clip/11.0-22.1.mp4"},
          "reference_image_url": "/api/skills/buds_auto/steps/s01/reference.jpg"}}
```

**완료 판정** `POST /api/sessions/{sid}/check`

```json
요청 {"image_base64": "data:image/jpeg;base64,...",
      "meta": {"step_id": "s01", "trigger_reason": "stream", "check_mode": "LESSON_AUTO"}}
응답 {"contract": "step_check_result/1", "status": "COMPLETE", "confirmed": true,
      "evidence": {"rule": "complete_choice", "choice": "complete"}, "latency_ms": 215.0}
```

**"여기" 위치** `POST /api/sessions/{sid}/locate`

```json
응답 {"contract": "target_locate/1",
      "guidance": {"target_region": {"x": 0.527, "y": 0.457, "width": 0.214, "height": 0.179, "label": "earbuds case"}}}
```
좌표는 **보낸 사진 기준 0~1 비율**이에요(왼쪽 위가 0,0). 못 찾으면 `target_region: null`이고, 앱은 상자를 그리지 않아요.

**꼭 지켜 주세요**
- `meta.step_id`를 항상 보내요. 그 사이 사용자가 단계를 옮겼으면 서버가 `409 {stale: true}`로 결과를 버려요. 앱은 조용히 무시하면 돼요.
- 화면이 움직이는 동안에는 보내지 않아요. 흔들린 사진은 판정이 나쁘고 GPU만 써요.
- 판정 요청은 **한 번에 하나씩** 보내요. GPU가 하나라 겹치면 `CHECK_BUSY`가 와요.
- 기다리는 단계(`check_input: "window"`)는 사진 한 장 대신 `frames: [사진 4~40장]`(초당 4장)을 보내요.

### 3-5. 흐름 ③ 질문과 도움 요청

```mermaid
sequenceDiagram
  participant A as 앱 (수행자)
  participant B as 백엔드
  participant AI as AI 서버
  participant E as 앱 (전수자)
  A->>B: POST /api/sessions/{sid}/ask {question}
  B->>AI: 그대로 전달
  alt 답할 수 있음
    AI-->>A: status ANSWERED, answer, source, clip
  else 근거가 없음
    AI-->>A: status NEEDS_EXPERT, request_id
    Note over B: 백엔드가 '보낸 도움 요청'으로 기록
    E->>AI: GET /api/expert/requests
    E->>AI: POST /api/expert/requests/{id}/answer {skill_id, answer}
    A->>AI: GET /api/sessions/{sid}/answers (4초쯤마다)
    AI-->>A: 전수자 답 도착
  end
```

```json
요청 {"question": "이거 어떻게 해요?"}
응답 {"contract": "qa_answer/1", "status": "ANSWERED", "source": "fast_path", "intent": "how",
      "answer": "1단계: 케이스를 열어주세요. 이렇게 되면 완료예요: 케이스 뚜껑이 열려 있다.",
      "clip": {"start": 12.5, "end": 23.3, "url": "/api/skills/buds_auto/clip/12.5-23.3.mp4"}}
```

| `source` | 앱의 출처 칩 |
|---|---|
| `fast_path` | "레슨 안내" 또는 "작업 순서 안내" |
| `expert_video` | "전수자 영상" (근거가 모두 설명서면 "설명서") |
| `expert_qna` | "전수자 답변" — 전수자가 전에 답한 질문 |
| `escalated` (`NEEDS_EXPERT`) | "전수자에게 전달됨" |

전수자가 한 번 답한 질문은 다음부터 AI가 그 답으로 **바로** 답해요.

### 3-6. 흐름 ④ 전수자 영상 → 초안 → 승인

```mermaid
sequenceDiagram
  participant E as 앱 (전수자)
  participant B as 백엔드
  participant AI as AI 서버
  E->>B: POST /api/expert/videos?skill_id=&title=&equipment= (본문 = 영상)
  B->>AI: 스트리밍으로 전달
  AI-->>E: {job_id}
  Note over B: 백엔드가 '내 작업'으로 기록
  loop 분석 중 (3초마다)
    E->>B: GET /api/v1/works
    B->>AI: GET /api/expert/jobs/{job_id}
    B-->>E: status analyzing, progress %, stage_message
  end
  E->>AI: GET /api/expert/skills/{id}/review
  E->>AI: POST /api/expert/skills/{id}/edits (고치기, 경고 다시 계산)
  E->>AI: POST /api/expert/skills/{id}/approve {criteria_confirmed: true}
  Note over AI: 승인되면 수행자 GET /api/skills에 바로 나와요
```

- 내 작업 상태는 `analyzing`(AI 분석 중) → `review`(검토 대기) → `approved`(승인됨), 실패하면 `failed` → `POST /api/v1/works/{job_id}/retry`예요.
- 초안의 단계마다 `lint` 경고가 올 수 있어요. `VIEWPOINT`(완료 기준에 "화면 왼쪽" 같은 촬영 방향), `MULTI`(조건이 여러 개). 고칠 때마다 서버가 다시 점검해요.
- 승인은 자체 검사 때문에 5초쯤 걸려요(타임아웃 120초 권장). 승인된 레슨은 더 고칠 수 없어요.

### 3-7. 응답을 화면으로 바꾸는 규칙 (요약)

**앱은 판정하지 않아요. 아래 값만 보고 그려요.** 이 규칙은 `frontend/src/logic/lesson.js`에 있고, 가짜 서버 점검 도구가 Figma 화면 44개로 확인해요.

| 응답 값 | 화면 |
|---|---|
| `confirmed: true` | **통과 시트**. 이 값일 때만 통과예요 |
| `status: COMPLETE` (아직 `confirmed` 아님) | "거의 됐어요! 그대로 잠깐만요" (90%) |
| `evidence.rule`이 `complete_low…` | "거의 됐어요" (70%) |
| `evidence.choice: in_progress` | "진행 중이에요" (45%) |
| `evidence.selfcal.rule: selfcal_no_change` | "아직 시작 전이에요" (12%) |
| `hint.code: NO_CHANGE` ([다 했어요] 뒤) | 다시 확인 시트 "작업 전 화면과 거의 같아요" |
| `status: MANUAL` + `assist.similar` | 직접 확인 단계. "AI가 보기에 완료 장면과 비슷해요" (85%) |
| `status: CHECK_ERROR` / `UNKNOWN` | 통과 아님. 계속 지켜보거나 [맞게 했어요](직접 확인)로 넘겨요 |
| `guidance.target_region` | "여기" 상자. `null`이 4번 이어지면 "대상이 화면 안에 보이게 해 주세요" |

### 3-8. 오류와 타임아웃

| 상황 | 응답 | 앱·백엔드가 할 일 |
|---|---|---|
| AI 서버 꺼짐 | 백엔드 `502 {code: AI_UNAVAILABLE}` | "AI 서버에 연결하지 못했어요" + 다시 시도. 레슨 안내는 계속 보여 줘요 |
| 공용 서버 키 틀림 | 백엔드 `502 {code: AI_KEY}` | 백엔드 `AI_KEY` 확인 |
| 단계가 바뀐 뒤 도착한 판정 | `409 {stale: true}` | 조용히 무시 |
| 세션 없음 | `404` | AI 서버가 다시 켜졌다는 뜻(세션은 메모리에만 있어요). 레슨을 다시 시작 |
| GPU가 바쁨 | `status: CHECK_BUSY` 또는 `UNKNOWN` | 통과 아님. 잠시 뒤 다시 |
| 영상이 너무 큼 | `413` (400 MB 초과) | 720p 촬영을 안내 |
| 필드 빠짐·형식 틀림·경로 오타 | `400`·`404` + `{"error": "image_base64 또는 demo_image 필요"}`처럼 **무엇이 틀렸는지** | 메시지를 보고 요청을 고쳐요 |

**어디서 원인을 보나요?** 실패한 요청은 **백엔드 창**(팀 실행기로 켰으면 `scripts/.logs/backend.err.log`)에 한 줄씩 남아요. 예: `[12:25:02] 400 POST /api/sessions/s1/check 6ms — image_base64 디코딩 실패 (AI 서버)`. AI 서버가 꺼져 있으면 `AI_UNAVAILABLE (AI_URL=…, ECONNREFUSED)`처럼 잘못된 주소까지 보여 줘요. AI 서버 창에도 같은 오류가 남고, 예상 못 한 오류(500)는 원인 추적(traceback)까지 남아요. 모든 요청을 보려면 백엔드를 `LOG_REQUESTS=1`로 켜요.

| 요청 | 보통 응답 시간 (진짜 서버) | 앱 타임아웃 |
|---|---|---|
| `/check`, `/locate`, `/baseline` | 0.1~0.8 s | 15 s (자동 확인), 20 s ([다 했어요]) |
| `/ask` | 즉답 0.01 s · 근거 검색 + 생성 0.3~1.5 s | 45 s |
| `/recognize` | 0.6 s | 15 s |
| `/approve` | 약 5 s | 120 s |

### 3-9. 팀별 체크리스트

**프론트**
- [ ] 모든 요청을 백엔드 주소로 보내고, `X-User-Id` 헤더를 붙여요 (`src/api.ts`).
- [ ] 통과는 `confirmed === true`일 때만 띄워요. 확률이나 상태로 스스로 정하지 않아요.
- [ ] `/check`에 `meta.step_id`를 넣고, `409 stale`은 무시해요.
- [ ] `lesson_clip`이 `null`이면 `reference_before_url`·`reference_image_url` 사진 두 장으로 대신해요.
- [ ] 전수자에게 전달된 질문은 `GET /answers`로 4초쯤마다 확인해요.
- [ ] 화면 규칙을 바꿨다면 `check_ui_states.py`로 Figma 상태 44개를 다시 확인해요 ([§8](#8-테스트와-검증)).

**백엔드**
- [ ] `/api/*`는 요청·응답을 바꾸지 않고 중계해요. 영상 업로드와 Range 재생은 스트리밍으로 넘겨요.
- [ ] `AI_KEY`가 있으면 AI 서버로 가는 **모든** 요청에 `X-Access-Key`를 붙여요. 앱에는 절대 보내지 않아요.
- [ ] 세션 시작, 전달된 질문, 업로드 작업은 중계하면서 누구 것인지 기록해요 ([API 가이드 §9](../docs/AI_API_GUIDE.md#9-백엔드가-덧붙이는-것-백엔드-팀-필독)).
- [ ] AI 서버 시각(초)은 `/api/v1`에서 밀리초로 바꿔 줘요.

---

## 4. 기능별 알고리즘

### 4-1. 전수자 영상 → 레슨 초안 (`server/whatnext/expert/`)

영상 하나가 아래 순서로 레슨 초안이 돼요. 핵심 원칙은 **"단계 목록과 순서는 코드가 정하고, AI 모델은 문장만 쓴다"** 예요. 작은 모델이 단계를 지어내거나 빠뜨리는 것을 막기 위해서예요.

| 단계 | 하는 일 | 쓰는 기법 |
|---|---|---|
| 0. 미디어 준비 | 소리 뽑기, 프레임 뽑기, **화면 변화 곡선**(초당 4장 밝기 차이) | ffmpeg, OpenCV |
| 1. 음성 인식 | 한국어 말 → 문장 + **단어마다 시각** | faster-whisper medium (CPU). 163초 영상을 21초에 처리 |
| 2. 관찰 단위 나누기 | 말한 문장 하나 = 한 단위. 6초 넘게 말이 없으면 '기다림' 단위. 단, 그동안 화면이 많이 움직이면(영상 평균의 0.65배 이상) 앞 행동이 이어지는 걸로 봐요 | 규칙 (코드) |
| 3. 관찰 (Stage A) | 단위마다 장면 4장과 말을 함께 보여 주고 "무엇을 하는지" 기록 | Qwen3-VL-8B (로컬) 또는 Gemini |
| 4. 구조화 (Stage B) | 말을 행동/결과/정보/소개로 나눠요. 행동 = 단계, 결과("녹색 불이 들어와요") = 앞 단계의 **완료 기준** | LLM + JSON 형식 강제, 실패하면 규칙으로 |
| 5. 검증 (Stage C) | 정말 말한 내용인지(음성 인식과 대조), 기준이 '결과 상태'인지, "시계 방향" 같은 헷갈리는 말이 없는지, 빠진 말이 없는지 | 코드 |
| 6. 참고 장면 (Stage D) | 단계마다 **손이 없고 화면이 멈춘** 완료 장면을 골라요 | MediaPipe 손 검출 + 화면 변화 |
| 7. 확인 방식 (Stage E) | 단계마다 AI 확인 / 직접 확인을 정해요. 기다리는 단계는 **전수자 영상으로 기준값을 자동으로 맞춰요**(맞출 수 없으면 자동 확인을 맡기지 않아요) | 코드 (영상 신호) |
| 8. "여기" 영역·인식 등록 | 완료 장면의 작업 위치 상자, 장비 사진을 3초마다 최대 30장 등록 | Grounding DINO, DINOv2 |
| 9. 승인 전 자체 검사 | 초안 기준으로 판정을 실제로 돌려 봐요. 작업 전에도 '완료'라고 착각하는 단계는 직접 확인으로 내려요 | d1-2B |

전수자는 검토 화면에서 고친 뒤 승인해요. **AI가 만든 원본 초안은 지우지 않고**(`procedure.draft_ai.json`), 고친 기록도 남아요.

### 4-2. 완료 판정 — "이 단계 끝났나요?" (`server/whatnext/performer.py`)

```text
사진 1장 ─▶ d1-2B가 선택지마다 확률을 내요 (완료 / 진행 중 / 아직 / 안 보임)
            ├ 완료가 1등이고 확률 ≥ 0.8   → 완료
            ├ 완료가 1등이지만 확률이 낮음  → 판단 보류 ("거의 됐어요")
            └ 그 밖                        → 아직
            │
            ▼ 서버가 통과를 정해요 (앱은 결과만 받아요)
   자동 확인 : 최근 3번 중 완료가 2번 이상이어야 confirmed
   [다 했어요]: d1 + 작업 전 화면과 비교(DINOv2) + 작업 위치 영역 이중 확인
               → confirmed, 아니면 hint ("작업 전 화면과 거의 같아요" 등)
```

- **작업 전 화면 등록:** [해볼게요]를 누른 순간의 수행자 화면을 기준으로 삼아요. 전수자와 다른 장소·각도여도 "작업 전과 비교해 바뀌었나"를 볼 수 있어요. 이 방법으로 AI 확인 비율이 13%에서 44%로 올랐어요.
- **기다리는 단계**(추출이 끝날 때까지 등): 3초 동안 초당 4장을 묶어서 보내요. 서버가 손떨림을 보정(위상상관)하고 작업 위치의 움직임을 봐요. **움직임이 있었다가 멈춘 것이 2번** 확인되어야 완료예요. 처음부터 멈춰 있는 화면은 완료가 아니에요.
- **시간 제한:** 판정 1.8초, GPU 대기 1.5초를 넘기면 실패로 끝내요. 늦은 답 때문에 수행자를 기다리게 하지 않아요.

### 4-3. "여기" 작업 위치 표시 (`server/whatnext/target_match.py`)

전수자 완료 장면에서 정한 작업 위치 상자를 수행자 화면으로 옮겨요. 아래 방법을 차례로 시도하고, **확신하는 방법이 나오면 멈춰요. 끝까지 확신이 없으면 그리지 않아요.**

| 순서 | 방법 | 잘 맞는 경우 |
|---|---|---|
| 1 | 화면 전체 특징점 매칭 (SIFT + RANSAC homography) | 무늬가 많은 장비, 비슷한 각도 |
| 2 | DINOv2 패치 대응 | 무늬가 적은 장비 |
| 3 | 작업 위치 주변만 쓰는 특징점 매칭 (CLAHE · RootSIFT · MAGSAC) | 배경과 물체가 따로 움직일 때 |
| 4 | **물체 단위 찾기**: Grounding DINO로 후보를 찾고 DINOv2로 '대상 모습 모음'과 비교 (유사도 ≥ 0.55, 2등보다 0.05 이상 높을 때만) | 전수자와 **다른 장소**(다른 바닥·책상) |

특징점 방법(1·3)은 다음 세 가지를 **모두** 만족할 때만 믿어요. 같은 무늬의 바닥에 맞춰져서 상자가 물체 옆에 그려지는 문제를 막기 위해서예요.
- 대응점이 작업 위치 상자 안에 4개 이상
- 대응점이 서로 다른 자리 8곳 이상
- 옮긴 상자의 절반 이상이 화면 안

앱은 상자를 받은 뒤 카메라 움직임을 따라 상자를 옮겨요. 따라가지 못하면 상자를 숨겨요.

### 4-4. 장비 인식 (`server/whatnext/recognition.py`)

1. Grounding DINO로 장비 이름(영어, 분석 때 자동으로 뽑아요)을 찾아요.
2. 찾은 부분을 **여러 각도로 등록한 사진**(DINOv2)과 색 분포로 비교해요.
3. 1등 유사도가 0.30 이상이고 2등보다 0.05 이상 높아야 인식이에요. 차이가 작으면 `ambiguous`를 돌려주고, 앱은 목록에서 고르게 해요.

(특징점 방식은 단색 가전에서 재현율 0.11이라 버렸어요.)

### 4-5. 질문 답변 (`server/whatnext/qa.py`, `knowledge.py`)

```text
질문 ─▶ ① 바로 답 (AI 모델 없이, 0.01초)
          · "다음은 뭐예요?", 전수자가 답한 것과 거의 같은 질문
          · "어떻게 해요? / 다 됐는지 어떻게 알아요? / 잘못하면?" — 질문의 낱말이 지금 단계 내용 안에 있을 때만
     ─▶ ② 근거 찾기: 단계 안내, 전수자가 한 말, 관찰 기록, 승인된 설명서, 전수자 답변 (한국어 형태소 원형으로 검색)
     ─▶ ③ d1-2B가 "이 근거로 답할 수 있나"를 확률로 판정 (0.65 이상)
          ├ 예  → Qwen3.5-2B가 근거를 인용해 문장 작성 (근거와 안 맞으면 근거 원문으로 대신)
          └ 아니오 → 전수자에게 도움 요청 (같은 단계의 같은 질문은 하나로 묶어요)
     ─▶ 전수자 답변 → 지식으로 저장 → 다음부터 같은 질문은 ①에서 바로 답
```

- **안전 질문**(물이 새요, 연기, 감전 …)은 전수자 답이 근거로 없으면 **항상** 전수자에게 보내요.
- 작은 생성 모델은 "내가 답할 수 있는지"를 스스로 판단하지 못해요(너무 조심하거나 지어내요). 그래서 확률을 내는 판정 모델(d1)과 문장 쓰는 모델(Qwen3.5-2B)로 역할을 나눴어요.

---

## 5. 사용 모델

모두 무료(오픈 가중치)예요. 시간은 RTX 3050 8 GB 기준이에요.

| 역할 | 모델 | 메모리 | 속도 | 고른 이유 |
|---|---|---|---|---|
| 실시간 완료 판정 | **d1-2B Q8** (LiquidAI decision model) | 2.4 GB | 0.16~0.2 s | 확률을 내서 "확신할 때만 통과"를 걸 수 있어요. 잘못 통과 0~0.8% |
| 질문 답할 수 있나 판정 | d1-2B (같은 서버) | — | 0.07 s | |
| 질문 답 작성 | **Qwen3.5-2B Q4** | 2 GB | 0.3~0.9 s | 근거를 인용해 답해요. LFM3-VL-2B로 바꿔도 비슷해요 |
| 전수자 영상 분석 | **Qwen3-VL-8B Q4** (로컬) | 6 GB | 영상 1개 6~10분 | 판정 기준 문장이 Gemini보다 정확해요(새 물체 잘못 통과 0 vs 13/64). 실시간 모델과 번갈아 띄워요 |
| ↳ 빠른 대안 | Gemini 3.5-flash-lite (무료 등급) | — | 1.7~3.4분 | 빠르지만 '말하지 않은 위치'를 지어 넣어요. 승인 전 검사가 꼭 필요해요 |
| 음성 인식 | **faster-whisper medium** (CPU) | CPU | 163초 영상 21초 | 단어 시각이 실제 동작과 0.5초 안으로 맞아요 |
| 물체·장비 찾기 | **Grounding DINO tiny** | ~1 GB | 0.2 s | 이름으로 찾는 검출 모델 |
| 이미지 특징 비교 | **DINOv2** base / small | 작음 | — | "여기" 물체 찾기, 작업 전 대비 변화, 장비 인식 |
| 손 찾기 | MediaPipe Hand Landmarker | CPU | | 손 없는 완료 장면 고르기 |
| 선택 | LFM3-VL-2B (`--preset gpu8`), multilingual-e5-small | | | 두 번째 의견 판정, 뜻으로 검색 |

<details>
<summary>판정 모델 비교 (E15, 같은 사진·같은 기준)</summary>

| 모델 | 네스프레소 iPhone (독립 48장) | 새 물체 3개 (64장) | 속도 | 메모리 |
|---|---|---|---|---|
| d1-2B (기본) | 20–22 · 잘못 통과 0 | 0 · 잘못 통과 0 | 0.2 s | 2.4 GB |
| Qwen3-VL-8B | 39 · 0 | 5 · 3 | 1.1 s | 6 GB |
| LFM3-VL-2B | 39 · 3 | 8 · 0 | 0.4 s | 2.5 GB |
| d1 + LFM3 합의 | 39 · 1 | 7 · 0 | 0.6 s | 4.9 GB |
| Gemini 3.5-flash-lite | 38 · 1 | 20 · 4 | 4.8 s | 클라우드 |
| Qwen3.5-2B | 1 | 8 | 0.5 s | 2 GB |
| SmolVLM2-500M | 0 | 0 | 1.4 s | 1 GB |

처음 보는 물체는 **어떤 모델도** 잘 확인하지 못했어요. 그래서 범용 판정은 '확신할 때만 확인됨'인 보조 역할로 두고, 작업 전 화면 비교와 작업 위치 이중 확인을 더했어요. 자세히: [model_comparison.md](server/docs/model_comparison.md)
</details>

---

## 6. 현재 성능

평가한 장비는 네스프레소 커피 머신, 다이슨 드라이기, 삼성 버즈 충전, 삼성 프린터 조립이에요. 모두 실제 모델을 돌린 값이에요.

| 기능 | 무엇을 쟀나 | 결과 | 출처 |
|---|---|---|---|
| 전수자 분석 | 단계 구조 정확도 (정답 단계 대비 precision / recall) | **1.0** / 0.83~1.0 | E11·E16 |
| 완료 판정 | 완료 직후 [다 했어요] → AI 통과 | **49/88 (56%)** | 11라운드 |
| | 하지 않았는데 통과 | **0/68** | 11·12라운드 |
| | 서버 판정 시간 | **0.18 s** (휴대폰 전체 간격 중앙값 0.98 s) | 15라운드 |
| "여기" | 평가 세트 6개 합계, 맞음 / 잘못 | **202 / 4** (이전 196 / 22) | E33 |
| | 다른 장소에서 찍은 실기기 23장 | 4 → **22장 찾음** | E31 |
| | 시간 | 중앙값 0.15 s, p95 0.5 s | E33 |
| 장비 인식 | 네스프레소 iPhone (독립 104장) | **104/104**, 잘못 인식 0 | E20 |
| | 전체 160장 | 148/160, 잘못 인식 8 | E20 |
| 질문 답변 | 지어낸 답 | **0** (모든 질문 세트) | E6·E11·E17 |
| | 답 없는 질문 → 전수자에게 | **24/24** | E17 |
| | "이거 어떻게 해요?" 류 추천 질문 | 0/6 → **6/6 답함** | 15라운드 |
| 통합 | 실제 모델 전체 흐름 (영상 4개: 업로드 → 승인 → 레슨 → 질문 → 전수자 답) | **44/44** | 13라운드 |

> **주의:** 일부 기준값(판정 0.8, 질문 0.65 등)은 같은 평가 세트를 보고 골랐어요. 실기기 기록(`--save-frames`)으로 계속 다시 재고 있어요.

---

## 7. v1 → v2 → server, 이렇게 발전했어요

```mermaid
flowchart LR
  V1["v1 (~11-03)<br/>영상에서 절차를 뽑을 수 있나"] --> V2["v2 (11-03~)<br/>실시간 판정 구조 재설계"]
  V2 --> S1["server 1~3R (11-14)<br/>시나리오 연결 · 여러 장비"]
  S1 --> S2["5~9R (11-15)<br/>모델 비교 · 인식 · 실시간 · '여기'"]
  S2 --> S3["10~13R (11-15~16)<br/>레슨 모드 · 정확도 · 실기기"]
  S3 --> S4["14~15R (11-18~19)<br/>모바일 앱 · 시연 반영 · 팀 개발"]
```

### v1 · v2 — 지금 구조의 바탕이 된 두 번의 실험

v1·v2 코드와 결과는 AI 담당 PC에만 보관하고 git에는 올리지 않아요. 결과만 요약하면 이래요.

| | v1 (~11-03) | v2 (11-03 ~ 11-13) |
|---|---|---|
| 풀려던 질문 | 작업 영상에서 단계를 자동으로 뽑을 수 있을까? | 카메라 화면으로 단계 완료를 **실시간으로, 믿을 만하게** 확인할 수 있을까? |
| 한 일 | 네스프레소 영상 1개로 로컬(Qwen3-VL-8B + Whisper)과 클라우드(Gemini 영상 분석) 비교, 수행자용 시제품(Streamlit) | 판정 구조를 처음부터 다시 설계, d1-2B 벤치마크, 손떨림 보정 자동 관찰, iPhone 평가 방법 |
| 잘된 것 | Gemini가 깜빡임·추출 시작/끝·레버 방향을 맞췄고, 단계마다 근거 시각이 붙었어요 (지어낸 시각 0건) | 상태 5가지(안 보임/진행 중/완료/실수/불확실), **2초 시간 제한**, 연속 확인, 언제 말할지 정하는 규칙 |
| 안 된 것 | 로컬 8B는 시간 변화를 이해 못 함(18.5분 걸림) · Gemini 판정은 503 오류, 재시도 끝에 **47.6초** · 사진 한 장으로 맞다/틀리다만 판단해 "진행 중"과 "틀림"을 구분 못 함 | 자동 확인 단계가 12개 중 **2개**뿐(장비마다 사람이 기준을 만들어야 함) · 영상 → 단계 자동 생성 없음 |

**여기서 배워 지금 server에 그대로 들어간 것**
- **분석과 판정을 나눠요.** 분석은 오래 걸려도 되는 강한 모델, 판정은 2초 안에 끝나는 빠른 모델이 맡아요.
- **AI가 실패해도 단계 안내는 계속돼요.** 판정이 늦거나 실패하면 '확인 안 됨'으로 끝내고 사람이 넘길 수 있어요.
- **AI 초안은 사람이 승인해야 공개돼요.** 원본 초안은 지우지 않아요.
- **보이지 않는 것은 판정하지 않고, 확신할 때만 '확인됨'이라고 해요.**

### server — "전수자 → 수행자 전체가 실제로 동작하게" ([server/docs/](server/docs/))

| 라운드 | 주제 | 핵심 결과 |
|---|---|---|
| 1R (E1–E7) | 시나리오 전체 연결 | 영상 → 초안 자동 생성(약 7분), 인식 → 판정 → 질문 → 전수자 답이 쌓이는 흐름까지. 발견: 전수자가 말하지 않은 기준이 빠지면 잘못 통과가 생겨요 |
| 2R (E8–E10) | 정확성·실시간성 | 말 기준 단계 나누기로 AI 기준이 사람 기준과 거의 같아졌어요. 질문 답 역할 분리로 지어낸 답 0. 물체 찾기 404 → 205 ms |
| 3R (E11) | 여러 장비로 넓히기 | 다이슨·버즈·프린터. 단계 정확도 1.0, 새 장비 잘못 통과 2/48 → 0/52, 인식 30 → 36/42 |
| E12–E14 | 각도 맞추기·8B 판정·예시 참조 | 참고 장면을 판정 모델에 같이 넣으면 잘못 통과가 늘어요 → 사람 비교용으로만 |
| 5R (E15–E18) | 모델 비교 (영상 4개 × 7종) | 기본 구성 확정, 8 GB용 `--preset gpu8`. iPhone 사진 회전(EXIF) 버그 발견·수정 |
| 6R (E19–E21) | 질문·인식 고도화 | 한국어 형태소 검색, 전수자 승인 FAQ, 여러 각도 등록 인식 **104/104** |
| 8R (E24–E25) | 실시간 연속 스트림 | 자동 진행 2/17 → 7/17(작업 전 비교), 잘못 진행 51번 중 1번. 손 없이 쓰기, 음성 질문, 읽어 주기 |
| 9R (E26) | "여기" 작업 위치 | 특징점 → DINOv2, 정밀도 0.93, 확신 없으면 그리지 않기, 61 ms |
| 10R (E27) | 레슨 모드 (배우기 → 해보기 → 통과) | '작업 전' 화면 등록으로 AI 확인 13% → **44%**, 안 했는데 통과 0/68 |
| 11R (E28–E29) | 정확도 | AI 통과 44% → **56%**, "여기" 27 → 32/54 |
| 12R (E30) | 남은 약점 | 작업 위치 이중 확인, "여기" 상자 따라가기. 효과 없던 시도 6가지 기록 |
| 13R (E31–E32) | 실기기 반영 | 물체 단위 "여기"(다른 장소 4 → 22/23), 모든 단계에 AI 참여, 잘못된 행동 안내, 첫 표시 2.5 → 0.8 s |
| 14R | 모바일 앱 | Figma 화면 → Expo 앱 + 앱 백엔드, 앱 전체 흐름 자동 테스트 |
| 15R (E33) | 휴대폰 시연 반영·팀 개발 | 배경에 맞춰지던 "여기" 차단(잘못 22 → 4), 추천 질문 바로 답, 가짜 AI 서버, 공용 서버·접속 키, GPU 정리 |

<details>
<summary>시도했지만 쓰지 않은 것 (실패 기록도 중요해요)</summary>

| 시도 | 결과 | 쓰지 않은 이유 |
|---|---|---|
| 전수자 완료 장면을 판정 모델에 같이 넣기 | 잘못 통과 증가 (d1·Qwen8B 모두) | 모델이 장면이 비슷한지에 끌려요 → 사람 비교용으로만 |
| 범용 AI의 '아직'을 "달라요"로 보여 주기 | 실제 완료의 70%가 '완료'를 못 받음 | 틀린 안내가 돼요 → '확인 안 됨'으로만 표시 |
| 화면이 멈추면 기다리는 단계 완료 | 추출 전에도 멈춰 있어 잘못 통과 | '움직였다가 멈춤'으로 바꿈 |
| 특징점으로 장비 인식 | 재현율 0.11 (단색 가전) | 색 분포 + DINOv2로 |
| [다 했어요] 뒤 3장 모두 통과해야 통과 | 동작 중 통과 34 → 29지만 정상 통과도 49 → 34 | 정상 통과가 너무 줄어요 |
| 손이 상자를 가리면 판정 보류 | 해당 화면이 거의 없음 | 효과 없음 |
| 전수자 완료 장면을 여러 장으로 늘리기 | 완료 46 → 51, 안 했는데 통과 1 | 안전 우선 |
| 윤곽선 매칭 | 정밀도 0.69 | 믿을 기준이 없음 |
| Gemini 초안을 판정 기준으로 | 새 장비 잘못 통과 13/64 | 로컬 8B 초안이 기본 |
| 화면 전체 특징점 매칭만 쓰기 | 맞음은 늘지만 잘못 3 → 12 | 무늬 많은 배경에 맞춰져요 |

전체 목록: [accuracy_realtime.md](server/docs/accuracy_realtime.md) §3, [accuracy_round12.md](server/docs/accuracy_round12.md)
</details>

---

## 8. 테스트와 검증

| 무엇을 | 명령 (`ai/`에서) | 개수 |
|---|---|---|
| AI 서버 단위 테스트 | `.\.venv\Scripts\python -m unittest discover -s server/tests` | 278 (GPU·네트워크 없음) |
| AI 서버 JS (손떨림·자동 관찰) | `node --test server/tests/js/*.test.js` | 48 |
| 가짜 서버 단위 테스트 | `mock\.venv\Scripts\python -m unittest mock/test_mock.py` | 16 |
| **Figma 화면 상태 점검** | `mock\.venv\Scripts\python mock/check_ui_states.py` | 44 |
| 앱 전체 흐름 (헤드리스 Chrome + 가짜 카메라) | `cd ..\frontend` → `npx expo export --platform web --output-dir dist` → `..\ai\mock\.venv\Scripts\python test/e2e/run_e2e.py --ai mock` | 화면 26장 |

**Figma 화면 상태 점검**은 앱 → 백엔드 → 가짜 AI 서버로 화면 상태마다 응답을 실제로 만들어요. 그 응답을 앱의 화면 규칙(`frontend/src/logic`)에 그대로 넣어서, 해보기 진행률, 통과·다시 확인 시트, 질문 출처 칩, 내 작업 칩, 초안 경고가 Figma대로 나오는지 확인해요.

**진짜와 가짜가 같은지 확인하기** (AI 서버 API를 바꿨다면 반드시 해요)
1. 진짜 서버에 요청 59개를 보내 기록해요: `python mock/contract_probe.py <진짜 주소> real.json --key <키>`
2. 가짜 서버에도 똑같이 보내요: `python mock/contract_probe.py http://127.0.0.1:8800 mock.json`
3. 비교해요: `python mock/compare_contract.py real.json mock.json` → **차이 0**이어야 해요
4. [docs/AI_API_GUIDE.md](../docs/AI_API_GUIDE.md)와 [mock/CONTRACT_REPORT.md](mock/CONTRACT_REPORT.md)를 고쳐요

마지막 결과(2026-11-19): 요청 59개 · 같음 58 · 허용된 차이 1 · **형식 차이 0**. 자세한 방법은 [mock/README.md §6](mock/README.md#6-검증하기)에 있어요.

---

## 9. AI가 지키는 안전 원칙

1. **잘못 통과를 가장 피해요.** 확신할 때만 '확인됨'이라고 해요. 아니면 사람이 [맞게 했어요]로 넘겨요.
2. **단계 이동은 사람이 해요.** AI에 오류가 나도 완료로 대신하지 않아요.
3. **확신하지 못하면 그리지 않아요.** "여기" 상자, 방향 화살표 모두요.
4. **근거 없는 답을 하지 않아요.** 근거를 인용하지 못하면 전수자에게 보내요. 안전 질문은 항상 전수자 근거가 있어야 답해요.
5. **늦은 답은 답이 아니에요.** 시간을 넘기면 실패로 끝내고, 레슨 안내는 AI 없이 계속돼요.
6. **AI 초안은 지우지 않아요.** 전수자가 고친 기록과 승인 기록이 남아요. 승인 전 레슨은 수행자에게 보이지 않아요.
7. **특정 장비에 맞춘 땜질을 하지 않아요.** 원리로 고치고, 새 장비에서 다시 확인해요.

---

## 10. 한계와 다음 할 일

| 한계 | 지금은 이렇게 해요 | 다음에 |
|---|---|---|
| 처음 보는 장비에서 범용 판정이 약해요 | 작업 전 대비 변화 + 작업 위치 이중 확인, 확신할 때만 통과 | 현장 사용 기록으로 단계 전용 판정기 만들기 |
| 전수자가 말하지 않은 기준("추출구 아래")이 빠져요 | 승인 전 검사·경고, 전수자가 기준을 꼭 확인 | 기준 보강 제안 |
| 같은 모델 장비 2대는 구분 못 해요 | 목록에서 고르기 | QR / NFC |
| 휴대폰 자동 확인 간격이 약 1초예요 (서버는 0.18 s) | 사진 찍는 시간·전송 시간 기록 | 느린 쪽 줄이기 |
| 기준값을 같은 평가 세트에서 골랐어요 | 문서에 표시 | 새 실기기 기록으로 다시 재기 |
| GPU 하나로 분석과 실시간을 번갈아 써요 | 분석 중에는 판정이 `CHECK_BUSY` | 분석을 다른 GPU·클라우드로 |
| 단계와 상관없는 질문이 단계마다 쌓일 수 있어요 | 단계별로 묶음 | 레슨 단위로 묶기 |
| 앱에 설명서 승인 화면이 없어요 | 서버 준비 스크립트가 설명서 제안을 승인해 둬요 | 전수자 화면에 추가 |

지금 범위 밖이거나 결정이 필요한 것: [server/docs/확장고려사항.md](server/docs/확장고려사항.md)

---

## 11. 문서 지도

| 문서 | 내용 |
|---|---|
| [docs/TEAM_DEV.md](../docs/TEAM_DEV.md) | 팀원 실행 방법, 공용 서버, 문제 해결 |
| [docs/AI_API_GUIDE.md](../docs/AI_API_GUIDE.md) | API 요청·응답·화면 규칙 전체 (프론트·백엔드 필독) |
| [mock/README.md](mock/README.md) | 가짜 AI 서버, 시나리오, **Figma 화면별로 보는 법** |
| [server/README.md](server/README.md) | 진짜 AI 서버 코드 구조, 실행 옵션, 처음 준비하기 |
| [server/docs/backend_contract.md](server/docs/backend_contract.md) | AI ↔ 백엔드·앱 계약 (서버가 정하는 것) |
| [server/docs/direction.md](server/docs/direction.md) | 설계 결정과 이유 |
| [server/docs/experiments.md](server/docs/experiments.md) | 실험 E1~E21 원본 기록 |
| [server/docs/model_comparison.md](server/docs/model_comparison.md) · [model_review.md](server/docs/model_review.md) | 모델 비교·선택 |
| `server/docs/*_round*.md` | 라운드별 실험 (2·6·8·9·10·11·12·13·15) |
| [server/docs/filming_guide.md](server/docs/filming_guide.md) | 전수자 촬영 가이드 |
| [server/docs/mobile_test.md](server/docs/mobile_test.md) | 휴대폰 실기기 테스트 |
