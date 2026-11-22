# What-Next Frontend (Expo · React Native)

Android · iOS 크로스 플랫폼 앱. 로그인은 백엔드 자체 API, 그 밖의 기능은 팀 AI 서버 API(`ai/AI_API_GUIDE.md`)를 백엔드 중계로 부릅니다.
어떤 경로를 부르는지와 백엔드에 부탁할 것은 `docs/API.md`에 있어요.

## 실행

```sh
cd frontend
npm install                     # package.json 그대로 설치
cp .env.example .env            # 서버 주소 설정 (아래 '서버 연결')
npx expo start                  # 휴대폰의 Expo Go로 QR 스캔 (같은 Wi-Fi)
```

- 같은 Wi-Fi가 아니거나 학교망에서 연결이 안 되면 `npx expo start --tunnel`
- `.env`를 바꾼 뒤에는 `npx expo start -c`로 캐시를 지우고 다시 시작
- 타입 점검: `npm run typecheck`

## 서버 연결

1. `.env`의 `EXPO_PUBLIC_API_BASE_URL=http://서버PC의IP:8080` (백엔드 주소). 휴대폰에서는 `localhost`가 휴대폰 자신이라 서버 PC의 IP나 배포 주소를 써야 함
2. 백엔드가 로그인(`docs/API.md` §1)과 `/api/*` 중계(§3)를 하는지 확인
3. 백엔드 없이 레슨·전수자 화면만 볼 때: 가짜 AI 서버를 `./ai/mock/run_mock.sh --host 0.0.0.0`으로 켜고 `.env`에 `http://<PC IP>:8800` (로그인은 백엔드가 있어야 함)
4. HTTP(https 아님) 서버에 붙을 때 iOS Expo Go는 로컬 네트워크 접근 권한을 물어볼 수 있음 → 허용
5. 로그인 테스트 계정·조직 코드는 백엔드 시드 데이터로 준비 (`docs/API.md` 맨 아래)

## 구조

```text
app/                         # expo-router 파일 기반 라우팅
  index.tsx                  # 시작: 로그인 → 카메라 권한 → 역할별 홈
  login.tsx                  # S-01 역할·소속 선택 + 로그인
  signup.tsx                 # 회원가입 (로그인 2단계 [회원가입] → 가입 즉시 로그인)
  permission.tsx             # S-02 권한 안내 / S-07 카메라 권한 필요
  identify.tsx               # S-03 카메라 장비 인식 (수행자·전수자 공용)
  scan.tsx                   # S-21 QR 스캔 (수행자·전수자 공용)
  expert/(tabs)/             # 전수자 탭: 내 작업(S-10) · 새 작업(S-11) · 도움 요청(S-17)
  expert/record.tsx          # S-12 작업 촬영
  expert/confirm.tsx         # S-13 촬영 확인·등록 (업로드)
  expert/review/[id].tsx     # S-14 AI 초안 검토 · S-16 승인
  expert/edit-step.tsx       # S-15 단계 편집
  expert/help/[id].tsx       # S-18 요청 상세·추가 답변
  performer/(tabs)/          # 수행자 탭: 장비 선택(S-20) · 보관함(S-27) · 보낸 도움 요청(S-29)
  performer/skills/[equipmentId].tsx   # S-22 작업 선택
  performer/lesson/[skillId].tsx       # S-23 레슨: 배우기 → 해보기 → 결과 (+S-24 질문 시트 · S-25 도움 요청 확인)
  performer/complete.tsx               # S-26 레슨 완료
  performer/qa/[id].tsx                # S-28 저장된 질문·답변
  performer/requests/[id].tsx          # S-30 요청 상세·답변 보기
src/
  api/        # types(화면 데이터) · contract · remote(서버 호출) · ai(AI 서버 응답 → 화면 데이터) · lesson(레슨 세션) · upload(영상 업로드 · 400 MB 넘으면 나눠 올리기) · http · config
  components/ # 디자인 시스템 컴포넌트 (Button, TextField, Chip, IconButton, SelectCard, TextLink, Sheet, ConfirmDialog …)
  hooks/      # 화면 데이터 로딩 · 탭 배지 · 푸시 알림 · 흔들림 감지 등
  lib/        # 푸시 알림(push) · 카메라 사진 정리(frames) · 갤러리 영상 고르기 등
  store/      # 로그인 세션, 단말 저장(북마크·질문답변·임시 저장·이어 하기·숨긴 요청, 계정별). 내 작업 · 보낸 도움 요청은 백엔드가 기록
  theme/      # 색·글자·간격 토큰 (Figma Design System) · 라이트/다크 모드
docs/API.md   # 앱이 부르는 API · 백엔드에 부탁할 것
```

## 푸시 알림

- 로그인하면 이 기기의 Expo 푸시 토큰을 백엔드에 등록하고, 알림을 누르면 역할에 맞는 요청 상세를 연다 (`docs/API.md` 푸시 알림)
- 토큰을 받으려면 `app.json`에 EAS 프로젝트 id(`extra.eas.projectId`)가 필요하다 (`npx eas init`). 없으면 등록만 건너뛰고 앱은 그대로 동작
- 원격 푸시는 iPhone · Android **APK/개발 빌드**에서 받는다 (Android Expo Go와 웹은 SDK 53부터 받지 못함)

## 장비 QR

- 수행자 홈 '[QR 코드로 찾기]', 전수자 새 작업 '[QR로 찾기]'에서 스캔
- 인쇄용 QR: `docs/equipment-qr.png` (가짜 AI 서버의 레슨 장비 4개) → 장비에 붙이기. 내용 규칙은 `docs/API.md`
