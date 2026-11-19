# What-Next 모바일 앱 (frontend)

Expo SDK 58 (React Native 0.88). Figma `ai/피그마_UI구성` 화면을 그대로 옮겼고, 기능은 지금 구현된 AI 서버 기능만 쓴다.
판정·통과 확정·안내는 서버가 정하고 앱은 그리기만 한다 (`ai/server/docs/backend_contract.md`).

```text
앱 ──(주소 하나)──▶ backend/ (사용자·북마크·저장한 답변·보낸 도움 요청·내 작업·레슨 기록)
                        └─ /api/* 중계 ──▶ AI 서버 (판정·"여기"·질문·장비 인식·전수자 분석)
```

## 화면 ↔ Figma

| 역할 | 화면 | Figma 원본 | 쓰는 API |
|---|---|---|---|
| 공통 | 앱 시작 · 준비 중 → 역할 선택 → 설정(⚙) | 앱 시작 · 준비 중, Role Card | `/api/v1/health`, `/api/v1/users`, `/api/v1/me` |
| 수행자 | 장비 선택 탭 (카메라로 찾기 + 장비 목록) → 장비 작업 | 비어있음 '장비 작업', 오류 '장비 인식' | `/api/skills`, `/api/recognize` |
| | 레슨 소개 | — (레슨 흐름 진입) | `/api/skills/{id}` |
| | 레슨 · 배우기 (시연 영상 / 사진 대체, 이렇게 되면 완료, 주의·설명서·전수자 설명, 읽어 주기, 북마크) | [NEW] 레슨 · 배우기 · 영상/사진 대체 | `/api/v1/sessions`, `lesson_clip`, `/api/v1/me/bookmarks` |
| | 레슨 · 해보기 (카메라, "여기", 상태 알약 9종, [다 했어요]) | [NEW] 레슨 · 해보기 · 준비/관찰/확인 중/진행/거의/유지/시작 전/시야 주의/직접 확인/완료 확인 로딩 | `/baseline`, `/check`, `/locate` |
| | 결과 · 통과 바텀시트 (AI / 직접 / 마지막) | [NEW] 결과 · 통과 바텀시트 | `confirmed`, `/manual_confirm` |
| | 결과 · 다시 확인 바텀시트 (미확인 / 시작 전 / 직접) | [NEW] 결과 · 다시 확인 바텀시트 | `hint`, `assist` |
| | 레슨 중 질문 시트 (전수자 영상 / 전수자 답변 / 전수자에게 전달됨, 저장하기, 도움 요청) | [NEW] 레슨 중 질문 시트, AI 질문·답변 | `/ask`, `/escalate`, `/answers`, `/api/v1/me/saved-answers` |
| | 레슨 그만두기 모달 | [NEW] 레슨 그만두기 모달 | — |
| | 레슨 완료 | [NEW] 레슨 완료 · 추가 | `/api/v1/me/lesson-runs` |
| | 보관함 (북마크 → 그 단계부터 이어 하기 / 질문·답변) | 비어있음 보관함 | `/api/v1/me/bookmarks`, `/api/v1/me/saved-answers` |
| | 보낸 도움 요청 (답변 대기 / 답변 완료 + 전수자 답) | 비어있음 보낸 도움 요청 | `/api/v1/me/requests` |
| 전수자 | 내 작업 (AI 분석 중 % · 검토 대기 · 승인됨 · 분석 실패 → 다시 분석) | AI 분석 중, 기본 '내 작업' | `/api/v1/works` |
| | 새 작업 → 작업 촬영 / 갤러리 영상, 권한 안내·오류 | 기본 '새 작업'·'작업 촬영', 뒤로가기 '마이크 사용 안내' | camera, image-picker |
| | 촬영 확인·등록 → 업로드 % → AI 분석 시작, 등록하지 않은 영상 모달 | 기본 '촬영 확인·등록', 영상 업로드 중 | `/api/expert/videos` |
| | AI 초안 검토 (완료 기준 경고 → 수정 → 승인) | 기본 'AI 초안 검토', [NEW] 초안 검토 · 완료 기준 경고 | `/api/expert/skills/{id}/review·edits·approve` |
| | 받은 도움 요청 → 답변 | 비어있음 받은 도움 요청 | `/api/expert/requests`, `/answer` |

## 휴대폰에서 실행 (Expo Go)

```powershell
cd What-Next
powershell -ExecutionPolicy Bypass -File frontend\scripts\start_phone.ps1        # 터널 (LTE에서도)
powershell -ExecutionPolicy Bypass -File frontend\scripts\start_phone.ps1 -Lan   # 같은 Wi-Fi
```

1. 휴대폰에 **Expo Go** 설치 (무료).
   - **iPhone**은 터널 주소로 열 때 Expo 계정이 필요하다. 무료 계정으로 PC에서 `cd frontend; npx expo login`을 하고, Expo Go에도 같은 계정으로 로그인한다.
   - 로그인돼 있으면 실행기가 Expo 터널을 쓴다. 아니면 cloudflared 터널을 쓰며, 이때는 Android만 열린다.
2. 위 명령 → AI 서버 창이 따로 열리고(모델 준비 1~2분), 이 창에 QR 코드가 나온다.
3. Android는 Expo Go로, iPhone은 카메라 앱으로 QR 스캔.
4. 서버 주소는 실행기가 앱에 넘겨 준다. 바꾸려면 앱 오른쪽 위 ⚙ → 서버 주소.

처음 설치(한 번): `cd frontend; npm install` · `cd backend` (설치할 것 없음, Node 22.13+).

## 검증

```powershell
cd frontend
npx tsc --noEmit; npx eslint .                 # 타입·린트
node --test "test/*.test.mjs"                  # 화면 규칙 10개 (상태 알약·결과 시트·"여기"·프레임·내 작업)
npx expo export --platform web --output-dir dist
..\ai\.venv\Scripts\python test\e2e\run_e2e.py # 전체 흐름 (헤드리스 Chrome + 가짜 카메라, 화면 28장)
```

E2E는 실제 AI 서버 코드에 가짜 판정(홀수 Step 완료, 짝수 미확인)을 붙여 수행자 레슨 5단계 → 완료 → 보관함·보낸 도움 요청
→ 전수자 내 작업 → 초안 경고·수정·승인 → 받은 도움 요청 답변 → 수행자에게 답 표시까지 조작한다.

## 구현 메모

- 카메라: expo-camera는 프레임 스트림 대신 사진을 찍는다. 한 줄로 세워(겹치지 않게) 찍고 960px JPEG(서버) + 128px 회색(멈춤·추적)을 만든다.
  연속 두 장이 비슷하면 '멈춤' → 자동 확인(0.5 s 간격)·"여기" 찾기(0.9 s 간격). 상자는 `motion_estimator.js`(웹과 같은 코드)로 카메라 이동을 따라간다.
- 웹 빌드는 테스트용이다. expo-image-manipulator 웹은 `resize({height: null})`을 0으로 계산해 가로·세로를 모두 숫자로 준다.
- 글꼴: Noto Sans KR 400·500·700만 (패키지 index는 9개 굵기 × 6 MB). 못 받으면 시스템 글꼴로 계속.
