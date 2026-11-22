# What-Next 프론트엔드가 쓰는 API

앱은 **백엔드 주소 하나**(`.env`의 `EXPO_PUBLIC_API_BASE_URL`)만 부릅니다. 경로는 두 종류예요.

| 종류 | 경로 | 누가 만드나 |
| --- | --- | --- |
| 백엔드 자체 API | `/api/auth/*`, `/api/me` (로그인·회원가입·조직) | 백엔드 — 이 문서 §1 모양 |
| AI 서버 경로 | 그 밖의 `/api/*` (Skill·레슨·질문·도움 요청·영상 분석) | AI 서버 — [`ai/AI_API_GUIDE.md`](../../ai/AI_API_GUIDE.md). **백엔드가 요청·응답을 바꾸지 않고 그대로 중계** |

AI 서버의 응답을 화면 데이터로 바꾸는 일은 앱이 합니다 (`src/api/ai.ts` · `remote.ts` · `lesson.ts`).
개발 중에는 `.env`에 가짜 AI 서버 주소(`http://<PC IP>:8800`)를 바로 넣어도 레슨·전수자 기능을 시험할 수 있어요 (로그인은 백엔드가 있어야 함).

## 공통 규칙

| 항목 | 규칙 |
| --- | --- |
| 인증 | 로그인 응답의 `token`을 `Authorization: Bearer <token>` 헤더로 보냄 |
| 오류 응답 | 백엔드: `{ "isSuccess": false, "code": "...", "message": "..." }` · AI 서버(중계): `{ "error": "..." }`. 앱은 둘 다 읽는다 |
| AI 서버 연결 실패 | 백엔드의 502 `AI_502` · 504 `AI_504`를 받으면 앱이 "AI 서버에 연결하지 못했어요"로 안내 |
| 백엔드에 없는 경로 | 404 `GLOBAL_404`는 "서버에 아직 준비되지 않은 기능이에요"로 안내 (AI 서버의 '없는 세션' 404와 구분) |
| 접속 키 | AI 서버 `X-Access-Key`는 **백엔드만** 붙인다. 앱 코드·설정에는 넣지 않는다 |
| 카메라 사진 | JPEG base64 문자열(`data:image/jpeg;base64,` 접두사 포함)을 JSON에 넣어 보냄. 서버는 분석 후 저장하지 않음 (FR-12) |
| 영상 업로드 | 본문 = 영상 파일 bytes 그대로 (`Content-Type: video/mp4` 등, multipart 아님) |

### 오류 코드 (백엔드 자체 API)

| HTTP | code | 상황 |
| --- | --- | --- |
| 401 | `INVALID_CREDENTIALS` | 이메일·비밀번호 불일치 |
| 401 | `UNAUTHORIZED` | 토큰 없음·만료 |
| 403 | `ROLE_MISMATCH` | 선택한 역할과 계정 역할이 다름 |
| 404 | `INVALID_ORG_CODE` | 없는 조직 코드 |
| 409 | `EMAIL_TAKEN` | 회원가입: 이미 가입된 이메일 |

## 1. 인증

### POST /api/auth/organizations/verify
조직 코드 확인 (역할·소속 선택 화면)
```json
// 요청
{ "code": "HSU-LAB01" }
// 응답 200
{ "id": "org-hsu", "name": "한성대 메이커랩" }
```

### POST /api/auth/login
```json
// 요청
{ "email": "expert@hsu.ac.kr", "password": "1234", "role": "EXPERT", "organizationId": "org-hsu" }
// 응답 200
{
  "token": "eyJ...",
  "user": {
    "id": "u-expert", "name": "김전수", "email": "expert@hsu.ac.kr",
    "role": "EXPERT",                       // EXPERT(업무 전수자) | PERFORMER(업무 수행자)
    "organization": { "id": "org-hsu", "name": "한성대 메이커랩" }
  }
}
```

### POST /api/auth/signup  (회원가입 → 바로 로그인)
```json
// 요청 (역할·조직은 로그인 1단계에서 고른 값)
{ "name": "박신입", "email": "new@hsu.ac.kr", "password": "abcd1234", "role": "PERFORMER", "organizationId": "org-hsu" }
// 응답 201: 로그인 응답과 같은 모양 { "token": "...", "user": { ... } }
```
- 비밀번호는 8자 이상 (프론트에서도 검사)
- 이미 있는 이메일: **409 `EMAIL_TAKEN`**
- 없는 조직: 404 `INVALID_ORG_CODE`

### GET /api/me
응답: 위 `user`와 같은 모양

## 푸시 알림

### PUT /api/notifications/push-token  (토큰 등록)
```json
// 요청 (로그인 필요)
{ "token": "ExponentPushToken[...]" }
// 응답 204
```
- 앱은 **로그인할 때(저장된 로그인 복원 포함, 수행자 · 전수자 모두)** 홈 화면에 들어온 뒤 이 기기의 Expo 푸시 토큰을 보낸다. 같은 토큰을 다시 보내면 지금 계정으로 옮겨진다 → 이 기기에는 마지막으로 로그인한 계정의 알림이 온다.
- 알림 데이터는 둘 다 `data: { "requestId": "..." }`이고, 앱은 **지금 로그인한 계정의 역할**로 열 화면을 정한다.

| 받는 사람 | 언제 (백엔드) | 알림을 누르면 |
| --- | --- | --- |
| 수행자 | 전수자가 내 도움 요청에 답했을 때 (PR #22) | 보낸 도움 요청 상세 `/performer/requests/{requestId}` (S-30) |
| 전수자 | 같은 조직에 새 도움 요청이 왔을 때 (PR #26) | 받은 도움 요청 상세 · 답변 `/expert/help/{requestId}` (S-18) |

- 앱을 보고 있을 때 알림이 오면 탭 배지와 열려 있는 요청 목록을 바로 다시 불러온다.
- 토큰을 받으려면 `app.json`에 EAS 프로젝트 id(`extra.eas.projectId`)가 있어야 한다. 없으면 앱은 등록을 건너뛴다 (알림만 안 옴).
- 받을 수 있는 곳: iPhone(Expo Go · 빌드), Android **APK · 개발 빌드**. Android Expo Go와 웹은 원격 푸시를 받지 못한다 (SDK 53부터).
- 로그아웃해도 토큰을 지우는 API는 없어서, 같은 휴대폰에 다른 계정이 로그인할 때까지는 이전 계정의 알림이 올 수 있다. 로그아웃 상태에서 알림을 누르면 열지 않는다 (로그인 화면).

## 2. 앱이 부르는 AI 서버 경로 (백엔드 중계)

| 화면 | 경로 |
| --- | --- |
| 장비 선택 · 작업 선택 | `GET /api/skills` — 승인된 작업을 **장비 이름(`equipment`)으로 묶어** 장비 목록을 만든다 (AI 서버에는 장비 id가 없음) |
| 카메라 장비 인식 | `POST /api/recognize` (`ambiguous`면 후보 장비를 고르게 함, 503이면 목록에서 고르기) |
| 레슨 시작 | `GET /api/skills/{id}` + 단계마다 `GET /api/skills/{id}/steps/{step}` (모든 단계를 한 번에) |
| 레슨 진행 | `POST /api/sessions` → `/next` · `/previous`(북마크·이어 하기·‹ ›) · `/baseline` · `/check`(자동 확인 · [다 했어요]) · `/locate` · `/manual_confirm` · `/events`(행동 기록). `/check` · `/locate`의 `meta`에 `capture_ms`(사진 찍기 시간) · `frame_age_ms`(찍은 뒤 보내기까지)를 넣는다 (실험 로그용) |
| 레슨 질문 | `POST /api/sessions/{sid}/ask` · `/escalate` · `GET /api/sessions/{sid}/answers` (4초마다) |
| 시연 영상 · 사진 | `/api/skills/{id}/clip/{a}-{b}.mp4`, `/api/skills/{id}/steps/{step}/reference.jpg` · `before.jpg`, 초안은 `/api/expert/skills/{id}/steps/{step}/reference.jpg` |
| 전수자 영상 등록 | `POST /api/expert/videos?skill_id=&title=&equipment=` (`skill_id`는 앱이 만든다). **400 MB가 넘으면 나눠 올리기**: `POST /api/expert/uploads` → `/{upload_id}/parts/{n}`(50 MB 조각, 끊기면 그 조각만 3번까지 다시) → `/{upload_id}/complete {parts}` (공용 AI 서버의 무료 터널은 요청 하나에 약 500 MB까지, AI_API_GUIDE §8-1-1). 촬영은 1080p |
| 분석 진행 · 다시 분석 | `GET /api/expert/jobs/{id}` · `POST /api/expert/jobs/{id}/retry` |
| 내 작업 | `GET /api/expert/works` (백엔드: 내가 올린 영상만 최신순, 분석 상태 · 작업 정보 포함) |
| 초안 검토 · 고치기 · 승인 | `GET /api/expert/skills/{id}/review` · `POST …/edits` · `POST …/approve {criteria_confirmed: true}` |
| 받은 도움 요청 · 답변 | `GET /api/expert/requests/all` · `POST /api/expert/requests/{rid}/answer {skill_id, answer}` |
| 보낸 도움 요청 | `GET /api/performer/requests` (백엔드: 내가 보낸 요청만 최신순, 수행자만. 응답은 AI 서버 요청 객체 모양) |

## 3. 백엔드에 부탁할 것

1. **`/api/*` 그대로 중계** (위 `/api/auth/*`, `/api/me` 빼고): 메서드·쿼리·본문·상태 코드·오류 본문을 바꾸지 않는다.
   - 경로마다 따로 만들어도 된다. §2 표의 경로가 모두 있어야 앱 전체가 동작한다.
   - 영상 업로드(최대 2 GB)는 본문을 메모리에 다 읽지 말고 스트리밍으로 넘긴다.
   - 영상 재생은 `Range` 요청(206)을 그대로 넘긴다 (iPhone 재생 조건).
2. **미디어(`.jpg`, `.mp4`)는 토큰 없이** 받을 수 있게 한다. 앱의 이미지·영상 플레이어는 `Authorization` 헤더를 붙이지 않는다.
3. **중계 타임아웃**을 AI 서버 권장값보다 길게: 질문 45초, 승인 120초, 영상 업로드는 수 분. (지금 `ai.read-timeout` 기본값 30초면 승인·업로드가 끊길 수 있음)
4. AI 서버가 꺼졌거나 주소가 틀리면 **502**로 돌려준다.

## 4. 누가 무엇을 기록하나

AI 서버는 사람을 모릅니다 (`AI_API_GUIDE.md` §9). 그래서 '누구 것'인지는 백엔드가 기록해요.

| 기록 | 어디에 | 앱이 부르는 곳 |
| --- | --- | --- |
| 내가 올린 영상(분석 작업) | 백엔드 | `GET /api/expert/works` → 전수자 '내 작업', [다시 분석] |
| 내가 보낸 도움 요청 | 백엔드 | `GET /api/performer/requests` → 수행자 '보낸 도움 요청' |
| 목록에서 숨긴 요청 | **휴대폰** (계정별) | 두 역할의 '목록에서 삭제' (백엔드에 없는 기능이라 내 휴대폰에서만 숨김) |

### 레슨 행동 기록 (`POST /api/sessions/{sid}/events`, AI_API_GUIDE §5-8)
AI 팀 실험 로그. 판정과 무관하고, 앱은 응답을 기다리지 않으며 실패해도 무시한다.
```json
{ "type": "user_action", "client_ts": 1795009041663, "action": "lesson_pass", "step_id": "s01", "kind": "ai", "rule": "complete_choice" }
```
| action | 언제 |
| --- | --- |
| `lesson_try` | [해볼게요] |
| `lesson_back_to_learn` | 해보기 화면의 [다시 보기] |
| `lesson_claim` | [다 했어요] |
| `lesson_retry` | 결과 시트의 [다시 해볼게요] |
| `lesson_pass` | 통과. `kind`: `ai`(AI 확인) · `self`(직접 확인), `rule`: AI 판정 규칙 이름 |
| `lesson_quit` | 레슨 그만두기 |

## 5. AI 서버에 없어 화면에서 뺀 기능

| 기능 | 지금 |
| --- | --- |
| 작업 삭제 · 분석 취소 | 메뉴에 없음 |
| 단계 추가 | 없음 (단계 고치기·삭제는 됨) |
| 승인된 작업 수정 · 이름 바꾸기 | 읽기 전용 (AI 서버 규칙: 승인 후 수정 불가) |
| 도움 요청 질문 수정 · 요청 취소 | 없음. '목록에서 삭제'는 내 목록에서만 숨김 |
| 질문할 때 카메라 사진 함께 보내기 | 없음 (AI 서버 `/ask`는 글만 받음) |

## 장비 QR 코드 규칙

- 내용: `whatnext://equipment/<장비 이름>` (이름은 URL 인코딩해도 됨). 장비 이름은 AI 서버 작업의 `equipment` 값과 같아야 한다.
- 장비 이름만 들어 있는 QR도 허용.
- `docs/equipment-qr.png`: 가짜 AI 서버의 레슨 장비 4개(earbuds case · Nespresso 캡슐 머신 · printer · hair dryer). 진짜 서버의 장비 이름이 다르면 그 이름으로 다시 만든다.

## 시드 데이터 요청 (백엔드)

- 조직: `HSU-LAB01` (한성대 메이커랩), 다른 조직 1개(접근 거부 검증용)
- 계정: 전수자 `expert@hsu.ac.kr` / 수행자 `performer@hsu.ac.kr` (비밀번호 `1234`)
- 작업·장비는 AI 서버의 승인된 Skill을 그대로 쓴다 (따로 만들 필요 없음)
