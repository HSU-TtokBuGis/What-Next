# What-Next API 명세 (프론트엔드 기준 초안)

프론트엔드가 실제로 호출하는 API 목록입니다. 프론트 코드는 이 문서와 같은 모양(`src/api/types.ts`, `src/api/remote.ts`)으로 작성되어 있고,
서버가 준비되기 전까지는 `src/api/mock.ts`로 동작합니다. **바뀌는 내용이 있으면 이 문서를 먼저 고치고 알려 주세요.**

## 공통 규칙

| 항목 | 규칙 |
| --- | --- |
| Base URL | `.env`의 `EXPO_PUBLIC_API_BASE_URL` (예: `http://192.168.0.12:8080`). 모든 경로는 `/api`로 시작 |
| 인증 | 로그인 응답의 `token`을 `Authorization: Bearer <token>` 헤더로 보냄. 시연용이라 만료는 길게(예: 7일) |
| JSON 필드 | camelCase. 값이 없으면 빈 문자열이 아니라 `null` |
| 날짜 | ISO-8601 문자열 (`2026-11-20T14:30:00+09:00`) |
| 오류 응답 | HTTP 상태 코드 + `{ "code": "ROLE_MISMATCH", "message": "사용자에게 보여 줄 문구" }` |
| 파일 업로드 | `multipart/form-data`. 영상은 mp4(H.264, 720p, 최대 2분 ≒ 100MB). **Spring `spring.servlet.multipart.max-file-size`, `max-request-size`를 200MB 이상으로** |
| 영상 방향 | 세로·가로 영상이 모두 올 수 있음. 아이폰 영상은 화소는 그대로 두고 **회전 정보(메타데이터)** 로 방향을 표시하므로, 프레임을 뽑을 때 회전 정보를 반영할 것 (ffmpeg는 기본 반영, OpenCV는 `CAP_PROP_ORIENTATION_AUTO` 확인) |
| 질문·레슨 이미지 | JPEG 1장, 긴 변 약 1024px. 서버는 분석 후 저장하지 않음 (FR-12) |
| 조직 분리 | 모든 조회는 로그인한 사용자의 조직 데이터만. 다른 조직 데이터는 403 (FR-09) |

### 오류 코드

| HTTP | code | 상황 |
| --- | --- | --- |
| 401 | `INVALID_CREDENTIALS` | 이메일·비밀번호 불일치 |
| 401 | `UNAUTHORIZED` | 토큰 없음·만료 |
| 403 | `ROLE_MISMATCH` | 선택한 역할과 계정 역할이 다름 |
| 403 | `FORBIDDEN` | 다른 조직의 데이터 접근 |
| 404 | `INVALID_ORG_CODE` | 없는 조직 코드 |
| 404 | `NOT_FOUND` | 대상 없음 |
| 409 | `EMAIL_TAKEN` | 회원가입: 이미 가입된 이메일 |
| 409 | `ALREADY_ANSWERED` | 답변이 달린 도움 요청의 질문 수정 |
| 500 | `SERVER` | 그 외 |

> 앱의 [취소]·[업로드 멈추기]는 요청 연결을 끊는다(클라이언트 abort). 서버는 업로드가 중간에 끊기면 그 요청을 버리고, `/api/qa`는 연결이 끊긴 요청의 답변을 만들지 않아도 된다.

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

## 2. 장비

### GET /api/equipments
```json
[
  { "id": "eq-3dp-01", "name": "Ender-3 3D 프린터", "code": "3DP-01", "type": "PRINTER_3D", "typeLabel": "3D 프린터" },
  { "id": "eq-rpi-01", "name": "Raspberry Pi 4", "code": "RPI-01", "type": "RASPBERRY_PI", "typeLabel": "Raspberry Pi" }
]
```

### 장비 QR 코드 규칙
장비에 붙이는 QR 내용은 `whatnext://equipment/<장비 ID>` (예: `whatnext://equipment/eq-3dp-01`).
장비번호(`3DP-01`)나 장비 ID만 들어 있어도 인식합니다. 프론트가 `GET /api/equipments` 결과와 대조하므로 **별도 API는 필요 없습니다.**
인쇄용 QR: `docs/equipment-qr.png` (장비 ID가 바뀌면 다시 만들어야 함)

### POST /api/equipments/identify  (multipart, 카메라 장비 인식 · Figma 4.1-07)
| 필드 | 값 |
| --- | --- |
| `image` | 카메라 프레임 한 장 (jpg) |

```json
// 알아봤을 때
{ "equipment": { "id": "eq-3dp-01", "name": "Ender-3 3D 프린터", "code": "3DP-01", "type": "PRINTER_3D", "typeLabel": "3D 프린터" }, "confidence": 0.92 }
// 못 알아봤을 때 — 프론트가 '어떤 장비인지 알아보지 못했어요' 시트를 띄움
{ "equipment": null, "confidence": null }
```
같은 조직에 등록된 장비 중에서만 고릅니다. 전수자(새 작업의 대상 장비)와 수행자(장비 선택) 모두 사용합니다. 목표 응답 시간 5초 이내.

## 3. Skill (전수자)

### Skill 상태 흐름
`ANALYZING`(AI 분석 중) → `REVIEW_PENDING`(검토 대기) → `APPROVED`(승인됨)
`ANALYZING` → `FAILED`(분석 실패) → (재분석) → `ANALYZING`

### SkillSummary
```json
{
  "id": "sk-101",
  "title": "노즐 교체",
  "equipment": { "...Equipment" : "..." },
  "status": "ANALYZING",
  "progress": 65,                    // ANALYZING일 때 0~100, 그 외 null. 못 주면 null (프론트는 '분석 중'만 표시)
  "stepCount": 0,
  "failureReason": null,             // FAILED일 때: SPEECH_UNCLEAR | EQUIPMENT_NOT_VISIBLE | EQUIPMENT_NOT_IDENTIFIED | FRAME_EXTRACTION_FAILED | UPLOAD_FAILED | UNKNOWN
  "updatedAt": "2026-11-20T14:30:00+09:00"
}
```

### Step (AI 초안 스키마 `ai/src/structuring/adapter.py`를 camelCase로)
```json
{
  "order": 2,
  "instruction": "레버를 천천히 눌러 주세요",       // AI의 instruction. 화면의 단계 제목
  "description": "익스트루더 레버를 끝까지 눌러 필라멘트를 풀어 줘요.",  // 보조 설명 (없으면 null)
  "warning": "레버를 세게 누르면 스프링이 튈 수 있어요.",              // AI warning
  "expertTip": null,                                                 // AI expert_tip
  "visualTarget": "익스트루더 레버",                                    // AI visual_target
  "visualCheck": { "enabled": true, "expectedState": "레버가 끝까지 눌려 있음" },  // 완료 기준
  "needsReview": true,
  "reviewNotes": ["발화와 화면이 일부 다릅니다."],
  "clip": { "startSec": 12, "endSec": 18 },       // 레슨 '배우기'에서 재생할 전수자 영상 구간 (evidence.observation_timestamps 기반)
  "beforeImageUrl": null,                          // 영상 대신 보여 줄 시작 전 사진 (선택)
  "afterImageUrl": null                            // 완료 장면 사진 (선택)
}
```

### POST /api/skills  (multipart)
| 필드 | 값 |
| --- | --- |
| `title` | 작업 이름 |
| `equipmentId` | 장비 ID |
| `video` | mp4 파일 |

응답 200: `SkillSummary` (`status: "ANALYZING"`). 서버는 바로 응답하고 AI 분석은 비동기로 진행.

### GET /api/skills/mine
내가 등록한 Skill 목록 `SkillSummary[]` (최신순). 프론트는 `ANALYZING`이 있으면 **3초마다** 다시 호출(폴링).

### GET /api/skills/{id}
`SkillSummary` + `"videoUrl": "https://.../work.mp4"` + `"steps": Step[]`

### PUT /api/skills/{id}/steps
초안 수정. **단계 전체를 덮어쓰기** (순서 변경·삭제 포함)
```json
{ "steps": [ Step, Step, ... ] }
```
응답: 수정된 Skill

- 앱은 `order`를 **1부터 빈칸 없이 다시 매겨** 보낸다 (예: 1·2·3단계 중 2단계 삭제 → 1·2단계). 서버는 받은 `order`를 그대로 저장하면 된다

- **승인된(`APPROVED`) 작업을 수정하면 `REVIEW_PENDING`으로 되돌린다.** 다시 승인하기 전까지 수행자 목록(`/api/equipments/{id}/skills`)에 나오지 않음

### PATCH /api/skills/{id}  (작업 이름 수정)
```json
{ "title": "필라멘트 교체 (PLA)" }
```
응답: SkillSummary. 상태는 바뀌지 않음

### DELETE /api/skills/{id}
작업 삭제(영상·단계 포함). 본인이 등록한 작업만. 응답 204.
레슨 중이던 수행자는 다음 조회에서 404 → 앱이 "레슨을 불러오지 못했어요"로 처리

### POST /api/skills/{id}/approve
`REVIEW_PENDING` → `APPROVED`. 단계 설명(`instruction`)이 빈 단계가 있으면 400. 응답: Skill

### POST /api/skills/{id}/reanalyze
`FAILED` → `ANALYZING`. 응답: SkillSummary

## 4. 레슨 · 질문 (수행자)

### GET /api/equipments/{equipmentId}/skills
해당 장비의 **승인된** Skill만 `SkillSummary[]`. 레슨을 시작하면 프론트가 `GET /api/skills/{id}`로 단계 전체를 한 번에 받아 둠.

### POST /api/lessons/check  (multipart, 해보기 중 약 2.5초마다)
| 필드 | 값 |
| --- | --- |
| `skillId`, `stepOrder` | 현재 단계 |
| `image` | 현재 카메라 프레임 JPEG |

```json
// 응답 200
{
  "state": "PROGRESSING",   // READY | OBSERVING | CHECKING | PROGRESSING | ALMOST | HOLDING | NOT_STARTED | OUT_OF_VIEW | MANUAL
  "progress": 45,           // 완료 기준(visualCheck.expectedState)까지 0~100
  "message": "잘하고 있어요. 계속해 주세요",  // 카메라 위에 보여 줄 짧은 문구 (없으면 null)
  "target": { "x": 0.28, "y": 0.42, "width": 0.44, "height": 0.22 }  // Visual Target 위치 (못 찾으면 null)
}
```
`target`: 보낸 프레임을 **세로로 바로 세운 사진** 기준 비율(0~1). x·y는 왼쪽 위 모서리. 앱이 카메라 화면 좌표로 바꿔 상자와 이름(단계의 `visualTarget`)을 그린다. 아직 위치를 못 주면 `null`이나 생략 → 앱은 화면 가운데에 기본 표시.
상태 의미: READY 준비(대상 미감지) · OBSERVING 대상 감지 · CHECKING 판단 중 · PROGRESSING 변화 감지 · ALMOST 완료 장면과 유사 · HOLDING 그대로 유지 · NOT_STARTED 작업 전과 같음 · OUT_OF_VIEW 대상이 화면 밖 · MANUAL AI가 판단 불가(직접 확인 필요)

### POST /api/lessons/verify  (multipart, '다 했어요' 버튼)
요청은 `/check`와 같음
```json
{ "result": "PASS", "verifiedBy": "AI", "reason": null }
{ "result": "RETRY", "verifiedBy": "AI", "reason": "UNCONFIRMED" }   // AI가 아직 확인 못 함
{ "result": "RETRY", "verifiedBy": "AI", "reason": "NOT_STARTED" }   // 작업 전과 같음
```
수행자가 결과 시트에서 "맞게 했어요(직접 확인)"를 누르면 프론트에서 통과 처리(서버 호출 없음).

### POST /api/qa  (multipart, AI에게 질문)
| 필드 | 값 |
| --- | --- |
| `skillId`, `stepOrder` | 현재 단계 |
| `question` | 질문 텍스트 |
| `image` | 질문 시점 프레임 (선택) |

```json
// 답할 수 있을 때
{ "answerable": true, "answer": "레버를 끝까지 눌러 필라멘트를 풀어 줘요.",
  "source": { "type": "EXPERT_VIDEO", "stepOrder": 2, "clip": { "startSec": 12, "endSec": 18 } } }
// 승인된 작업 내용에 근거가 없을 때 — 임의로 답하지 않음 (FR-03)
{ "answerable": false, "answer": null, "source": null, "reason": "NO_EVIDENCE" }
// 질문 프레임에서 장비를 찾지 못했을 때 (Figma 4.3-07)
{ "answerable": false, "answer": null, "source": null, "reason": "EQUIPMENT_NOT_FOUND" }
```
`source.type`: `EXPERT_VIDEO`(전수자 영상) | `EXPERT_ANSWER`(전수자 답변) | `MANUAL`(설명서). 목표 응답 시간 10초 이내.

## 5. 도움 요청

### POST /api/help-requests
```json
{ "skillId": "sk-filament", "stepOrder": 3, "question": "필라멘트가 끊겨서 안 빠져요" }
```
응답: HelpRequest (`status: "UNANSWERED"`)

### GET /api/help-requests/mine (수행자) · GET /api/help-requests/received (전수자, 같은 조직)
```json
[{
  "id": "hr-1", "skillId": "sk-filament", "skillTitle": "필라멘트 교체", "equipmentName": "Ender-3 3D 프린터",
  "stepOrder": 3, "question": "...", "requesterName": "이수행",
  "status": "UNANSWERED", "answer": null,
  "createdAt": "2026-11-20T14:30:00+09:00", "answeredAt": null
}]
```

### POST /api/help-requests/{id}/answer
```json
{ "answer": "핀셋으로 끊긴 부분을 잡고 레버를 누른 채 빼 주세요." }
```
응답: HelpRequest (`status: "ANSWERED"`). **이미 답변한 요청에 다시 보내면 답변 수정**(`answeredAt` 갱신). 푸시 알림은 이번 범위에서 제외, 목록에서 상태로 확인.

### PATCH /api/help-requests/{id}  (수행자: 질문 수정)
```json
{ "question": "필라멘트가 노즐 안에서 끊겼어요" }
```
응답: HelpRequest. 이미 답변이 달렸으면 **409 `ALREADY_ANSWERED`**. 요청한 본인만.

### DELETE /api/help-requests/{id}  (내 목록에서 삭제, 응답 204)
| 호출자 | 상태 | 동작 |
| --- | --- | --- |
| 수행자(요청한 본인) | `UNANSWERED` | 요청 취소: 완전히 삭제 → 전수자 목록에서도 사라짐 |
| 수행자(요청한 본인) | `ANSWERED` | 수행자 `mine` 목록에서만 숨김 |
| 전수자 | `ANSWERED` | 전수자 `received` 목록에서만 숨김 |
| 전수자 | `UNANSWERED` | 403 `FORBIDDEN` (답하지 않은 요청은 지울 수 없음) |

## 시드 데이터 요청 (백엔드)

- 조직: `HSU-LAB01` (한성대 메이커랩), 다른 조직 1개(접근 거부 검증용)
- 계정: 전수자 `expert@hsu.ac.kr` / 수행자 `performer@hsu.ac.kr` (비밀번호 `1234`)
- 장비: 위 2종
- 시연용으로 **미리 승인해 둔 Skill**: 3D 프린터 1개, Raspberry Pi 1개
