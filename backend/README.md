# What-Next 백엔드 (프로토타입)

앱이 아는 주소는 이 서버 하나다. 앱 전용 데이터는 여기서 저장하고, AI 기능은 AI 서버(`ai/server`)로 그대로 중계한다.
판정 값(`confirmed`, `hint`, `assist`, `target_region`)은 바꾸지 않는다.

- Node 22.13+ 내장 기능만 사용 (`node:http`, `node:sqlite`) — 설치할 패키지 없음
- 저장: `backend/data/whatnext.db` (SQLite, git 제외)

```powershell
cd backend
npm start                    # PORT=8900 HOST=0.0.0.0 AI_URL=http://127.0.0.1:8800
npm test                     # 가짜 AI 서버로 9개
```

| 환경 변수 | 기본값 | 설명 |
|---|---|---|
| `AI_URL` | `http://127.0.0.1:8800` | AI 서버 주소. `https://…trycloudflare.com`(팀 공용 진짜 AI 서버)도 된다 |
| `AI_KEY` | (없음) | 공용 AI 서버 접속 키. 있으면 AI 서버로 가는 **모든** 요청에 `X-Access-Key`를 붙인다. 앱에는 보내지 않는다 |
| `LOG_REQUESTS` | (없음) | `1`이면 모든 요청을 한 줄씩 출력한다. 오류 응답(4xx·5xx)은 이 값과 상관없이 항상 `[시각] 상태 메서드 경로 시간 — 이유 (AI 서버)` 형식으로 출력한다 |

GPU 없이 개발할 때는 가짜 AI 서버(`ai/mock`)를 쓴다 — 저장소 맨 위에서 `scripts/dev.ps1` (설명: [docs/TEAM_DEV.md](../docs/TEAM_DEV.md)).
AI 서버가 받고 돌려주는 것: [docs/AI_API_GUIDE.md](../docs/AI_API_GUIDE.md).

## API (`/api/v1/*`, 헤더 `X-User-Id`)

| method | path | 설명 |
|---|---|---|
| GET | `/api/v1/health` | `{ok, ai, ai_error}` — AI 서버 연결 여부. `ai_error`: `AI_KEY`(접속 키 틀림) · `AI_UNAVAILABLE`(연결 안 됨) |
| POST | `/api/v1/users` | `{role: expert\|performer}` → `{user_id, role}` (프로토타입: 로그인 대신 기기별 사용자) |
| GET·PATCH | `/api/v1/me` | 내 정보 · 역할 바꾸기 |
| GET·POST | `/api/v1/me/bookmarks` | 단계 북마크 `{skill_id, step_id, step_index, instruction}` (같은 단계는 한 번) |
| DELETE | `/api/v1/me/bookmarks/{id}` | |
| GET·POST | `/api/v1/me/saved-answers` | 저장한 질문·답변 `{skill_id, step_id, question, answer, source, clip_url}` |
| DELETE | `/api/v1/me/saved-answers/{id}` | |
| GET | `/api/v1/me/requests` | 보낸 도움 요청 + 현재 상태·전수자 답 (AI 서버 요청 목록과 합침) |
| GET·POST | `/api/v1/me/lesson-runs` | 레슨 완료 기록 `{skill_id, duration_sec, records[{step_id, kind: ai\|self}]}` |
| GET | `/api/v1/works` | 전수자 '내 작업': 분석 중(진행률 %·단계 문구) · 검토 대기 · 승인됨 · 분석 실패 |
| POST | `/api/v1/works/{job_id}/retry` | 실패한 분석 다시 하기 |
| POST | `/api/v1/sessions` | `{skill_id, start_step_id?}` — 북마크 단계부터 이어 하기 |

그 밖의 `/api/*`는 AI 서버로 중계한다 (계약: `ai/server/docs/backend_contract.md`). 중계하면서 기록만 덧붙이는 경로:
`POST /api/sessions`(세션 주인), `POST /api/sessions/{sid}/ask|escalate`(전수자에게 간 질문 → 보낸 도움 요청),
`POST /api/expert/videos`(업로드 job → 내 작업). 영상 업로드와 Range 재생은 스트리밍으로 넘긴다. AI 서버가 꺼져 있으면 `502 {code: AI_UNAVAILABLE}`, 공용 서버 접속 키가 틀리면 `502 {code: AI_KEY}`.

## 운영으로 갈 때 바꿀 것

- 인증: `X-User-Id` → 로그인 토큰, 조직(현장)별 Skill 접근
- 푸시 알림: 전수자 답 도착 (지금은 앱이 4~8초마다 확인)
- 영상·화면 보관 정책, Skill 버전 관리 (계약서 §4)
