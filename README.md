<div align="center">

<img src="docs/readme/logo.png" width="110" alt="What-Next 로고">

# What-Next

**전수자의 작업 시범을 단계별 가이드로 바꾸고, 수행자가 휴대폰 카메라로 따라 하며 배우는 앱**

</div>

<br>

<table>
<tr>
<td align="center" width="33%"><img src="docs/readme/expert_record.gif" width="220" alt="전수자 작업 촬영"></td>
<td align="center" width="33%"><img src="docs/readme/expert_review.gif" width="220" alt="AI 초안 검토와 승인"></td>
<td align="center" width="33%"><img src="docs/readme/lesson_jetson.gif" width="220" alt="수행자 레슨"></td>
</tr>
<tr>
<td align="center"><b>작업 촬영</b><br><sub>전수자가 설명하며 작업을 찍는다</sub></td>
<td align="center"><b>단계 생성과 승인</b><br><sub>AI가 단계를 나누고 전수자가 승인한다</sub></td>
<td align="center"><b>단계별 레슨</b><br><sub>수행자가 카메라를 비추며 따라 한다</sub></td>
</tr>
</table>

<br>

## 목차

- [문제 정의](#문제-정의)
- [주요 기능](#주요-기능)
- [사용 방법](#사용-방법)
- [시스템 구성](#시스템-구성)
- [기술 스택](#기술-스택)
- [실행 방법](#실행-방법)
- [팀](#팀)

<br>

## 문제 정의

새로 업무를 맡은 직원이 장비 앞에서 혼자 작업하다 막히면, 전수자의 설명을 다시 확인할 방법이 없어 작업이 멈춘다.

- **수행자** · 교육을 받아도 실제 작업 중에 순서를 잊거나 교육에 없던 상황을 만난다. 전수자가 자리에 없으면 물어볼 곳이 없다.
- **전수자** · 새 직원이 올 때마다 같은 시범을 되풀이한다. 손에 익은 동작과 판단 기준을 글로 정리하기 어렵다.

What-Next는 전수자가 한 번 찍은 시범 영상으로 단계별 레슨을 만들고, 수행자가 작업하는 도중에 단계를 확인하고 질문할 수 있게 한다.

<br>

## 주요 기능

### 1. 작업 촬영과 AI 단계 생성

<table>
<tr>
<td align="center"><img src="docs/readme/expert_record.png" width="180"><br><sub>작업 촬영</sub></td>
<td align="center"><img src="docs/readme/expert_upload.png" width="180"><br><sub>확인 후 업로드</sub></td>
<td align="center"><img src="docs/readme/expert_draft.png" width="180"><br><sub>AI가 정리한 작업 단계</sub></td>
<td align="center"><img src="docs/readme/expert_approve.png" width="180"><br><sub>검토 후 승인</sub></td>
</tr>
</table>

- 장비를 다루며 설명하는 모습을 촬영하거나, 찍어 둔 영상을 갤러리에서 올린다.
- AI가 전수자의 말과 그 시점의 장면을 분석해 한 단계에 한 동작이 되도록 나눈다. 단계마다 할 일, 완료 기준, 전수자가 한 말이 붙는다.
- 전수자가 초안을 고치고 승인해야 수행자에게 공개된다.
- 큰 영상은 나눠서 올리고, 인터넷이 끊긴 채 등록한 영상은 다시 연결되면 자동으로 올라간다.

### 2. 단계별 레슨 (배우기 → 해보기 → 통과)

<table>
<tr>
<td align="center"><img src="docs/readme/performer_learn.png" width="160"><br><sub><b>배우기</b><br>전수자 시연 구간</sub></td>
<td align="center"><img src="docs/readme/performer_try.png" width="160"><br><sub><b>해보기</b><br>카메라로 비추며 작업</sub></td>
<td align="center"><img src="docs/readme/performer_pass.png" width="160"><br><sub><b>통과</b><br>AI가 완료 확인</sub></td>
<td align="center"><img src="docs/readme/performer_compare.png" width="160"><br><sub><b>직접 확인</b><br>완료 장면과 비교</sub></td>
<td align="center"><img src="docs/readme/performer_done.png" width="160"><br><sub><b>레슨 완료</b><br>단계별 기록</sub></td>
</tr>
</table>

- 단계마다 전수자가 시연한 구간의 영상, 전수자의 말, 완료 장면을 먼저 보여 준다.
- 작업 중 휴대폰이 멈출 때마다 AI가 지금 단계를 마쳤는지 확인한다.
- AI가 확실하지 않으면 내 화면과 전수자의 완료 장면을 나란히 보여 주고, 수행자가 직접 확인한다.
- 다음 단계로의 이동은 수행자가 정한다.
- 자주 보는 단계는 북마크할 수 있고, 인터넷이 끊겨도 불러온 단계는 계속 볼 수 있다.

### 3. 장비 인식과 작업 위치 표시

<table>
<tr>
<td align="center" width="50%"><img src="docs/readme/lesson_buds.gif" width="220"><br><sub>카메라로 장비를 알아보고 레슨 시작</sub></td>
<td align="center" width="50%"><img src="docs/readme/target_follow.gif" width="220"><br><sub>물건을 움직여도 위치 표시가 따라감</sub></td>
</tr>
</table>

- 장비를 카메라에 비추면 등록된 장비 중 어느 것인지 알아보고 레슨 목록을 보여 준다. 알아보지 못하면 목록이나 QR로 고른다.
- 지금 단계에서 봐야 할 물건이나 부품의 위치를 카메라 화면에 표시한다. 확실할 때만 표시한다.

### 4. 질문과 답변

<table>
<tr>
<td align="center"><img src="docs/readme/qa_answer.png" width="180"><br><sub>근거와 함께 답변</sub></td>
<td align="center"><img src="docs/readme/qa_to_expert.png" width="180"><br><sub>근거가 없으면 전수자에게 전달</sub></td>
<td align="center"><img src="docs/readme/qa_saved.png" width="180"><br><sub>저장한 질문·답변</sub></td>
</tr>
</table>

- 레슨 중 어느 단계에서든 질문할 수 있다.
- AI는 전수자의 말, 승인된 단계, 전수자의 답변만 근거로 답하고 근거를 함께 보여 준다.
- 근거가 없으면 답을 만들어 내지 않고 전수자에게 질문을 넘긴다.
- 저장한 질문과 답변은 인터넷 없이도 다시 볼 수 있다.

### 5. 도움 요청과 조직 구분

<table>
<tr>
<td align="center"><img src="docs/readme/login.png" width="180"><br><sub>역할과 소속 조직 선택</sub></td>
<td align="center"><img src="docs/readme/expert_inbox.png" width="180"><br><sub>전수자: 받은 도움 요청</sub></td>
<td align="center"><img src="docs/readme/performer_requests.png" width="180"><br><sub>수행자: 보낸 요청과 답변</sub></td>
</tr>
</table>

- 수행자가 도움을 요청하면 같은 조직의 전수자에게, 전수자가 답하면 수행자에게 알림이 간다.
- 전수자의 답변은 저장되어, 같은 질문이 다시 오면 AI가 바로 답한다.
- 한 조직이 올린 작업은 그 조직 사람에게만 보인다.

<br>

## 사용 방법

<table>
<tr>
<td align="center"><b>① 작업 촬영</b><br><sub>전수자</sub></td>
<td align="center">→</td>
<td align="center"><b>② 단계 생성</b><br><sub>AI</sub></td>
<td align="center">→</td>
<td align="center"><b>③ 검토·승인</b><br><sub>전수자</sub></td>
<td align="center">→</td>
<td align="center"><b>④ 단계별 레슨</b><br><sub>수행자</sub></td>
<td align="center">→</td>
<td align="center"><b>⑤ 질문·도움 요청</b><br><sub>수행자 → AI · 전수자</sub></td>
</tr>
</table>

**전수자**

1. 역할을 `업무 전수자`로, 소속 조직을 골라 로그인한다.
2. `새 작업`에서 장비와 작업 이름을 정하고 촬영한다. 찍어 둔 영상은 갤러리에서 올린다.
3. `내 작업`에서 분석이 끝난 초안을 열어 단계를 고치고 승인한다.
4. `도움 요청`에서 수행자가 보낸 질문에 답한다.

**수행자**

1. 역할을 `업무 수행자`로, 소속 조직을 골라 로그인한다.
2. 카메라로 장비를 비추거나 목록·QR에서 장비를 고르고 작업을 선택한다.
3. 단계마다 시연을 보고 `해볼게요`를 눌러 작업한 뒤 `다 했어요`를 누른다.
4. 막히면 `질문`을 누르고, AI가 답하지 못하면 전수자에게 도움을 요청한다.

<br>

## 시스템 구성

**모바일 앱 → 서버 → AI 서버** 순서로 연결된다. 앱은 서버만 호출하고, AI 서버 주소와 접속 키는 서버만 가진다.

| 구성 | 역할 |
|---|---|
| 모바일 앱 | 촬영, 레슨 화면, 질문, 알림, 북마크와 질문·답변 저장 |
| 서버 | 로그인, 조직·역할 구분, 작업 기록, 도움 요청과 알림, AI 서버 연결 |
| AI 서버 | 영상 분석과 단계 생성, 완료 확인, 장비 인식과 위치 표시, 질문 답변 |

```text
What-Next/
├── frontend/   모바일 앱
├── backend/    서버
├── ai/         AI 서버
│   ├── server/   실제 AI 서버
│   └── mock/     그래픽카드 없이 쓰는 개발용 AI 서버
└── docs/readme/  README 이미지
```

자세한 내용: [frontend/README.md](frontend/README.md) · [ai/README.md](ai/README.md) · [AI API 가이드](ai/AI_API_GUIDE.md)

<br>

## 기술 스택

| 구분 | 사용 기술 |
|---|---|
| 모바일 앱 | Expo SDK 58, React Native, TypeScript |
| 서버 | Spring Boot 4.2, Java 21, H2 |
| AI 서버 | Python |
| AI 모델 | Whisper medium (음성 인식), Qwen3-VL-8B (영상 분석), LiquidAI d1-2B (완료 확인), Qwen3.5-2B (질문 답변), Grounding DINO · DINOv2 (장비 인식과 위치 표시), MediaPipe (손 인식) |

AI 모델은 모두 무료 모델이며 그래픽카드 한 장(RTX 3050 8GB)에서 동작한다.

<br>

## 실행 방법

준비물: Node.js, Java 21, Python 3.11 이상, 휴대폰의 Expo Go 앱

**1. AI 서버** (그래픽카드 없이 개발용 서버로 실행)

```powershell
powershell -ExecutionPolicy Bypass -File ai\mock\run_mock.ps1     # Windows
./ai/mock/run_mock.sh                                              # macOS · Linux
```

**2. 서버**

```powershell
cd backend
.\gradlew.bat bootRun --args='--spring.profiles.active=h2file'     # Windows
./gradlew bootRun --args='--spring.profiles.active=h2file'         # macOS · Linux
```

`h2file` 설정을 쓰면 서버를 다시 켜도 데이터가 유지된다. 실제 AI 서버에 연결할 때는 `AI_URL`, `AI_KEY` 값을 지정한다.

**3. 모바일 앱**

```sh
cd frontend
npm install
cp .env.example .env      # EXPO_PUBLIC_API_BASE_URL에 서버 주소 입력 (예: http://192.168.0.10:8080)
npx expo start            # Expo Go로 QR 코드 스캔
```

실제 AI 서버 실행은 [ai/README.md](ai/README.md)를 참고한다.

<br>

## 팀

**똑부기들** · 한성대학교 고급모바일프로그래밍

| 이름 | 역할 |
|---|---|
| 김찬호 | 팀장, AI |
| 신채희 | 백엔드 |
| 유재민 | 백엔드 |
| 허시율 | 프론트엔드 |
