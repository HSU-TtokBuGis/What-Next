# What-Next AI 파트

> **전수자**(일을 잘 아는 사람)가 작업 영상을 **한 번** 찍어 올리면, AI가 단계별 레슨을 만들어요.
> **수행자**(처음 하는 사람)가 휴대폰 카메라로 장비를 비추면, AI가 **지금 단계를 끝냈는지 실시간으로 확인**하고 **"여기"** 작업 위치를 표시해 줘요.
> 모르는 게 생기면 전수자 영상과 설명서를 근거로 답하고, 답할 수 없으면 전수자에게 질문을 넘겨요.

- 모든 AI 모델은 **무료**이고, **GPU 한 장(RTX 3050 8 GB)** 으로 돌아가요. 클라우드 서버를 이용하는 방법은 개발 중이에요.
- 프론트·백엔드 팀원은 **GPU가 없어도 돼요.** 평소에는 가짜 AI 서버(`mock/`)에 붙여 개발하고, 통합 테스트·시연 때만 AI 담당이 연 진짜 서버에 붙어요.
- 이 폴더는 **AI 서버**예요. 앱과 백엔드는 프론트·백엔드 팀이 만들고, 이 문서와 [AI API 가이드](AI_API_GUIDE.md)를 보고 AI 서버에 연동해요.

| 나는 | 읽을 순서 |
|---|---|
| 프론트(앱) 팀원 | [§2 가짜 서버 켜기](#2-빠르게-실행하기) → [§3 연동 흐름](#3-앱백엔드는-ai-서버와-이렇게-연동해요) → [AI API 가이드](AI_API_GUIDE.md) → [Figma 화면별로 보는 법](mock/README.md#3-figma-화면별로-보는-법) |
| 백엔드 팀원 | [§2](#2-빠르게-실행하기) → [§3](#3-앱백엔드는-ai-서버와-이렇게-연동해요) (특히 §3-2, §3-8) → [AI API 가이드 §9](AI_API_GUIDE.md#9-백엔드가-맡으면-좋은-것-권장-연동-방식) |
| AI 동작·성능이 궁금해요 | [§4 알고리즘](#4-기능별-알고리즘) → [§5 모델](#5-사용-모델) → [§6 성능](#6-현재-성능) |

## 목차

1. [폴더 지도](#1-폴더-지도)
2. [빠르게 실행하기](#2-빠르게-실행하기)
3. [앱·백엔드는 AI 서버와 이렇게 연동해요](#3-앱백엔드는-ai-서버와-이렇게-연동해요) ★ 프론트·백엔드 필독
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
├─ README.md         이 문서
├─ AI_API_GUIDE.md   ★ AI 서버 요청·응답 전체 (프론트·백엔드 필독)
├─ mock/             ★ 가짜 AI 서버 — 팀원은 이것만 켜면 돼요 (GPU 없음, 응답 형식은 진짜와 같음)
├─ server/           진짜 AI 서버 — 실제 모델로 판단 (AI 담당이 운영)
└─ scripts/          AI 담당용 실행기 (팀 공용 서버 열기, GPU 서버 연결)
```

모델 파일(약 15 GB)·시연 사진과 영상·API 키는 git에 없어요. 그래서 진짜 서버는 AI 담당 PC에서만 돌고, 팀원 PC의 가짜 서버는 회색 대체 이미지·대체 영상을 보여 줘요.

---

## 2. 빠르게 실행하기

### 2-1. 팀원 (GPU 없음) — 가짜 AI 서버 켜기

저장소 맨 위에서 한 줄이면 돼요. 필요한 것은 **Python 3.11 이상**뿐이고, 처음 한 번은 패키지(약 60 MB)를 자동으로 설치해요.

```powershell
powershell -ExecutionPolicy Bypass -File ai\mock\run_mock.ps1     # Windows
./ai/mock/run_mock.sh                                              # macOS · Linux
```

```text
가짜 AI 서버  http://127.0.0.1:8800   (GPU 없음 · 응답 형식은 진짜 AI 서버와 같음)
```

`curl http://127.0.0.1:8800/api/skills`에서 레슨 3개(버즈, 네스프레소, 프린터)가 나오면 준비 완료예요.

- 백엔드의 AI 서버 주소를 `http://127.0.0.1:8800`으로 두고 개발하면 돼요. 브라우저(Expo 웹)에서 바로 불러도 돼요(CORS 허용).
- 브라우저로 `http://127.0.0.1:8800/`을 열면 동작하는 레슨 참고 화면, `/expert`는 전수자 참고 화면이에요. 디자인은 Figma와 다르지만 요청·응답 흐름과 화면 규칙을 그대로 볼 수 있어요.
- 시나리오 바꾸기(항상 통과, 판정 오류, 느린 서버 …)와 Figma 화면별로 보는 법: [mock/README.md](mock/README.md)

### 2-2. 팀원 — 공용 진짜 AI 서버에 붙기 (통합 테스트·시연)

AI 담당이 메신저로 **주소(AI_URL)와 접속 키(AI_KEY)** 를 보내 줘요.

1. 백엔드의 AI 서버 주소를 `AI_URL`(`https://xxxx.trycloudflare.com`)로 바꿔요.
2. 백엔드가 AI 서버로 보내는 **모든 요청**에 헤더 `X-Access-Key: <AI_KEY>`를 붙여요.
3. 키는 백엔드 환경 변수 같은 곳에만 두고, **앱 코드나 git에는 절대 넣지 않아요.**

```bash
curl -H "X-Access-Key: <AI_KEY>" https://xxxx.trycloudflare.com/api/skills    # 연결 확인
```

키가 틀리면 `401 {"code": "ACCESS_KEY"}`가 와요. 터널 주소는 AI 담당이 서버를 다시 켤 때마다 바뀌고, 키는 그대로예요.

### 2-3. AI 담당 (GPU PC)

```powershell
cd ai
powershell -ExecutionPolicy Bypass -File scripts\start_shared_ai.ps1          # 팀 공용 서버 (키 + 터널, 끝에 AI_URL·AI_KEY 출력)
.\.venv\Scripts\python server/scripts/whatnext_server.py --start-models      # 혼자 쓸 때
```

처음 준비: [server/README.md §2](server/README.md#2-처음-준비하기-새-gpu-pc) · 업로드·분석 시간 측정과 GPU 서버 연결: [server/docs/gpu_server.md](server/docs/gpu_server.md)

---

## 3. 앱·백엔드는 AI 서버와 이렇게 연동해요

> 앱·백엔드의 화면과 API는 프론트·백엔드 팀이 설계해요. 이 장은 **AI 서버를 어떻게 부르면 되는지**와 **권장 구조**예요.
> 요청·응답은 짧게 줄였어요. 필드 하나하나의 뜻과 전체 예시는 [AI API 가이드](AI_API_GUIDE.md)에 있어요.

### 3-1. 누가 무엇을 맡나요 (권장)

| | 앱 | 백엔드 | AI 서버 (`ai/server` 또는 `ai/mock`) |
|---|---|---|---|
| 아는 것 | 백엔드 주소 하나 | 사용자, 역할, 북마크, 저장한 답, 보낸 도움 요청, 내 작업, 레슨 기록 | 레슨(Skill), 세션(지금 몇 단계인지), 질문 요청, 분석 작업 |
| 하는 일 | 화면 그리기, 카메라 사진 찍기, 화면이 멈췄는지 보기 | 자체 API 처리 + `/api/*`를 AI 서버로 **그대로 중계** | 판정, "여기", 장비 인식, 질문 답, 영상 분석, **통과 확정** |
| 하지 않는 일 | 통과 여부를 스스로 정하지 않아요 | 판정 값을 바꾸지 않아요 | 사람이 누구인지 몰라요 |

### 3-2. 요청이 지나가는 길

```text
 앱 ──▶ 백엔드
          ├─ 백엔드 자체 API (사용자·북마크·기록 …, 백엔드 팀이 설계)
          └─ /api/*  → AI 서버로 그대로 전달 ──(X-Access-Key, 공용 서버일 때만)──▶ AI 서버 :8800
                       응답도 그대로 앱에 돌려줘요
                       (세션 시작·전달된 질문·업로드 작업은 누구 것인지 기록하면 좋아요 → API 가이드 §9)
```

- 백엔드가 `/api/*`를 그대로 넘기면, 앱은 `백엔드주소 + /api/...`로 부르면 돼요. 예: `POST {백엔드}/api/sessions/s5/check`
- 영상·사진 URL(`/api/skills/.../clip/...mp4`, `.../reference.jpg`)도 앞에 주소를 붙여서 써요. 영상은 Range(부분 요청)를 지원해요.
- 업로드(최대 2 GB)와 영상 재생은 스트리밍으로 넘겨요. 공용 서버(무료 터널)는 요청 하나에 약 500 MB까지라 큰 영상은 **나눠 올리기**를 써요 ([API 가이드 §8-1-1](AI_API_GUIDE.md#8-1-1-큰-영상-나눠-올리기-post-apiexpertuploads-권장-400-mb가-넘을-수-있으면)).
- 접속 키는 **백엔드에만** 있어요. 앱 코드나 앱 설정에는 넣지 않아요.

### 3-3. 흐름 ① 수행자 레슨 — 한 단계가 도는 순서

```mermaid
sequenceDiagram
  participant A as 앱
  participant AI as AI 서버 (백엔드 경유)
  A->>AI: POST /api/sessions {skill_id}
  AI-->>A: view (지금 단계 안내, 시연 영상, 완료 기준)
  Note over A: [배우기] lesson_clip 영상 재생
  A->>AI: POST /api/sessions/{sid}/baseline (카메라 첫 장 = '작업 전')
  loop 화면이 멈춰 있을 때마다
    A->>AI: POST /api/sessions/{sid}/check (사진, trigger_reason: stream)
    AI-->>A: status, confirmed, evidence
    A->>AI: POST /api/sessions/{sid}/locate (사진)
    AI-->>A: guidance.target_region ("여기" 상자)
  end
  alt confirmed == true
    Note over A: 통과 시트 (AI가 확인했어요)
  else 사용자가 [다 했어요]
    A->>AI: POST /api/sessions/{sid}/check (trigger_reason: user_claim)
    AI-->>A: confirmed / hint / assist
  end
  A->>AI: POST /api/sessions/{sid}/next
  AI-->>A: 다음 단계 view
```

**레슨 시작** `POST /api/sessions {"skill_id": "buds_auto"}` → **view**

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
- 화면이 움직이는 동안에는 보내지 않아요. 흔들린 사진은 판정이 나쁘고 GPU만 써요. 연속 두 장이 비슷할 때가 '멈춤'이에요 (참고 구현: [`server/whatnext/static/motion_estimator.js`](server/whatnext/static/motion_estimator.js)).
- 판정 요청은 **한 번에 하나씩** 보내요. GPU가 하나라 겹치면 `CHECK_BUSY`가 와요.
- 기다리는 단계(`check_input: "window"`)는 사진 한 장 대신 `frames: [사진 4~40장]`(초당 4장)을 보내요. 지금 시연 레슨에는 없지만 새 영상에서 생길 수 있어요(우선순위 낮음).
- 북마크한 단계부터 이어 하려면 레슨을 시작한 뒤 그 단계까지 `/next`를 부르면 돼요.

### 3-4. 흐름 ② 질문과 도움 요청

```mermaid
sequenceDiagram
  participant A as 앱 (수행자)
  participant AI as AI 서버 (백엔드 경유)
  participant E as 앱 (전수자)
  A->>AI: POST /api/sessions/{sid}/ask {question}
  alt 답할 수 있음
    AI-->>A: status ANSWERED, answer, source, clip
  else 근거가 없음
    AI-->>A: status NEEDS_EXPERT, request_id
    Note over A,AI: 백엔드가 '보낸 도움 요청'으로 기록하면 좋아요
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

### 3-5. 흐름 ③ 전수자 영상 → 초안 → 승인

```mermaid
sequenceDiagram
  participant E as 앱 (전수자)
  participant AI as AI 서버 (백엔드 경유)
  E->>AI: POST /api/expert/videos?skill_id=&title=&equipment= (본문 = 영상)
  AI-->>E: {job_id}
  Note over E,AI: 백엔드가 '내 작업'으로 기록하면 좋아요
  loop 분석 중 (3초쯤마다)
    E->>AI: GET /api/expert/jobs/{job_id}
    AI-->>E: status, stage, progress[] (단계 문구)
  end
  E->>AI: GET /api/expert/skills/{id}/review
  E->>AI: POST /api/expert/skills/{id}/edits (고치기, 경고 다시 계산)
  E->>AI: POST /api/expert/skills/{id}/approve {criteria_confirmed: true}
  Note over AI: 승인되면 수행자 GET /api/skills에 바로 나와요
```

- 큰 영상(400 MB 넘을 수 있음)은 **나눠 올리기**(`/api/expert/uploads` → 조각 → 완료)를 써요. 완료하면 같은 job이 나와요.
- 작업 상태는 `queued`·`running`(분석 중) → `done`(검토 대기)이고, 실패하면 `failed` → `POST /api/expert/jobs/{job_id}/retry`예요. 분석은 한 번에 하나씩이라 앞 분석이 있으면 `queued`로 기다려요. 진행률 % 표는 [API 가이드 §9](AI_API_GUIDE.md#9-백엔드가-맡으면-좋은-것-권장-연동-방식)에 있어요.
- 초안의 단계마다 `lint` 경고가 올 수 있어요. `VIEWPOINT`(완료 기준에 "화면 왼쪽" 같은 촬영 방향), `MULTI`(조건이 여러 개). 고칠 때마다 서버가 다시 점검해요.
- 승인은 자체 검사 때문에 5초쯤 걸려요(타임아웃 120초 권장). 승인된 레슨은 더 고칠 수 없어요.

### 3-6. 응답을 화면으로 바꾸는 규칙 (요약)

**앱은 판정하지 않아요. 아래 값만 보고 그려요.** 자세한 규칙은 [API 가이드 §6](AI_API_GUIDE.md#6-판정-결과를-화면으로-바꾸는-규칙)에 있어요.

| 응답 값 | 화면 |
|---|---|
| `confirmed: true` | **통과 시트**. 이 값일 때만 통과예요 |
| `status: COMPLETE` (아직 `confirmed` 아님) | "거의 됐어요! 그대로 잠깐만요" (90%) |
| `evidence.rule`이 `complete_low…` | "거의 됐어요" (70%) |
| `evidence.choice: in_progress` | "진행 중이에요" (45%) |
| `evidence.selfcal.rule: selfcal_no_change` | "아직 시작 전이에요" (12%) |
| `hint.code: NO_CHANGE` ([다 했어요] 뒤) | 다시 확인 시트 "작업 전 화면과 거의 같아요" |
| `status: MANUAL` + `assist.similar` | 직접 확인 단계. "AI가 보기에 완료 장면과 비슷해요" (85%) |
| `status: CHECK_ERROR` / `UNKNOWN` | 통과 아님. 계속 지켜보거나 [맞게 했어요] (직접 확인)로 넘겨요 |
| `guidance.target_region` | "여기" 상자. `null`이 4번 이어지면 "대상이 화면 안에 보이게 해 주세요" |

각 화면을 가짜 서버로 직접 띄워 보는 방법은 [mock/README.md §3](mock/README.md#3-figma-화면별로-보는-법)에 있어요.

### 3-7. 오류와 타임아웃

| 상황 | AI 서버 응답 | 앱·백엔드가 할 일 |
|---|---|---|
| AI 서버 꺼짐·주소 틀림 | 연결 실패 | 백엔드는 앱이 알아볼 수 있는 오류로 돌려주고, 앱은 "AI 서버에 연결하지 못했어요" + 다시 시도. 레슨 안내는 계속 보여 줘요 |
| 공용 서버 키 틀림 | `401 {code: ACCESS_KEY}` | 백엔드의 키 설정 확인 |
| 단계가 바뀐 뒤 도착한 판정 | `409 {stale: true}` | 조용히 무시 |
| 세션 없음 | `404` | AI 서버가 다시 켜졌다는 뜻(세션은 메모리에만 있어요). 레슨을 다시 시작 |
| GPU가 바쁨 | `status: CHECK_BUSY` 또는 `UNKNOWN` | 통과 아님. 잠시 뒤 다시 |
| 영상이 너무 큼 | `413` (한도 2 GB, 터널은 요청 하나에 약 500 MB) | 나눠 올리기로 다시, 또는 화질을 줄여 다시 |
| 필드 빠짐·형식 틀림·경로 오타 | `400`·`404` + `{"error": "image_base64 또는 demo_image 필요"}`처럼 **무엇이 틀렸는지** | 메시지를 보고 요청을 고쳐요 |

실패한 요청은 AI 서버 창에 `[12:25:02] 400 POST /api/sessions/s1/check — image_base64 디코딩 실패`처럼 한 줄씩 남아요. 백엔드도 AI 서버의 `error` 문구를 그대로 로그에 남기면 원인을 바로 찾을 수 있어요.

| 요청 | 보통 응답 시간 (진짜 서버) | 앱 타임아웃 권장 |
|---|---|---|
| `/check`, `/locate`, `/baseline` | 0.1~0.8 s | 15 s (자동 확인), 20 s ([다 했어요]) |
| `/ask` | 즉답 0.01 s · 근거 검색 + 생성 0.3~1.5 s | 45 s |
| `/recognize` | 0.6 s | 15 s |
| `/approve` | 약 5 s | 120 s |

### 3-8. 팀별 체크리스트

**프론트**
- [ ] 통과는 `confirmed === true`일 때만 띄워요. 확률이나 상태로 스스로 정하지 않아요.
- [ ] `/check`에 `meta.step_id`를 넣고, `409 stale`은 무시해요.
- [ ] 판정 요청은 한 번에 하나씩, 화면이 멈췄을 때만 보내요.
- [ ] `lesson_clip`이 `null`이면 `reference_before_url`·`reference_image_url` 사진 두 장으로 대신해요.
- [ ] 전수자에게 전달된 질문은 `GET /answers`로 4초쯤마다 확인해요.

**백엔드**
- [ ] `/api/*`는 요청·응답을 바꾸지 않고 중계해요. 영상 업로드와 Range 재생은 스트리밍으로 넘겨요.
- [ ] 공용 서버를 쓸 때는 AI 서버로 가는 **모든** 요청에 `X-Access-Key`를 붙여요. 앱에는 절대 보내지 않아요.
- [ ] 세션 시작, 전달된 질문, 업로드 작업은 중계하면서 누구 것인지 기록해요 ([API 가이드 §9](AI_API_GUIDE.md#9-백엔드가-맡으면-좋은-것-권장-연동-방식)).
- [ ] AI 서버 시각은 **초** 단위예요. 앱에 밀리초로 줄 거면 백엔드에서 바꿔요.

---

## 4. 기능별 알고리즘

### 4-1. 전수자 영상 → 레슨 초안

핵심 원칙은 **"단계 목록과 순서는 코드가 정하고, AI 모델은 문장만 쓴다"** 예요. 작은 모델이 단계를 지어내거나 빠뜨리는 것을 막기 위해서예요.

| 단계 | 하는 일 |
|---|---|
| 1. 음성 인식 | 한국어 말 → 문장 + 단어마다 시각 (faster-whisper) |
| 2. 관찰 | 말 한 문장 단위로 장면 4장과 말을 함께 보고 "무엇을 하는지" 기록 (Qwen3-VL-8B) |
| 3. 구조화 | 말을 행동/결과/정보로 나눠요. 행동 = 단계, 결과("녹색 불이 들어와요") = 앞 단계의 **완료 기준** |
| 4. 검증 | 정말 말한 내용인지, 기준이 '결과 상태'인지, 헷갈리는 말이 없는지 코드로 확인 |
| 5. 참고 장면 | 단계마다 **손이 없고 화면이 멈춘** 완료 장면을 골라요 (MediaPipe) |
| 6. 확인 방식 | 단계마다 AI 확인 / 직접 확인을 정해요 |
| 7. "여기"·인식 등록 | 작업 위치 상자, 장비 사진 등록 (Grounding DINO, DINOv2) |
| 8. 승인 전 자체 검사 | 작업 전 장면을 '완료'로 착각하는 단계는 직접 확인으로 내려요 |

AI가 만든 원본 초안은 지우지 않고, 전수자가 고친 기록도 남아요.

### 4-2. 완료 판정 — "이 단계 끝났나요?"

```text
사진 1장 ─▶ d1-2B가 선택지마다 확률을 내요 (완료 / 진행 중 / 아직 / 안 보임)
            ├ 완료가 1등이고 확률 ≥ 0.8   → 완료
            ├ 완료가 1등이지만 확률이 낮음  → 판단 보류 ("거의 됐어요")
            └ 그 밖                        → 아직
            ▼ 서버가 통과를 정해요 (앱은 결과만 받아요)
   자동 확인 : 최근 3번 중 완료가 2번 이상이어야 confirmed
   [다 했어요]: d1 + 작업 전 화면과 비교(DINOv2) + 작업 위치 영역 이중 확인
```

- [해볼게요]를 누른 순간의 수행자 화면을 '작업 전'으로 등록해서, 전수자와 장소·각도가 달라도 "바뀌었나"를 볼 수 있어요.
- 판정이 1.8초를 넘기면 실패로 끝내요. 늦은 답 때문에 수행자를 기다리게 하지 않아요.

### 4-3. "여기" 작업 위치 표시

전수자 완료 장면의 작업 위치 상자를 수행자 화면으로 옮겨요. 특징점 매칭(SIFT) → DINOv2 패치 대응 → 주변 특징점 → 물체 단위 찾기(Grounding DINO + DINOv2) 순서로 시도하고, **끝까지 확신이 없으면 그리지 않아요.**

### 4-4. 장비 인식

Grounding DINO로 장비를 찾고, 여러 각도로 등록한 사진(DINOv2)·색 분포와 비교해요. 1등과 2등이 비슷하면 `ambiguous`를 돌려주고 앱은 목록에서 고르게 해요.

### 4-5. 질문 답변

```text
질문 ─▶ ① 바로 답 (AI 모델 없이, 0.01초): "다음은 뭐예요?", "어떻게 해요?", 전수자가 답한 것과 같은 질문
     ─▶ ② 근거 찾기: 단계 안내, 전수자가 한 말, 승인된 설명서, 전수자 답변
     ─▶ ③ d1-2B가 "이 근거로 답할 수 있나" 판정
          ├ 예  → Qwen3.5-2B가 근거를 인용해 문장 작성
          └ 아니오 → 전수자에게 도움 요청
```

안전 질문(물이 새요, 연기, 감전 …)은 전수자 답이 근거로 없으면 **항상** 전수자에게 보내요.

---

## 5. 사용 모델

모두 무료(오픈 가중치)예요. 시간은 RTX 3050 8 GB 기준이에요.

| 역할 | 모델 | 속도 |
|---|---|---|
| 실시간 완료 판정, 질문 답할 수 있나 판정 | **d1-2B** | 0.16~0.2 s |
| 질문 답 작성 | **Qwen3.5-2B** | 0.3~0.9 s |
| 전수자 영상 분석 | **Qwen3-VL-8B** | 영상 길이의 약 2~5배 (실시간 모델과 GPU를 번갈아 써요) |
| 음성 인식 | faster-whisper medium (CPU) | 163초 영상 21초 |
| 물체·장비 찾기 | Grounding DINO tiny | 0.2 s |
| 이미지 비교 ("여기", 작업 전 대비 변화, 인식) | DINOv2 base / small | — |
| 손 찾기 | MediaPipe Hand Landmarker | — |

모델을 어떻게 비교해서 골랐는지: [server/docs/model_comparison.md](server/docs/model_comparison.md)

---

## 6. 현재 성능

네스프레소 커피 머신, 다이슨 드라이기, 삼성 버즈 충전, 삼성 프린터 조립으로 실제 모델을 돌려 잰 값이에요.

| 기능 | 무엇을 쟀나 | 결과 |
|---|---|---|
| 전수자 분석 | 단계 구조 정확도 (precision / recall) | **1.0** / 0.83~1.0 |
| 완료 판정 | 완료 직후 [다 했어요] → AI 통과 | **49/88 (56%)** |
| | 하지 않았는데 통과 | **0/68** |
| | 서버 판정 시간 | **0.18 s** (휴대폰 전체 간격 중앙값 약 1 s) |
| "여기" | 맞음 / 잘못 | **202 / 4** |
| 장비 인식 | 네스프레소 iPhone 104장 | **104/104**, 잘못 인식 0 |
| 질문 답변 | 지어낸 답 | **0** |
| | 답 없는 질문 → 전수자에게 | **24/24** |
| 통합 | 영상 4개 전체 흐름 (업로드 → 승인 → 레슨 → 질문 → 전수자 답) | **44/44** |

---

## 7. v1 → v2 → server, 이렇게 발전했어요

| | 풀려던 질문 | 결과 |
|---|---|---|
| v1 | 작업 영상에서 단계를 자동으로 뽑을 수 있을까? | Gemini가 단계와 근거 시각을 잘 뽑았지만, 로컬 8B는 시간 변화를 이해 못 했고 클라우드 판정은 47초나 걸렸어요 |
| v2 | 카메라 화면으로 단계 완료를 실시간으로, 믿을 만하게 확인할 수 있을까? | 상태 5가지·2초 제한·연속 확인 구조를 만들었지만, 자동 확인 단계가 12개 중 2개뿐이었어요 |
| server | 전수자 → 수행자 전체가 실제로 동작하게 | 영상 → 초안 자동 생성, '작업 전' 화면 비교로 AI 확인 13% → 56%, 물체 단위 "여기", 장비 인식, 근거 있는 질문 답, 팀 개발용 가짜·공용 서버 |

v1·v2에서 배워 지금 그대로 쓰는 원칙: **분석과 판정을 나눠요**(분석은 느려도 되는 강한 모델, 판정은 빠른 모델) · **AI가 실패해도 단계 안내는 계속돼요** · **AI 초안은 사람이 승인해야 공개돼요** · **확신할 때만 '확인됨'이라고 해요.**

라운드별 실험 기록: [server/docs/](server/docs/)

---

## 8. 테스트와 검증

| 무엇을 | 명령 (`ai/`에서) | 개수 |
|---|---|---|
| 가짜 서버 단위 테스트 | `mock\.venv\Scripts\python -m unittest mock/test_mock.py` | 18 |
| **Figma 화면 흐름 점검** (앱·백엔드 없이 가이드의 요청만으로) | `mock\.venv\Scripts\python mock/check_figma_flows.py` | 70 |
| AI 서버 단위 테스트 | `.\.venv\Scripts\python -m unittest discover -s server/tests` | 282 (원본 영상이 없는 PC에서는 13개를 건너뛰어요) |
| AI 서버 JS | `node --test server/tests/js/*.test.js` | 48 |

- `mock/.venv`는 `mock/run_mock`을 한 번 실행하면 생겨요 (macOS는 `mock/.venv/bin/python`).
- **Figma 화면 흐름 점검**은 가이드 §6·§7·§9의 화면 규칙대로 Figma 화면마다 필요한 값이 오는지 확인해요. "이 응답이면 이 화면" 기준표로 쓸 수 있어요.
- 진짜·가짜 서버의 응답 형식이 같은지는 AI 담당이 API를 바꿀 때마다 확인해요 ([mock/README.md §6](mock/README.md#6-검증하기), 결과: [mock/CONTRACT_REPORT.md](mock/CONTRACT_REPORT.md)).

---

## 9. AI가 지키는 안전 원칙

1. **잘못 통과를 가장 피해요.** 확신할 때만 '확인됨'이라고 해요. 아니면 사람이 [맞게 했어요]로 넘겨요.
2. **단계 이동은 사람이 해요.** AI에 오류가 나도 완료로 대신하지 않아요.
3. **확신하지 못하면 그리지 않아요.** "여기" 상자, 방향 화살표 모두요.
4. **근거 없는 답을 하지 않아요.** 근거를 인용하지 못하면 전수자에게 보내요. 안전 질문은 항상 전수자 근거가 있어야 답해요.
5. **늦은 답은 답이 아니에요.** 시간을 넘기면 실패로 끝내고, 레슨 안내는 AI 없이 계속돼요.
6. **AI 초안은 지우지 않아요.** 승인 전 레슨은 수행자에게 보이지 않아요.

---

## 10. 한계와 다음 할 일

| 한계 | 지금은 이렇게 해요 | 다음에 |
|---|---|---|
| 처음 보는 장비에서 범용 판정이 약해요 | 작업 전 대비 변화 + 작업 위치 이중 확인, 확신할 때만 통과 | 현장 사용 기록으로 단계 전용 판정기 |
| 전수자가 말하지 않은 기준("추출구 아래")이 빠져요 | 승인 전 검사·경고, 전수자가 기준을 꼭 확인 | 기준 보강 제안 |
| 같은 모델 장비 2대는 구분 못 해요 | 목록에서 고르기 | QR / NFC |
| GPU 하나로 분석과 실시간을 번갈아 써요 | 분석 중에는 판정이 `CHECK_BUSY`, 분석은 한 번에 하나씩 | 분석만 GPU 서버로 넘기기 (준비됨, [gpu_server.md](server/docs/gpu_server.md)) |
| 앱에 설명서 승인 화면이 없어요 | 서버 준비 스크립트가 설명서 제안을 승인해 둬요 | 전수자 화면에 추가 |

---

## 11. 문서 지도

| 문서 | 내용 |
|---|---|
| [AI_API_GUIDE.md](AI_API_GUIDE.md) | AI 서버 요청·응답·화면 규칙·권장 연동 방식 전체 (프론트·백엔드 필독) |
| [mock/README.md](mock/README.md) | 가짜 AI 서버 실행, 시나리오, **Figma 화면별로 보는 법** |
| [server/README.md](server/README.md) | 진짜 AI 서버 코드 구조, 실행 옵션, 처음 준비하기 (AI 담당) |
| [server/docs/backend_contract.md](server/docs/backend_contract.md) | AI ↔ 백엔드·앱 계약, 관리용 API 전체 |
| [server/docs/filming_guide.md](server/docs/filming_guide.md) | 전수자 촬영 가이드 |
| [server/docs/gpu_server.md](server/docs/gpu_server.md) | 업로드·분석 시간 측정, GPU 서버 연결 (AI 담당) |
