# What-Next AI API 가이드 (프론트·백엔드 팀용)

> **이 문서는** AI 파트가 무엇을 받고 무엇을 돌려주는지 처음 보는 사람도 이해하도록 정리한 것이다.
> 예시 응답은 모두 **진짜 AI 서버(GPU 모델)** 가 실제로 돌려준 값이다 (2026-11-18, 길이만 줄임).
> GPU 없이 시험할 가짜 AI 서버 실행법은 [mock/README.md](mock/README.md), AI 내부 설계는 [server/docs/backend_contract.md](server/docs/backend_contract.md)에 있다.
> 이 문서의 화면 규칙대로 응답이 오는지는 `mock/check_figma_flows.py`가 Figma 화면 70개로 자동 확인한다. 동작하는 참고 화면은 가짜 서버를 켜고 브라우저로 `http://127.0.0.1:8800/`을 열면 된다.
> **앱·백엔드의 화면과 API는 프론트·백엔드 팀이 설계한다.** 이 문서는 AI 서버가 받는 것과 돌려주는 것, 그리고 연동할 때 권장하는 구조를 설명한다.

## 0. 먼저 이것만 기억하자 (요약)

1. **권장 구조: 앱은 백엔드 주소 하나만 부르고, 백엔드가 AI 서버로 중계한다.**
   - 이 문서의 경로(`/api/...`)는 모두 **AI 서버 경로**다.
   - 백엔드가 `/api/*`를 그대로 넘기면, 앱은 `백엔드주소 + /api/...`로 부르면 된다. 백엔드 자체 API(사용자·북마크 등)의 경로는 백엔드 팀이 정한다.
2. **판정은 AI 서버가 한다. 앱은 그리기만 한다.**
   - 통과 화면은 `confirmed: true`일 때만 띄운다.
   - 잘못된 행동 안내(`hint`)와 AI 참고 의견(`assist`)은 받은 문구를 그대로 보여 준다.
   - 앱이 확률이나 상태를 보고 스스로 통과를 정하지 않는다.
3. **AI 서버는 사람이 누구인지 모른다.**
   - 사용자, 역할, 북마크, 저장한 답변, 보낸 요청 목록, 내 작업 목록, 레슨 기록은 백엔드가 맡는다 (§9).
   - AI 서버는 Skill, 세션, 질문 요청(request), 분석 작업(job)만 안다.
4. **이미지는 JPEG를 base64로 보낸다.** 긴 변은 960px 정도다. 앞에 `data:image/jpeg;base64,`가 붙어도 된다.
5. **"여기" 상자 좌표는 0~1 비율이다.** 보낸 사진 기준이고, 왼쪽 위가 (0,0)이다.

---

## 1. 전체 그림

### 1-1. 서비스 흐름

```text
[전수자]  작업 영상 촬영 → POST /api/expert/videos (업로드)
                                │  AI 서버가 분석 (진짜: 영상 길이의 약 2~5배, 가짜: 20초)
                                │  음성 인식 → Step 나누기 → 완료 기준 → 참고 장면 → 자동 확인 방식 → "여기" 영역
                                ▼
          초안(draft) 검토 화면  GET /review → 고치기 POST /edits → 승인 POST /approve
                                ▼
[수행자]  장비 고르기(카메라 인식 POST /api/recognize 또는 목록 GET /api/skills)
          → 레슨 시작 POST /api/sessions
          → Step마다:  배우기(시연 영상) → 해보기(카메라) → 통과 → 다음 Step
                       해보기 동안: /check (판정), /locate ("여기"), [다 했어요] = /check(user_claim)
          → 막히면 질문 POST /ask → AI가 답하거나, 모르면 전수자에게 자동 전달
                                ▼
[전수자]  받은 도움 요청 GET /api/expert/requests → 답변 POST /answer
                                ▼
[수행자]  답 도착 (GET /answers) · 다음부터 같은 질문은 AI가 전수자 답으로 바로 답한다
```

### 1-2. 서버 구성과 누가 무엇을 부르는가

```text
앱 ──▶ 백엔드 ──▶ AI 서버 :8800 (진짜 또는 가짜)
       백엔드 자체 API  사용자·북마크·기록 (백엔드 팀 설계)
       /api/*           AI 서버로 중계 (요청·응답은 바꾸지 않는 것을 권장. 몇 개는 기록을 남기면 좋다 → §9)
```

| 부르는 쪽 | 부르는 것 |
|---|---|
| 앱 | 백엔드 자체 API + 중계된 AI 경로 `/api/*` (이 문서 §5~§8) |
| 백엔드 | AI 서버 `/api/*` (중계). 필요하면 직접: `GET /api/skills`(연결 확인·제목), `GET /api/expert/skills`, `GET /api/expert/jobs/{id}`, `GET /api/expert/requests/all` |
| 앱의 영상·이미지 | 응답에 들어 있는 미디어 URL (`/api/skills/.../clip/...mp4`, `.../reference.jpg`). 앞에 주소를 붙여 쓴다 |

---

## 2. 기본 약속

| 항목 | 약속 |
|---|---|
| 형식 | 요청·응답 모두 JSON (`Content-Type: application/json`). 예외: 영상 업로드(본문 = 영상 bytes), 미디어(jpg·mp4) |
| 응답 종류 표시 | 큰 응답에는 `contract` 필드가 있다. 예: `step_check_result/1`, `target_locate/1`, `qa_answer/1`, `skill_recognition/1`. 뒤의 숫자가 바뀌면 형식이 바뀐 것이다 |
| 이미지 | JPEG base64 문자열. `image_base64` 필드. 긴 변 960px, 품질 0.8 정도면 충분하다 (요청 본문 최대 25 MB) |
| 좌표 | `x, y, width, height`는 0~1 비율. 보낸 사진 기준, 왼쪽 위 원점 (`coordinate_space: IMAGE_NORMALIZED`) |
| 시간 | `*_ms` = 밀리초. `created_at`·`answered_at`·`checked_at` = AI 서버의 **초 단위** Unix 시각 (앱에 밀리초로 넘기려면 백엔드에서 바꾼다). 영상 위치 `start`·`end`·`t` = 초 |
| ID | `skill_id`는 영문 소문자·숫자·`_` 2~41자. `session_id`는 `s5`처럼 AI 서버가 만든다. `request_id`는 `q-…`, `job_id`는 `j-…` |
| 사용자 | AI 서버에는 사용자 개념이 없다. 누가 무엇을 했는지는 백엔드가 기록한다 (§9) |
| 접속 키 | 팀 공용 진짜 AI 서버는 `X-Access-Key` 헤더가 필요하다. **백엔드만** 붙인다. 앱 코드·설정에는 넣지 않는다 |

### 2-1. 오류 형식

오류는 HTTP 상태 코드와 `{"error": "사람이 읽는 설명"}`으로 온다.

| 코드 | 언제 | 앱·백엔드가 할 일 |
|---|---|---|
| 400 | 필수 값이 없다 (예: `image_base64 또는 demo_image 필요`), skill_id 형식이 틀렸다, 승인 조건이 안 맞는다 | 요청을 고친다. 승인 400은 `error` 문구를 그대로 보여 준다 |
| 401 | (공용 서버) 접속 키가 틀리다 `{"code": "ACCESS_KEY"}` | 백엔드의 키 설정을 확인한다. 앱 사용자에게는 'AI 서버 연결 실패'로 보여 주면 된다 |
| 404 | 없는 Skill·세션·요청·미디어 (예: `session 없음: nope`) | 세션 404는 **AI 서버가 다시 켜졌다**는 뜻이다(세션은 메모리에만 있다). 레슨을 다시 시작하게 한다 |
| 409 | Step이 바뀐 뒤에 도착한 판정 `{"stale": true}`, 이미 있는 skill_id, 실패하지 않은 job 다시 하기 | `stale`은 **조용히 무시**한다(사용자가 이미 다음 Step으로 갔다) |
| 413 | 영상이 너무 크다 (서버 한도 2 GB, 조각 하나 100 MB) | "영상이 너무 커요"로 안내한다. 터널을 거칠 때 400 MB가 넘을 수 있으면 §8-1-1 나눠 올리기 |
| 503 | 그 기능을 쓸 수 없다 (예: 장비 인식기 없음) | 그 기능만 끄고 목록에서 고르게 한다 |
| (연결 실패) | AI 서버가 꺼졌거나 주소가 틀렸다 | 백엔드는 앱이 알아볼 수 있는 오류(예: `502`)로 돌려준다. 앱은 "AI 서버에 연결하지 못했어요" + 다시 시도 |

### 2-2. 권장 타임아웃 (앱이 기다릴 시간)

| 요청 | 보통 응답 시간 (진짜) | 타임아웃 권장 |
|---|---|---|
| `/check`, `/locate`, `/baseline` | 0.1~0.8 s | 15 s (자동 확인), 20 s ([다 했어요]) |
| `/ask` | 즉답 0.01 s · 근거 검색 + 생성 0.3~1.5 s | 45 s |
| `/recognize` | 0.6 s | 15 s |
| `/approve` | 5 s (승인 전 자체 검사를 돈다) | 120 s |
| 나머지 | 0.01 s 안팎 | 15 s |

### 2-3. 휴대폰 앱에서 알아 둘 것

AI 서버는 평범한 HTTP + JSON 서버라서 **개발 도구와 상관없이** 같은 방식으로 부른다. Android Studio(Kotlin·OkHttp·Retrofit), Xcode(Swift·URLSession), Flutter(`http`·Dio), React Native·Expo 모두 같다.
길이를 미리 안 알리는 본문(chunked), `HEAD`, `Expect: 100-continue`, 연결 재사용, ExoPlayer·AVPlayer의 Range 요청도 모두 지원한다(시험 완료).

| 항목 | 내용 |
|---|---|
| 개발 도구별 메모 | 이미지는 JPEG → base64 문자열로 JSON에 넣는다(Android `Base64.NO_WRAP`, iOS `base64EncodedString()`). JSON 응답은 UTF-8 한글이다. 요청 본문은 `Content-Length`로 보내도, 길이를 모르는 스트리밍(chunked)으로 보내도 된다 |
| 카메라 사진 | JPEG, 긴 변 960px 정도, 품질 0.8이면 충분하다. 회전 정보(EXIF)는 서버가 알아서 세운다. iPhone `expo-camera`는 미리보기에 보이는 영역대로 잘린 사진을 준다. "여기" 좌표는 **보낸 사진 기준**이므로 미리보기에 그릴 때만 §5-6 '좌표 옮기기'를 쓴다 |
| 보내는 때 | 화면이 멈췄을 때만, 판정은 한 번에 하나씩 (§4). 휴대폰은 사진 찍기·전송에 0.3~1초가 걸리므로 응답을 기다리는 동안 다음 사진을 찍어 두면 빠르다 |
| 시연 영상 | `lesson_clip.url`의 mp4를 플레이어(Android ExoPlayer·Media3, iOS AVPlayer, `expo-video` 등)로 바로 재생한다. 서버가 Range(부분 요청, 206)와 `HEAD`를 지원한다 |
| 영상 업로드 | 400 MB를 넘을 수 있으면 **나눠 올리기**(§8-1-1, 50 MB 조각). 파일을 메모리에 다 읽지 말고 **파일(또는 조각) bytes를 본문 그대로** 보낸다 (OkHttp `File.asRequestBody()`, URLSession `uploadTask(fromFile:)`, Flutter 스트림 업로드, `expo-file-system` `BINARY_CONTENT`). 제목·장비 이름의 공백은 `%20`과 `+` 둘 다 된다. §8-1 |
| 개발 중 주소 | 실제 휴대폰은 `127.0.0.1`로 PC에 닿지 않는다. 가짜 서버를 `--host 0.0.0.0`으로 켜고 `http://<PC IP>:8800`을 쓴다 (같은 Wi-Fi, PC 방화벽 허용). **Android 에뮬레이터는 `http://10.0.2.2:8800`**, iOS 시뮬레이터는 `http://127.0.0.1:8800`이다. 보통은 백엔드 주소만 앱에 넣는다 |
| http와 https | iOS·Android 앱은 기본으로 `http://`를 막는다 (Expo Go 개발 중에는 예외). 개발 중 `http://`로 가짜 서버·백엔드에 붙으려면 Android는 `usesCleartextTraffic`(또는 network security config), iOS는 ATS 예외를 개발용으로만 켠다. **배포용**은 백엔드를 `https://`로 둔다 (팀 공용 AI 서버 터널은 원래 `https://`) |
| 접속 키 | 공용 서버 키는 백엔드에만 둔다. 앱 번들에 넣으면 누구나 꺼내 볼 수 있다 |

---

## 3. 용어 사전

| 용어 | 뜻 |
|---|---|
| **Skill** | 작업 하나 (예: "버즈 충전"). 전수자 영상 하나에서 만들어진다. `status`: `draft`(검토 대기) → `approved`(승인, 수행자에게 보임) |
| **Step** | Skill 안의 단계 (`s01`, `s02` …). 안내 문구·완료 기준·참고 장면·시연 구간을 가진다 |
| **capability** | 이 Step을 어떻게 확인하는가 (아래 표) |
| **세션(session)** | 수행자 한 명이 한 Skill을 하는 동안의 상태. **지금 어느 Step인지는 AI 서버의 세션이 기억한다.** AI 서버 메모리에만 있다 |
| **view** | 세션의 지금 화면 데이터 (현재 Step 전체 정보). 세션을 만들거나 이동할 때마다 받는다 |
| **check (판정)** | 카메라 사진을 보내 "이 Step이 완료됐나"를 묻는 것 |
| **confirmed** | 서버가 내린 **통과 확정**. 앱은 이것만 보고 통과 화면을 띄운다 |
| **hint** | 잘못된 행동 안내 (예: `NO_CHANGE` = 작업 전 화면과 거의 같아요) |
| **assist** | 직접 확인 Step에서 AI가 주는 참고 의견 ("완료 장면과 비슷해 보여요"). 통과는 사람이 한다 |
| **target_region ("여기")** | 이 Step의 작업 위치 상자. 카메라 화면 위에 그린다 |
| **lesson_clip** | 이 Step의 전수자 시연 영상 구간 (최대 20초 mp4) |
| **request (도움 요청)** | AI가 답하지 못해(또는 수행자가 원해서) 전수자에게 간 질문. `open` → `answered` |
| **QnA** | 전수자 답변이 쌓인 지식. 다음 질문부터 AI가 근거로 쓴다 |
| **job** | 전수자 영상 분석 작업. `queued` → `running` → `done` / `failed` |

### 3-1. capability (Step 확인 방식) 4가지

| capability | 뜻 | 해보기 화면 | 통과 방법 |
|---|---|---|---|
| `AUTO_VERIFY` | 전용 판정기로 자동 확인 | 자동 확인 + [다 했어요] | `confirmed` |
| `AI_ASSIST` | 범용 AI 확인. 확신할 때만 '확인됨' | 자동 확인 + [다 했어요] | `confirmed`. 아니면 [맞게 했어요] (직접 확인) |
| `ASSISTED_MANUAL` | 사람이 확인한다. 참고 장면이 있으면 AI가 참고 의견을 준다 | 카메라 + [다 했어요] | 사람이 `manual_confirm` |
| `MANUAL_ONLY` | 사람이 확인한다 (참고 장면도 없음) | [다 했어요] | 사람이 `manual_confirm` |

앱이 판단에 쓰는 필드는 아래 세 개다.
- `step.visual_check.available`: `true`면 AI 판정 Step(위의 앞 두 개)이다.
- `step.capability === "ASSISTED_MANUAL"` 이고 `reference_image_url`이 있으면 AI 참고 의견을 받을 수 있다.
- `step.check_input`: `"frame"`(사진 1장) 또는 `"window"`(몇 초 동안의 사진 여러 장, 기다리는 Step).

---

## 4. 수행자 레슨: 한 Step이 도는 순서

```text
앱                                         AI 서버
 │ [배우기] lesson_clip 재생 · 완료 기준 표시
 │ [해볼게요] ─ POST /events {action: lesson_try}           (기록만)
 │ 카메라 첫 장 ─ POST /baseline ───────────────▶ 이 수행자 시점의 '작업 전' 화면 등록
 │ 반복 (사진 찍기 0.3~0.8 s마다):
 │   화면이 멈췄나? (연속 두 장이 비슷)
 │     예 → 0.5 s마다  POST /check  {meta.trigger_reason: "stream"} ─▶ status·confirmed·evidence
 │          0.9 s마다  POST /locate (target.locatable일 때) ───▶ target_region ("여기")
 │     confirmed == true → 통과 시트 → [다음 단계] POST /next
 │ [다 했어요] ─ POST /check {meta.trigger_reason: "user_claim"} ─▶ confirmed?
 │     true  → 통과 시트
 │     false → 다시 확인 시트 (hint 문구 / 내 화면 vs 전수자 완료 장면)
 │              [맞게 했어요] → POST /manual_confirm → 통과(직접 확인)
 │ [질문] ─ POST /ask  (언제든)
```

꼭 지킬 것은 다음과 같다.
- **`meta.step_id`를 항상 보낸다.**
  - 사진을 찍은 순간의 Step이다.
  - 그 사이 사용자가 Step을 옮겼으면 서버가 `409 stale`로 결과를 버린다. 앱은 무시하면 된다.
- **화면이 움직이는 동안은 보내지 않는다.** 흔들린 사진은 판정이 나쁘고 GPU만 쓴다. 멈췄을 때만 보낸다.
- **판정 요청은 한 번에 하나만 보낸다.** 앞 요청의 응답이 오기 전에 다음을 보내지 않는다. GPU가 하나라 겹치면 `CHECK_BUSY`가 온다.
- `/baseline`은 `AI_ASSIST` Step과 참고 장면이 있는 `ASSISTED_MANUAL` Step에서 보낸다. 다른 Step에서 보내도 `baseline: false`가 올 뿐 문제는 없다.

---

## 5. 수행자 API

> 경로는 AI 서버 기준이다. 백엔드가 중계하면 앱은 `백엔드주소 + 경로`로 부른다.

### 5-1. Skill 목록 `GET /api/skills`

승인된 Skill만 준다. 장비 목록 화면에 쓴다.

```json
[
 {
  "skill_id": "buds_auto",
  "title": "Samsung Buds Charging Procedure",
  "status": "approved",
  "n_steps": 5,
  "equipment": "earbuds case",
  "steps": [
   {"step_id": "s01", "order": 1, "title": "케이스를 열어주세요.", "check_availability": "CHECK_AVAILABLE", "capability": "AI_ASSIST"},
   {"step_id": "s02", "order": 2, "title": "이어폰을 케이스에 각각 알맞게 꽂아주세요.", "check_availability": "CHECK_AVAILABLE", "capability": "AI_ASSIST"}
  ],
  "coverage": {"n_steps": 5, "counts": {"AUTO_VERIFY": 0, "AI_ASSIST": 5, "ASSISTED_MANUAL": 0, "MANUAL_ONLY": 0},
               "ai_check_coverage": 1.0, "target_guidance_coverage": 0.8}
 }
]
```

| 필드 | 뜻 |
|---|---|
| `equipment` | 장비 이름. 영어일 수 있다 (분석 데이터 그대로) |
| `status` | 보통 `approved`. 예전 방식 Skill은 `approved_prototype`이다 (진짜 서버에만 1개 있음) |
| `coverage.ai_check_coverage` | AI가 확인할 수 있는 Step 비율. 레슨 소개 화면의 "AI 확인 n단계"에 쓸 수 있다 |

`GET /api/skills/{skill_id}`는 같은 모양으로 하나를 준다(레슨 소개 화면). `GET /api/skills/{skill_id}/steps/{step_id}`는 Step 하나의 상세를 준다.

### 5-2. 장비 인식 `POST /api/recognize`

카메라로 장비를 비춰 어떤 Skill인지 찾는다. 앱은 1초쯤마다 보내고, `recognized: true`가 오면 멈춘다.

요청은 이렇게 보낸다.
```json
{"image_base64": "data:image/jpeg;base64,/9j/4AAQ..."}
```
응답 예시:
```json
{
 "contract": "skill_recognition/1",
 "recognized": true,
 "ambiguous": false,
 "skill_id": "buds_auto",
 "title": "Samsung Buds Charging Procedure",
 "candidates": [
  {"skill_id": "buds_auto", "title": "Samsung Buds Charging Procedure", "label": "earbuds case",
   "detector_score": 0.372, "similarity": 1.0, "box": [1, 144, 360, 349]},
  {"skill_id": "nespresso_auto", "title": "Nespresso 캡슐 머신 사용 매뉴얼", "label": "coffee machine",
   "detector_score": 0.0, "similarity": 0.0, "box": null}
 ],
 "image_size": [360, 640],
 "latency_ms": 624.3
}
```

| 경우 | 화면 |
|---|---|
| `recognized: true` | "○○을 찾았어요" → 그 Skill로 |
| `ambiguous: true` | 비슷한 후보가 여럿이다 → `candidates` 위 2~3개를 보여 주고 고르게 한다 |
| 둘 다 false | "찾는 중이에요… 장비 전체가 보이게 해 주세요". 몇 번 실패하면 목록에서 고르게 한다 |
| 503 | 인식기를 쓸 수 없다 → 목록에서 고르게 한다 |

`box`는 픽셀 좌표(`image_size` 기준)다. 화면에 그리지 않아도 된다.

### 5-3. 레슨 시작·이동 — 세션과 view

| 요청 | 설명 |
|---|---|
| `POST /api/sessions` `{"skill_id"}` | 레슨 시작. 첫 Step의 view를 준다. 중간 Step부터 이어 하려면(북마크) 그 Step까지 `/next`를 부른다 |
| `GET /api/sessions/{sid}` | 지금 view |
| `POST /api/sessions/{sid}/next` · `/previous` | 다음·이전 Step. **AI 판정과 무관하게 사용자가 옮긴다** |

모두 같은 **view**를 돌려준다.

```json
{
 "session_id": "s5",
 "skill_id": "buds_auto",
 "skill_title": "Samsung Buds Charging Procedure",
 "step_index": 0, "n_steps": 5, "is_first": true, "is_last": false,
 "step": {
  "step_id": "s01", "order": 1,
  "instruction": "케이스를 열어주세요.",
  "completion_criteria": ["케이스 뚜껑이 열려 있다."],
  "cautions": [],
  "expert_tip": null,
  "expert_speech": "먼저 삼성 버즈 이어폰의 케이스를 보신 마와 같이 열어주고",
  "manual_notes": [],
  "visual_check": {"availability": "CHECK_AVAILABLE", "available": true, "verification_spec_id": "buds_auto.s01.criteria_choice.auto1"},
  "capability": "AI_ASSIST",
  "check_input": "frame",
  "window": null,
  "manual_allowed": true,
  "target": {"source": "REFERENCE_MATCH", "label": "earbuds case", "locatable": true},
  "reference_image_url": "/api/skills/buds_auto/steps/s01/reference.jpg",
  "reference_before_url": "/api/skills/buds_auto/steps/s01/before.jpg",
  "lesson_clip": {"start": 11.0, "end": 22.1, "url": "/api/skills/buds_auto/clip/11.0-22.1.mp4"}
 },
 "last_check_result": null,
 "manual_confirmed": false
}
```

| `step` 필드 | 화면에서 |
|---|---|
| `instruction` | 큰 안내 문구 |
| `completion_criteria[]` | "이렇게 되면 완료" |
| `cautions[] {text, correction, severity, origin}` | 주의. `origin: "manual"`이면 "주의 · 설명서"로 표시 |
| `expert_tip`, `expert_speech` | 전수자 팁, 전수자가 실제로 한 말 (없으면 null) |
| `manual_notes[] {text, label}` | 전수자가 승인한 설명서 내용 |
| `lesson_clip {start, end, url}` | 배우기 화면 시연 영상. **없으면 null** → `reference_before_url`·`reference_image_url` 두 장(전/후 사진)으로 대신 |
| `reference_image_url` | 전수자 **완료** 장면 사진 (다시 확인 시트의 '전수자 완료 장면') |
| `reference_before_url` | 전수자 시점 **시작 전** 장면 (없으면 null) |
| `visual_check.available` | AI 판정 Step인가 (§3-1) |
| `check_input`, `window {seconds, fps}` | `window`면 사진 여러 장을 묶어 보낸다 (§5-5) |
| `target.locatable` | `true`면 `/locate`로 "여기" 상자를 받을 수 있다 |
| `manual_allowed` | [맞게 했어요] (직접 확인) 버튼을 보여도 되는가 |

다른 view 필드는 이렇다. `is_last`면 마지막 Step이다. `manual_confirmed`는 이 Step을 직접 확인했는가다. `last_check_result`는 마지막 판정 결과다.

### 5-4. 작업 전 화면 등록 `POST /api/sessions/{sid}/baseline`

[해볼게요] 직후 카메라 첫 장을 보낸다. 이 수행자 시점의 '작업 전' 화면이 되어, 이후 판정과 "작업 전과 같아요" 안내의 기준이 된다.

```json
요청 {"image_base64": "data:image/jpeg;base64,..."}
응답 {"step_id": "s01", "baseline": true, "reason": null}
```
`baseline: false`면 이 Step은 등록이 필요 없다는 뜻이다(`reason`에 이유). 앱은 그냥 계속한다.

### 5-5. 판정 `POST /api/sessions/{sid}/check` ★ 가장 중요

요청:
```json
{
 "image_base64": "data:image/jpeg;base64,...",
 "meta": {"step_id": "s01", "check_mode": "LESSON_AUTO", "trigger_reason": "stream",
          "client_ts": 1795009041663, "frame_age_ms": 120, "capture_ms": 380}
}
```

| meta | 값 |
|---|---|
| `step_id` | **필수에 가깝다.** 사진을 찍은 순간의 Step |
| `trigger_reason` | `"stream"` = 자동 확인(화면이 멈췄을 때) · `"user_claim"` = [다 했어요] |
| `check_mode` | `"LESSON_AUTO"`(stream) · `"LESSON_CLAIM"`(user_claim). 기록용 |
| `client_ts`, `frame_age_ms`, `capture_ms`, `frame_w`, `frame_h` | 선택. 실기기 속도 기록용 (판정과 무관) |

**시간 상태 Step**(`step.check_input == "window"`)은 `image_base64` 대신 `"frames": [base64 4~40장]`을 보낸다. 최근 몇 초를 시간 순으로, 초당 4장(`window.seconds × 4`)이다.
(지금 시연 레슨 4개에는 이런 Step이 없다. 전수자 영상으로 기준을 자동으로 맞추지 못한 Step은 직접 확인으로 바뀐다. 새 영상에서 생길 수 있으니 구현은 해 두되 우선순위는 낮다.)

#### 응답: `step_check_result/1`

예시 ① 자동 확인, 완료지만 아직 확정 전 (연속 1번째):
```json
{
 "contract": "step_check_result/1",
 "session_id": "s5", "skill_id": "buds_auto", "step_id": "s01", "check_id": "s5-c4",
 "capability": "AI_ASSIST",
 "status": "COMPLETE",
 "confirmed": false,
 "evidence": {"rule": "complete_choice", "choice": "complete", "choice_probability": 0.962,
              "selfcal": {"rule": "selfcal_reference", "change_from_start": 0.257}},
 "ui": {"state": "COMPLETE", "tone": "success", "title": "✓ 현재 상태가 완료 기준과 일치합니다."},
 "latency_ms": 215.0, "within_deadline": true
}
```

예시 ② [다 했어요] → 통과 확정:
```json
{"status": "COMPLETE", "confirmed": true, "evidence": {"rule": "complete_choice", "choice": "complete"}, "ui": {"state": "COMPLETE"}}
```

예시 ③ [다 했어요]를 아무것도 안 하고 누름 → 잘못된 행동 안내:
```json
{
 "status": "INCOMPLETE",
 "confirmed": false,
 "evidence": {"rule": "incomplete_choice", "choice": "incomplete", "choice_probability": 0.945,
              "selfcal": {"rule": "selfcal_no_change", "change_from_start": 0.0}},
 "hint": {"code": "NO_CHANGE", "message": "작업 전 화면과 거의 같아요. 전수자 시연을 다시 보고 해 볼까요?"},
 "ui": {"state": "NOT_CONFIRMED", "title": "AI가 완료 상태를 확신하지 못했습니다.", "actions": ["recheck", "manual_confirm", "next"]}
}
```

예시 ④ 직접 확인 Step (ASSISTED_MANUAL), AI 참고 의견:
```json
{
 "status": "MANUAL",
 "check_available": false,
 "assist": {"similar": true, "rule": "selfcal_reference", "message": "AI가 보기에 전수자 완료 장면과 비슷해요. 맞으면 [다 했어요]를 눌러 주세요."},
 "ui": {"state": "MANUAL", "title": "이 단계는 자동 상태 확인을 지원하지 않습니다."}
}
```
(`similar: false`면 `message: null`)

| 필드 | 뜻 |
|---|---|
| `status` | `COMPLETE` 완료 · `INCOMPLETE` 아직 · `UNKNOWN` 판단 불가 · `MANUAL` 직접 확인 Step · `CHECK_ERROR` 오류 |
| **`confirmed`** | **통과 확정. `true`일 때만 통과 화면.** 자동 확인은 최근 3번(6초) 중 완료 2번 이상, [다 했어요]는 그 한 장이 완료면 `true` |
| `hint {code, message}` | 잘못된 행동 안내 (있을 때만). 지금은 `NO_CHANGE` 하나 |
| `assist {similar, message}` | 직접 확인 Step의 AI 참고 의견 (있을 때만) |
| `evidence.rule` | 판정 규칙 이름. 상태 막대에 쓴다 (§6) |
| `evidence.choice` | AI 1순위 선택: `complete` · `in_progress` · `incomplete` · `not_visible` |
| `evidence.selfcal.rule` | `selfcal_no_change`(작업 전과 같음) 등 (§6) |
| `ui {state, tone, title, message, actions}` | 서버가 제안하는 상태 문구. 앱은 자체 문구를 써도 된다 |
| `latency_ms`, `within_deadline` | 서버 처리 시간, 2초 안이었는가 |

> `evidence` 안의 나머지 값(`choice_probability`, `timing_ms`, `selfcal`의 숫자들)은 진단용이다. 화면 결정에 쓰지 않는다.

### 5-6. "여기" 작업 위치 `POST /api/sessions/{sid}/locate`

`step.target.locatable == true`인 Step에서, 화면이 멈췄을 때 0.9초마다 보낸다.

```json
요청 {"image_base64": "data:image/jpeg;base64,...", "meta": {"step_id": "s01"}}
```
응답:
```json
{
 "contract": "target_locate/1",
 "step_id": "s01",
 "status": "TARGET_ONLY",
 "guidance": {
  "coordinate_space": "IMAGE_NORMALIZED", "origin": "top_left",
  "frame": {"width": 504, "height": 896},
  "kind": "TARGET_REGION",
  "target_region": {"type": "BOX", "x": 0.527, "y": 0.453, "width": 0.223, "height": 0.174,
                    "label": "earbuds case", "basis": {"source": "REFERENCE_MATCH", "method": "sift_homography"}},
  "hint": "LOOK_AT_TARGET",
  "message": "표시된 영역에서 earbuds case을 확인하세요."
 },
 "match": {"method": "sift_homography", "inliers": 187, "on_target": 39},
 "latency_ms": 59.6
}
```

| 값 | 화면 |
|---|---|
| `guidance.target_region` 있음 | 상자를 그린다. 좌표는 **보낸 사진 기준 0~1 비율**이다. 카메라 미리보기가 화면을 꽉 채우도록(cover) 잘려 보이면, 잘린 만큼 옮겨서 그린다 (아래 '좌표 옮기기') |
| `target_region: null` | 그리지 않는다. 연속 4번 못 찾으면 "대상이 화면에 보이게 해 주세요" |
| `match.method` | `sift_homography`·`sift_local`·`object_match`면 바로 그린다. `dino_patch`면 **두 번 연속 비슷한 자리**일 때만 그린다 (덜 정확한 방법) |
| `status: "LOCATE_ERROR"` | 상자만 못 그린다. 판정은 계속된다 |

> 상자는 사진을 찍은 순간의 위치다. 응답이 오는 사이 카메라가 움직이면 어긋나므로, 앱은 화면 이동만큼 상자를 옮긴다.
> 화면 이동 추정과 '화면이 멈췄는지' 판단의 참고 구현: [`server/whatnext/static/motion_estimator.js`](server/whatnext/static/motion_estimator.js) (의존성 없는 JS, 웹 시험 화면이 실제로 쓰는 코드).

**좌표 옮기기 (사진 → 미리보기 화면)**: 사진 크기 `W×H`, 미리보기 크기 `w×h`일 때 `s = max(w/W, h/H)`, `ox = (w − W·s)/2`, `oy = (h − H·s)/2`이다. 상자 `(x, y, width, height)`(0~1)는 미리보기에서 `left = x·W·s + ox`, `top = y·H·s + oy`, `width·W·s`, `height·H·s`로 그린다.

### 5-7. 직접 확인 `POST /api/sessions/{sid}/manual_confirm`

[맞게 했어요] / [네, 같아요]를 누른 순간에 보낸다. 본문은 `{}`이다(예시 수집이 켜진 서버에서만 `image_base64`를 함께 보낸다).
응답은 view이고 `"manual_confirmed": true`가 붙는다. 이후 앱은 통과 시트(직접 확인)를 띄운다.

### 5-8. 사용자 행동 기록 `POST /api/sessions/{sid}/events`

판정과 무관한 실험 로그다. 실패해도 무시한다.
```json
요청 {"type": "user_action", "client_ts": 1795009041663, "action": "lesson_try", "step_id": "s01"}
응답 {"recorded": 1}
```
앱이 보내는 `action`은 `lesson_try`([해볼게요]), `lesson_back_to_learn`, `lesson_claim`([다 했어요]), `lesson_retry`([다시 해볼게요]), `lesson_pass`(+ `kind: ai|self`, `rule`), `lesson_quit`다.

### 5-9. 미디어

| URL (view·답변 안에 들어 있음) | 내용 |
|---|---|
| `/api/skills/{id}/steps/{step}/reference.jpg` | 전수자 완료 장면 |
| `/api/skills/{id}/steps/{step}/before.jpg` | 전수자 시작 전 장면 |
| `/api/skills/{id}/clip/{start}-{end}.mp4` | 전수자 시연 구간 (최대 20초, 480p, 음성 포함). **Range 요청 지원(206)** — iPhone 재생 조건 |
| `/api/expert/skills/{id}/steps/{step}/reference.jpg` | 초안(승인 전)의 참고 장면 (전수자 검토 화면) |

URL은 `/api/...`로 시작하는 상대 경로다. 앱은 앞에 (백엔드) 주소를 붙인다.

---

## 6. 판정 결과를 화면으로 바꾸는 규칙

> Figma 화면 기준 규칙이다. AI 서버의 웹 시험 화면(`server/whatnext/static/learn.html`)도 같은 규칙을 쓴다. 규칙을 바꾸려면 AI 담당과 먼저 이야기한다.

### 6-1. 상태 알약과 '완료까지' 막대 (자동 확인 결과마다)

위에서부터 차례로 보고, 처음 맞는 줄을 쓴다.

| 조건 | 문구 | 막대 |
|---|---|---|
| `assist.similar == true` | AI가 보기에 완료 장면과 비슷해요 (맞으면 [다 했어요]) | 85% |
| `assist` 있고 similar false | AI가 완료 장면과 비교하는 중 | 40% (작업 전과 같으면 10%) |
| `evidence.rule` = `no_target` · `target_outside_zone` | 대상이 화면 안에 보이게 해 주세요 (경고) | 10% |
| `status == COMPLETE` | 거의 됐어요! 그대로 잠깐만요 | 90% |
| `evidence.rule`이 `complete_low`로 시작 | 거의 됐어요 | 70% |
| `evidence.choice == in_progress` | 진행 중이에요 | 45% |
| `evidence.selfcal.rule == selfcal_no_change` | 아직 시작 전이에요 · 시연대로 해 보세요 | 12% |
| 그 밖 | AI가 지켜보고 있어요 | 25% |

### 6-2. 통과와 [다 했어요] 결과 시트

| 응답 | 시트 |
|---|---|
| `confirmed == true` | **통과** ("좋아요! 정확하게 했어요", 1.9초 뒤 자동으로 다음) |
| `status == MANUAL` + `hint` | 직접 확인: "아직 바뀐 게 없어 보여요" + hint 문구 + [네, 같아요] |
| `status == MANUAL` | 직접 확인: "전수자 완료 장면과 같나요?" + 완료 기준. `assist.similar`면 "AI도 비슷하다고 봤어요" 칩 + [네, 같아요] |
| `confirmed == false` + `hint` | 다시 확인: "AI가 아직 확인하지 못했어요" + hint 문구 + 내 화면 / 전수자 완료 장면 + [다시 해볼게요] · [맞게 했어요] |
| `confirmed == false` | 다시 확인: "완료 장면과 다른 부분이 있어요" + 두 화면 비교 + [다시 해볼게요] · [맞게 했어요] |
| 요청 실패 (타임아웃·502) | 다시 확인: "확인 중 문제가 생겼어요" + 두 화면 비교 |

[맞게 했어요] 버튼은 `step.manual_allowed`가 `true`일 때만 보인다. 누르면 `manual_confirm`을 보내고 통과(직접 확인)로 간다.

### 6-3. `ui.state` (서버 제안 문구를 쓰고 싶을 때)

| ui.state | 뜻 |
|---|---|
| `COMPLETE` | 완료 |
| `INCOMPLETE` | 기준과 다르다 (`AUTO_VERIFY`) |
| `NOT_CONFIRMED` | AI가 확신하지 못함 (`AI_ASSIST`가 아직·판단 불가일 때) |
| `TEMPORAL_WAIT` | 시간 상태 Step: 변화를 지켜보는 중 |
| `MANUAL` | 직접 확인 Step |
| `UNKNOWN` · `CHECK_ERROR` · `CHECK_BUSY` | 판단 불가 · 오류 · GPU가 다른 판정 중 → 다음 차례에 다시 |

---

## 7. 질문 API

### 7-1. 질문하기 `POST /api/sessions/{sid}/ask`

지금 Step 기준으로 답한다. 요청은 `{"question": "이거 어떻게 해요?"}`이다. 응답 `qa_answer/1`은 네 종류다.

① **바로 답** (`source: "fast_path"`, 0.01초)
- 다음/이전 단계, 몇 단계 남았는지, 지금 할 일, 주의사항, 어떻게 해요, 다 됐는지 어떻게 알아요, 잘못하면 어떻게 돼요.
- 모두 전수자가 승인한 Step 내용으로 답한다.

```json
{
 "contract": "qa_answer/1", "skill_id": "buds_auto", "step_id": "s02",
 "question": "이거 어떻게 해요?",
 "status": "ANSWERED",
 "answer": "2단계: 이어폰을 케이스에 각각 알맞게 꽂아주세요. 이렇게 되면 완료예요: 이어폰 두 개가 케이스 안에 꽂혀 있다.",
 "source": "fast_path", "intent": "how",
 "clip": {"start": 20.8, "end": 41.3, "url": "/api/skills/buds_auto/clip/20.8-41.3.mp4"},
 "sources": [], "latency_ms": 0.4
}
```
`intent`의 값은 `next` · `previous` · `progress` · `current` · `target` · `caution` · `how` · `done` · `mistake`다.

② **전수자 영상 근거로 답** (`source: "expert_video"`, 0.3~1.5초)
```json
{
 "question": "잘못하면 어떻게 돼요?",
 "status": "ANSWERED",
 "answer": "잘 꽂히지 않을 경우에는 녹색 불이 들어오지 않습니다.",
 "source": "expert_video", "mode": "llm",
 "sources": [{"id": "speech:37.9", "kind": "speech", "step_id": "s02", "t": 37.94,
              "text": "[38초 전수자] 잘 꽂히게 되면 다음과 같이 녹색 불이 이렇게 들어오게 됩니다. 제대로 꽂지지 않을 경우에는 불이 이렇게 들어오지 않습니다."}],
 "clip": {"start": 36.9, "end": 44.9, "url": "/api/skills/buds_auto/clip/36.9-44.9.mp4"}
}
```

근거가 모두 승인된 설명서면(`sources[].kind`가 `manual`) 앱은 출처 칩을 "설명서"로 보여 준다.
```json
{"question": "충전 케이스 표시등이 빨간색이면 무슨 뜻이에요?", "status": "ANSWERED", "source": "expert_video",
 "answer": "[설명서] 충전 케이스 배터리 상태 표시등의 색상별 의미 (빨간색 켜짐: 충전 중, 녹색 켜짐: 충전 완료)",
 "sources": [{"kind": "manual", "text": "…"}]}
```

③ **전수자 답으로 답** (`source: "expert_qna"`): 전수자가 전에 비슷한 질문에 답했으면 그 답을 그대로 준다.
```json
{"question": "이어폰 좌우는 어떻게 구분해요?", "status": "ANSWERED", "answer": "이어폰 안쪽에 L·R 표시가 있어요.",
 "source": "expert_qna", "mode": "qna_exact"}
```

④ **답하지 못함 → 전수자에게 자동 전달** (`status: "NEEDS_EXPERT"`, `source: "escalated"`)
```json
{
 "question": "이 제품 보증기간이 얼마나 돼요?",
 "status": "NEEDS_EXPERT",
 "answer": "전수자의 영상에는 이 질문에 대한 설명이 없어 전수자에게 질문을 전달했습니다. 답변이 오면 알려 드릴게요.",
 "source": "escalated", "request_id": "q-7d269bbd84", "safety": false
}
```
안전 질문(연기, 탄내, 감전, 누수 …)은 `safety: true`이고, 답 앞에 "작업을 멈추고 전원을 끈 뒤 …"가 붙는다. 화면에서 경고색으로 보여 준다.

| 필드 | 화면에서 |
|---|---|
| `status` | `ANSWERED` 답 카드 · `NEEDS_EXPERT` "전수자에게 전달됨" 카드 |
| `source` | 출처 칩: `fast_path` → "레슨 안내"(how·done·mistake·current·caution) 또는 "작업 순서 안내" · `expert_video` → "전수자 영상" (근거가 모두 설명서면 "설명서") · `expert_qna` → "전수자 답변" · `escalated` → "전수자에게 전달됨" |
| `clip` | 있으면 "▶ 전수자 영상 보기 (n~m초)" 버튼 |
| `related {text, clip?}` | 전달했지만 참고할 만한 전수자 원문이 있을 때. "참고 (확실하지 않음)"로 표시 |
| `request_id` | 전달된 요청 번호. 답이 오면 이 번호로 찾는다 |
| `sources[]` | 답의 근거 원문 (보여 주지 않아도 된다) |

> 같은 Step에서 같은(비슷한) 열린 질문을 다시 하면 새 요청을 만들지 않고 기존 요청에 묶는다(`asked_count` 증가, `request_id` 같음). 다른 Step의 질문은 따로 만든다.

### 7-2. 도움 요청 `POST /api/sessions/{sid}/escalate`

AI가 답했어도 수행자가 [도움 요청]을 누르면, 그 질문을 전수자에게 보낸다.
```json
요청 {"question": "이어폰 좌우는 어떻게 구분해요?"}
응답 {"contract": "qa_answer/1", "status": "NEEDS_EXPERT", "source": "escalated", "request_id": "q-77f2286de8",
      "user_requested": true, "answer": "전수자에게 질문을 전달했어요. 답변이 오면 알려 드릴게요."}
```

### 7-3. 답 도착 확인 `GET /api/sessions/{sid}/answers`

이 세션에서 보낸 질문 중 **전수자가 답한 것**만 준다. 질문 시트가 열려 있고 기다리는 요청이 있으면 4초쯤마다 확인한다.
```json
{"answers": [
 {"request_id": "q-77f2286de8", "skill_id": "buds_auto", "step_id": "s02",
  "question": "이어폰 좌우는 어떻게 구분해요?", "status": "answered",
  "answer": "이어폰 안쪽에 L·R 표시가 있어요.", "answered_at": 1795009046.77, "asked_count": 1}
]}
```
세션과 상관없이 "내가 보낸 도움 요청 전체"를 보여 주려면, 백엔드가 기록한 request_id와 `GET /api/expert/requests/all`을 합치면 된다(§9).

---

## 8. 전수자 API

### 8-1. 영상 올리기 `POST /api/expert/videos?skill_id=&title=&equipment=`

- 본문은 **영상 파일 bytes 그대로**다(JSON 아님).
- `Content-Type`은 `video/mp4`, `video/quicktime`, `video/webm` 중 하나다.
- 최대 2 GB다. 단, 팀 공용 서버(무료 터널)는 **요청 하나에 약 500 MB까지**라서, 그보다 클 수 있으면 §8-1-1 나눠 올리기를 쓴다.
- `skill_id`는 앱이 만든다(`job_xxxx`, 영문 소문자·숫자·`_`). `title`과 `equipment`는 URL 인코딩한다.

응답(job):
```json
{"job_id": "j-733bb7da80", "kind": "expert_video", "status": "queued", "progress": [],
 "payload": {"skill_id": "job_mi4x2k01", "title": "프린터 조립", "equipment": "프린터"},
 "created_at": 1795009052.04, "result": null, "error": null}
```
업로드 진행률(%)은 앱의 업로드 기능(XHR·`FileSystem.createUploadTask`)이 알려 준다.

### 8-1-1. 큰 영상 나눠 올리기 `POST /api/expert/uploads` (권장: 400 MB가 넘을 수 있으면)

팀 공용 서버의 무료 터널(Cloudflare)은 **요청 하나에 약 500 MB까지**만 통과시킨다 (실측: 497 MB 통과, 503 MB는 Cloudflare가 413 HTML로 거절).
휴대폰은 1080p로 1분에 100~150 MB, 4K로 300~400 MB가 나오므로, 긴 영상은 **조각으로 나눠 올리고 서버가 붙인다.** 전체는 최대 2 GB다.
(실측: 1.9 GB 영상을 50 MB 조각 39개로 터널을 거쳐 75초에 올림, 붙인 파일이 원본과 바이트까지 같음)

| 순서 | 요청 | 응답 |
|---|---|---|
| 1. 시작 | `POST /api/expert/uploads` `{"skill_id", "title", "equipment", "content_type"?}` (JSON) | `{"upload_id": "u-9aa2406647e6", "part_size": 52428800, "max_part_size": 104857600, "max_total": 2147483648}` |
| 2. 조각 보내기 | `POST /api/expert/uploads/{upload_id}/parts/{n}` 본문 = 조각 bytes (`n` = 0, 1, 2 …, 조각 하나 최대 100 MB) | `{"upload_id", "received": [0, 1, …], "bytes": 받은 합계}` |
| (끊겼을 때) | `GET /api/expert/uploads/{upload_id}` | `received`에 없는 조각만 다시 보낸다. 같은 번호를 다시 보내면 덮어쓴다 |
| 3. 완료 | `POST /api/expert/uploads/{upload_id}/complete` `{"parts": 조각 수}` | **job** (§8-1과 같은 응답). 빠진 조각이 있으면 `400 "빠진 조각이 있습니다: [n]"` |

- 조각은 `part_size`(50 MB) 단위로 파일을 순서대로 잘라 보낸다. 순서가 바뀌어 도착해도 된다.
- 조각 요청도 본문 = bytes 그대로이고, 길이를 미리 알리든(Content-Length) 스트리밍(chunked)이든 된다.
- 완료되면 서버가 조각을 붙여 한 파일로 만들고 분석을 시작한다. 조각 폴더는 지워진다.
- 400 MB보다 작으면 §8-1 한 번 올리기로 충분하다. 앱에서 업로드 전에 1080p 이하로 줄이면 업로드·분석 시간이 모두 준다(분석은 영상 **길이**에 비례, 화질은 영향이 작다).

### 8-2. 분석 진행 `GET /api/expert/jobs/{job_id}`

```json
{
 "job_id": "j-733bb7da80", "status": "done", "stage": "done",
 "progress": [{"t": 1795009065.9, "stage": "stt", "message": "음성 인식 중"},
              {"t": 1795009077.7, "stage": "activity", "message": "화면 변화 분석 중"}],
 "result": {"skill_id": "job_mi4x2k01", "report": {"…": "분석 상세"}},
 "error": null
}
```

| status | 화면 |
|---|---|
| `queued` · `running` | AI 분석 중 n% (마지막 `progress[].message`를 단계 문구로) |
| `done` | 검토 대기 (`result.skill_id`로 초안 검토) |
| `failed` | 분석 실패 + `error` → [다시 분석] `POST /api/expert/jobs/{job_id}/retry` (실패한 job만, 새 job을 준다) |

`stage` 순서는 `stt` → `activity` → `observe` → `structure` → `validate` → `references` → `recognition` → `refine` → `capability` → `targets` → `done`이다. 진짜 서버는 일부 단계를 건너뛸 수 있다.
진행률 %는 stage로 계산하면 된다(§9의 표).

진짜 서버에서 분석은 **한 번에 하나씩** 돈다. 앞 분석이 끝나기를 기다리는 동안 `stage`는 `queued`이고 마지막 메시지는 "앞 영상 분석이 끝나길 기다리는 중 (대기 n개)"이다 (화면은 '대기 중'으로 보여 주면 된다).

job에 붙는 `payload.upload`(업로드 크기·속도)와 `timing`(분석 시간)은 AI 담당 측정용이다. 화면에 쓰지 않아도 된다.

### 8-3. 전수자 Skill 목록 `GET /api/expert/skills`

초안을 포함한 전체 목록과 Skill별 미답변 질문 수를 준다.
```json
[
 {"skill_id": "buds_auto", "title": "Samsung Buds Charging Procedure", "status": "approved", "n_steps": 5, "open_requests": 3},
 {"skill_id": "dyson_auto", "title": "다이슨 드라이기 사용방법", "status": "draft", "n_steps": 7, "open_requests": 0},
 {"skill_id": "nespresso_coffee", "title": "네스프레소 캡슐 커피 추출", "status": "approved_prototype", "n_steps": 12, "open_requests": 0, "legacy": true}
]
```
`legacy: true`는 예전 방식 Skill이다. 검토할 수 없으므로 '내 작업'에서 숨긴다.

### 8-4. 초안 검토 `GET /api/expert/skills/{id}/review`

```json
{
 "skill_id": "dyson_auto", "title": "다이슨 드라이기 사용방법", "status": "draft", "equipment": "hair dryer",
 "steps": [
  {"step_id": "s01", "order": 1,
   "instruction": "레버를 위로 올리며 일자로 그려진 쪽으로 이동해 전원을 켭니다.",
   "target": "레버", "where": "손잡이",
   "complete": ["전원 레버가 위로 올라가 켜짐 위치에 있다."],
   "in_progress": [], "mistakes": [],
   "capability": "AI_ASSIST",
   "source_speech": "위로 올려서 이렇게 일자로 그려져 있는 쪽으로 레버를 올리면 전원이 켜진 상태입니다.",
   "tip": "",
   "lint": [],
   "reference_image_url": "/api/skills/dyson_auto/steps/s01/reference.jpg"}
 ],
 "validation": {"ok": true, "errors": [], "warnings": ["[s05] 완료 기준에 위치·기준 물체가 없음 → …"]}
}
```

| 필드 | 화면에서 |
|---|---|
| `steps[].complete` | 완료 기준 (전수자가 고친다) |
| `steps[].source_speech` | 이 Step의 근거가 된 전수자 발화 |
| `steps[].lint[] {code, criterion, message}` | **완료 기준 경고.** `VIEWPOINT`(촬영 방향 표현 "화면 왼쪽" 등) · `MULTI`(조건이 여러 개). 하나라도 있으면 "완료 기준 n개를 수정해 주세요" |
| `validation.errors` | 있으면 승인할 수 없다 |
| `validation.warnings` | 참고용 (승인은 된다) |
| `reference_image_url` | 초안일 때는 `/api/expert/skills/{id}/steps/{step}/reference.jpg`를 쓴다 |

### 8-5. 고치기 `POST /api/expert/skills/{id}/edits`

```json
요청 {"steps": {"s01": {"instruction": "…", "complete": ["레버가 위쪽으로 올라가며 화면 기준으로 왼쪽을 향하고 있습니다."]}}}
```
응답은 고친 뒤의 review 전체다. **고칠 때마다 경고(lint)를 다시 계산한다.**
```json
{"steps": [{"step_id": "s01", "complete": ["레버가 위쪽으로 올라가며 화면 기준으로 왼쪽을 향하고 있습니다."],
            "lint": [{"code": "VIEWPOINT", "message": "완료 기준에 촬영 방향 표현이 있어요"},
                     {"code": "MULTI", "message": "조건이 여러 개예요 — 변화 하나만 남기세요"}]}]}
```
Step마다 고칠 수 있는 키는 아래와 같고, 맨 위의 `title`(작업 이름)도 고칠 수 있다. 보내지 않은 키는 그대로 둔다.
- `instruction`(안내 문구)
- `complete`·`in_progress`(문자열 목록)
- `mistakes`(`[{description, correction, severity?}]`)
- `target`·`where`(볼 곳)
- `tip`
- `delete: true`(Step 지우기)

### 8-6. 승인 `POST /api/expert/skills/{id}/approve`

```json
요청 {"criteria_confirmed": true}
응답 {"skill_id": "dyson_auto", "status": "approved", "warnings": ["…"],
      "selftest": {"vetoed": [], "latency_s": 5.14, "steps": {"s01": {"false_complete_on_before": 0}}}}
```
- 승인 직전에 **자체 검사**를 돈다(약 5초). 시작 전 장면을 '완료'라고 착각하는 AI 확인 Step은 직접 확인으로 내린다(`vetoed`).
- `400`이 오면 승인되지 않은 것이다(검증 오류, 완료 기준 미확인 등). `error`를 보여 준다.
- 승인되면 바로 수행자 `/api/skills`에 나온다. 승인된 Skill은 더 고칠 수 없다(읽기 전용).

### 8-7. 받은 도움 요청과 답변

| 요청 | 설명 |
|---|---|
| `GET /api/expert/requests` | 답하지 않은(`open`) 요청 전체 |
| `GET /api/expert/requests/all` | 답한 것까지 전부 ('보낸 도움 요청' 상태를 맞출 때 쓴다) |
| `POST /api/expert/requests/{request_id}/answer` `{"skill_id", "answer"}` | 답변. **`skill_id` 필수.** 답은 QnA로 저장되어 다음 질문부터 AI가 쓴다 |

요청 하나의 모양:
```json
{"request_id": "q-77f2286de8", "skill_id": "buds_auto", "step_id": "s02",
 "question": "이어폰 좌우는 어떻게 구분해요?", "status": "open", "asked_count": 1,
 "session_ids": ["s5"], "created_at": 1795009046.24, "answer": null, "answered_at": null}
```
답변 응답은 `{"request": {…status: "answered"…}, "entry": {"qna_id": "a-0eb67e17da", "question": "…", "answer": "…"}}`이다.

---

## 9. 백엔드가 맡으면 좋은 것 (권장 연동 방식)

AI 서버는 사람을 모르기 때문에, **누가 무엇을 했는지는 백엔드가 기록**해야 한다. 아래는 권장 방식이다. 백엔드 API의 이름과 모양은 백엔드 팀이 정하면 된다.

**1) `/api/*` 중계**: 요청·응답을 바꾸지 않고 넘긴다. 영상 업로드(최대 2 GB, 나눠 올리기 조각은 각 100 MB)와 영상 재생(Range 요청)은 스트리밍으로 넘긴다. 공용 서버를 쓸 때는 모든 요청에 `X-Access-Key`를 붙인다.

**2) 중계하면서 기록을 남기면 좋은 경로**

| AI 경로 | 기록할 것 | 쓰이는 곳 |
|---|---|---|
| `POST /api/sessions` | 세션 주인 (session_id ↔ 사용자) | 질문을 누가 했는지 |
| `POST /api/sessions/{sid}/ask` · `/escalate` | `status == NEEDS_EXPERT`면 `request_id`를 그 사용자의 '보낸 도움 요청'으로 | 보낸 도움 요청 목록 |
| `POST /api/expert/videos` · `POST /api/expert/uploads/{id}/complete` | job_id ↔ 사용자, 제목, 장비 (둘 다 job을 준다) | 전수자 '내 작업' 목록 |

**3) AI 응답을 합쳐 만들면 좋은 기능**

| 기능 | 만드는 법 |
|---|---|
| 북마크한 Step부터 이어 하기 | `POST /api/sessions` → 그 Step까지 `/next` 반복 (AI 판정과 무관한 이동) |
| 보낸 도움 요청 목록 | 기록한 request_id + `GET /api/expert/requests/all`의 현재 상태·답 |
| 전수자 '내 작업' 목록 | 기록한 job들의 `GET /api/expert/jobs/{id}` + `GET /api/expert/skills`. 분석 중이면 진행률을 stage로 계산 (`queued 2 · stt 5 · activity 15 · observe 20 · structure 60 · validate 72 · references 76 · recognition 80 · refine 85 · capability 90 · targets 95 · done 100`). 상태 칩은 분석 중 · 검토 대기 · 분석 실패 · 승인됨 |
| 다시 분석 | `POST /api/expert/jobs/{id}/retry` + 새 job 기록 |
| AI 연결 확인 | `GET /api/skills`가 되는지 본다 (공용 서버면 401 `ACCESS_KEY`로 키 문제를 구분) |

**4) 오류는 로그로 남기기**: AI 서버의 `{"error": ...}` 문구를 그대로 남기면 원인을 바로 알 수 있다. AI 서버 창에도 같은 오류가 한 줄씩 남는다.

운영으로 갈 때 백엔드가 맡을 것: 로그인·권한, 푸시 알림(전수자 답 도착), 영상·화면 보관 정책, Skill 버전 관리.

---

## 10. 예외 상황 체크리스트 (앱)

| 상황 | 신호 | 처리 |
|---|---|---|
| AI 서버 꺼짐 | 연결 실패 (백엔드가 알려 준다) | 시작 화면 "AI 서버가 꺼져 있어요" + 다시 시도 |
| AI 서버가 다시 켜짐 (레슨 중) | 세션 경로 404 `session 없음` | "레슨을 다시 시작해 주세요" → 레슨 소개로 |
| Step을 옮긴 뒤 도착한 판정 | 409 `stale: true` | 무시 |
| 판정 오류 | `status: CHECK_ERROR` | 다음 차례에 다시. [다 했어요]면 다시 확인 시트(직접 확인 가능) |
| GPU 바쁨 | `ui.state: CHECK_BUSY` | 다음 차례에 다시 |
| "여기" 못 찾음 | `target_region: null` | 상자 숨김. 4번 연속이면 시야 안내 |
| 장비 인식 불가 | 503 | 목록에서 고르기 |
| 영상 너무 큼 | 413 (Cloudflare가 보낸 HTML일 수도 있다) | 나눠 올리기(§8-1-1)로 다시, 또는 화질을 줄여 다시 |
| 분석 실패 | job `failed` | [다시 분석] |
| 공용 서버 키 틀림 | AI 서버 401 `ACCESS_KEY` | 개발자 설정 문제 (앱 사용자에게는 'AI 서버 연결 실패') |

가짜 AI 서버로 이 상황들을 일부러 만들 수 있다: [mock/README.md §4](mock/README.md#4-시나리오-바꾸기).

---

## 11. 전체 API 한눈에

| 누가 | method | path | 한 줄 |
|---|---|---|---|
| 수행자 | GET | `/api/skills` · `/api/skills/{id}` · `/api/skills/{id}/steps/{step}` | 승인 Skill 목록·하나·Step |
| 수행자 | POST | `/api/recognize` | 카메라로 장비 인식 |
| 수행자 | POST | `/api/sessions` | 레슨 시작 |
| 수행자 | GET | `/api/sessions/{sid}` | 지금 view |
| 수행자 | POST | `/api/sessions/{sid}/next` · `/previous` | Step 이동 |
| 수행자 | POST | `/api/sessions/{sid}/baseline` | 작업 전 화면 등록 |
| 수행자 | POST | `/api/sessions/{sid}/check` | 판정 (자동 확인·[다 했어요]) |
| 수행자 | POST | `/api/sessions/{sid}/locate` | "여기" 작업 위치 |
| 수행자 | POST | `/api/sessions/{sid}/manual_confirm` | 직접 확인 |
| 수행자 | POST | `/api/sessions/{sid}/events` | 행동 기록 |
| 수행자 | POST | `/api/sessions/{sid}/ask` | 질문 |
| 수행자 | POST | `/api/sessions/{sid}/escalate` | 도움 요청 (전수자에게) |
| 수행자 | GET | `/api/sessions/{sid}/answers` | 전수자 답 도착 |
| 공통 | GET | `/api/skills/{id}/steps/{step}/reference.jpg` · `before.jpg` · `/api/skills/{id}/clip/{a}-{b}.mp4` | 미디어 |
| 전수자 | POST | `/api/expert/videos?skill_id=&title=&equipment=` | 영상 올리기 (한 번에) |
| 전수자 | POST·GET | `/api/expert/uploads` · `/uploads/{id}/parts/{n}` · `/uploads/{id}` · `/uploads/{id}/complete` | 큰 영상 나눠 올리기 |
| 전수자 | GET | `/api/expert/jobs/{job_id}` | 분석 진행 |
| 전수자 | POST | `/api/expert/jobs/{job_id}/retry` | 다시 분석 |
| 전수자 | GET | `/api/expert/skills` | 전체 Skill (초안 포함) |
| 전수자 | GET | `/api/expert/skills/{id}/review` | 초안 검토 데이터 |
| 전수자 | POST | `/api/expert/skills/{id}/edits` | 고치기 (경고 다시 계산) |
| 전수자 | POST | `/api/expert/skills/{id}/approve` | 승인 |
| 전수자 | GET | `/api/expert/skills/{id}/steps/{step}/reference.jpg` | 초안 참고 장면 |
| 전수자 | GET | `/api/expert/requests` · `/api/expert/requests/all` | 받은 도움 요청 |
| 전수자 | POST | `/api/expert/requests/{rid}/answer` | 답변 |
| 가짜 서버만 | GET·POST | `/mock` · `/mock/config` · `/mock/reset` | 시나리오 보기·바꾸기·초기화 |

AI 서버에는 이 밖에 실험·관리용 경로가 더 있다(설명서 등록, 예상 질문 승인, 작업 위치 영역 편집, 자체 검사 단독 실행 등). 앱 화면이 아직 쓰지 않아서 이 문서에서는 뺐다. 전체 목록은 [backend_contract.md](server/docs/backend_contract.md)에 있다.

---

## 12. 형식이 바뀔 때

- 이 형식을 바꾸는 사람은 AI 담당이다. 바꿀 때 아래 순서를 지킨다.
  1. `mock/contract_probe.py`로 진짜와 가짜를 같이 기록한다.
  2. `mock/compare_contract.py`로 비교한다(차이 0이어야 한다).
  3. 이 문서와 `mock/CONTRACT_REPORT.md`를 갱신하고, 팀에 알린다.
- 응답에 **키가 더해지는 것**은 호환되는 변경이다. 앱은 모르는 키를 무시하면 된다.
- 키를 **지우거나 뜻을 바꿀 때**는 `contract` 버전(`/1` → `/2`)을 올리고 미리 알린다.
- 프론트·백엔드가 필요한 값이 없으면 AI 담당에게 요청한다. 판정 규칙을 앱에서 새로 만들지 않는다.
