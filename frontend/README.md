# What-Next Frontend (Expo · React Native)

Android · iOS 크로스 플랫폼 앱. 백엔드가 `docs/API.md` 대로 응답하면 모든 화면이 바로 동작합니다.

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

1. 백엔드가 `docs/API.md` 대로 구현되었는지 확인 (오류 응답 `{ code, message }`, 인증 `Authorization: Bearer <token>`)
2. `.env`의 `EXPO_PUBLIC_API_BASE_URL=http://서버PC의IP:8080` — 휴대폰에서는 `localhost`가 휴대폰 자신이라 서버 PC의 IP나 배포 주소를 써야 함
3. HTTP(https 아님) 서버에 붙을 때 iOS Expo Go는 로컬 네트워크 접근 권한을 물어볼 수 있음 → 허용
4. 로그인 테스트 계정·조직 코드·장비는 백엔드 시드 데이터로 준비 (`docs/API.md` 맨 아래 '시드 데이터 요청')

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
  api/        # types(데이터 계약) · contract · remote(서버 호출) · http · config
  components/ # 디자인 시스템 컴포넌트 (Button, TextField, Chip, IconButton, SelectCard, TextLink, Sheet, ConfirmDialog …)
  store/      # 로그인 세션, 단말 저장(북마크·질문답변·임시 저장·이어 하기, 계정별)
  theme/      # 색·글자·간격 토큰 (Figma Design System) · 라이트/다크 모드
docs/API.md   # 백엔드와 맞출 API 명세
```

## 장비 QR

- 수행자 홈 '[QR 코드로 찾기]', 전수자 새 작업 '[QR로 찾기]'에서 스캔
- 인쇄용 QR: `docs/equipment-qr.png` → 장비에 붙이기 (내용 규칙은 `docs/API.md`)
