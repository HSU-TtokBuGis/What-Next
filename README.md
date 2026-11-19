<div align="center">

# What-Next · 왓넥스트

**"다음엔 뭐 하지?"를 AI가 알려 주는 현장 작업 인수인계 앱**

잘 아는 사람이 작업 영상을 **한 번** 찍어 올리면, AI가 단계별 레슨을 만들어요.<br/>
처음 하는 사람은 휴대폰 카메라로 장비를 비추며 **한 단계씩 배우고, AI가 맞게 했는지 확인**해 줘요.

![Expo](https://img.shields.io/badge/Expo-SDK%2058-000020?logo=expo&logoColor=white)
![React Native](https://img.shields.io/badge/React%20Native-0.88-61DAFB?logo=react&logoColor=black)
![Node.js](https://img.shields.io/badge/Node.js-22.13%2B-339933?logo=nodedotjs&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![AI](https://img.shields.io/badge/AI-로컬%20무료%20모델-6B8E23)
![Status](https://img.shields.io/badge/status-개발%20중-yellow)

Hansung University · Advanced Mobile Programming Project · Team **TtokBuGis**

</div>

---

## 목차

- [왜 만들었나요](#왜-만들었나요)
- [화면 미리보기](#화면-미리보기)
- [이렇게 동작해요](#이렇게-동작해요)
- [주요 기능](#주요-기능)
- [기술 스택](#기술-스택)
- [프로젝트 구조](#프로젝트-구조)
- [빠르게 시작하기](#빠르게-시작하기)
- [문서 안내](#문서-안내)
- [업데이트 내역](#업데이트-내역)
- [앞으로 할 일](#앞으로-할-일)

---

## 왜 만들었나요

현장 작업은 **글로 된 매뉴얼만으로는 배우기 어려워요.** "어디를 눌러야 하지?", "이게 다 된 건가?" 같은 질문은 결국 잘 아는 사람이 옆에서 알려 줘야 하죠. 그런데 그 사람이 늘 옆에 있을 수는 없어요.

What-Next는 이 문제를 이렇게 풀어요.

| | 지금까지 | What-Next |
|---|---|---|
| 노하우 기록 | 문서 작성에 시간이 많이 들어요 | 평소처럼 **말하면서 작업 영상 한 번** 찍기 |
| 매뉴얼 만들기 | 사람이 직접 정리해요 | **AI가** 음성과 화면을 분석해 단계별 레슨 초안을 만들고, 전수자가 확인만 해요 |
| 배우기 | 글과 사진을 보며 혼자 따라 해요 | 단계마다 **전수자 시연 영상 → 직접 해 보기 → AI 확인** |
| 막혔을 때 | 물어볼 사람을 찾아요 | AI가 전수자 영상·설명서를 근거로 답하고, 모르면 **전수자에게 질문을 넘겨요** |

> 📌 **전수자** = 일을 잘 아는 사람(가르치는 쪽) · **수행자** = 처음 하는 사람(배우는 쪽)

---

## 화면 미리보기

<table>
  <tr>
    <td align="center"><img src="docs/images/performer_learn.jpg" width="200" alt="레슨 배우기"/><br/><b>배우기</b><br/><sub>전수자 시연 영상과 완료 기준</sub></td>
    <td align="center"><img src="docs/images/performer_try_pass.jpg" width="200" alt="해보기 통과"/><br/><b>해보기 → 통과</b><br/><sub>"여기" 표시와 AI 확인</sub></td>
    <td align="center"><img src="docs/images/performer_qa.jpg" width="200" alt="AI에게 질문"/><br/><b>AI에게 질문</b><br/><sub>답 + 근거 영상 구간</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/performer_done.jpg" width="200" alt="레슨 완료"/><br/><b>레슨 완료</b><br/><sub>단계별 기록</sub></td>
    <td align="center"><img src="docs/images/expert_works.jpg" width="200" alt="전수자 내 작업"/><br/><b>전수자 · 내 작업</b><br/><sub>분석 중 · 검토 대기 · 승인됨</sub></td>
    <td align="center"><img src="docs/images/expert_review.jpg" width="200" alt="AI 초안 검토"/><br/><b>전수자 · AI 초안 검토</b><br/><sub>완료 기준 경고와 수정</sub></td>
  </tr>
</table>

<sub>실제 앱 화면이에요 (앱 자동 테스트가 찍은 화면).</sub>

---

## 이렇게 동작해요

```mermaid
flowchart LR
  subgraph E["👷 전수자"]
    E1[작업 영상 촬영·업로드] --> E2[AI 초안 검토·수정] --> E3[승인]
  end
  subgraph AI["🤖 AI"]
    A1[음성 인식 + 화면 분석<br/>→ 단계별 레슨 초안]
    A2[단계 완료 확인<br/>'여기' 위치 표시]
    A3[질문 답변<br/>근거: 전수자 영상·설명서]
  end
  subgraph P["🙋 수행자"]
    P1[장비를 비춰 레슨 찾기] --> P2[배우기 → 해보기 → 통과] --> P3[다음 단계]
  end
  E1 --> A1 --> E2
  E3 --> P1
  P2 <--> A2
  P2 -. 막히면 질문 .-> A3
  A3 -. 답 없으면 .-> E4[전수자에게 질문 전달] -. 답변이 지식으로 쌓임 .-> A3
```

1. **전수자**가 작업하면서 설명하는 영상을 한 번 찍어 올려요.
2. **AI**가 음성과 화면을 시간 순서대로 맞춰 "어떤 단계가 있고, 어떻게 되면 완료인지" 초안을 만들어요.
3. **전수자**가 초안을 확인하고 고쳐서 승인하면, 수행자에게 레슨이 공개돼요.
4. **수행자**는 장비를 비추고 단계마다 시연 영상을 본 뒤 직접 해 봐요. AI가 카메라 화면을 보고 **맞게 끝냈는지 확인**해요.
5. 모르는 게 있으면 질문해요. AI가 답하지 못하면 전수자에게 넘어가고, 전수자의 답은 **다음부터 AI가 바로 답하는 지식**이 돼요.

---

## 주요 기능

### 👷 전수자

- 🎥 **영상 한 번으로 레슨 만들기**: 촬영·업로드하면 AI가 단계, 완료 기준, 주의사항, 시연 구간을 자동으로 정리해요
- 📊 **분석 진행률**: "음성 인식 중 → 영상 관찰 중 → 단계 초안 작성 중 …"을 실시간으로 보여 줘요
- ✍️ **AI 초안 검토·수정**: 헷갈리는 완료 기준(예: "화면 왼쪽", 조건 여러 개)은 AI가 경고해 줘요
- ✅ **승인**: 승인한 레슨만 수행자에게 보여요. AI가 만든 원본 초안은 따로 보관해요
- 💬 **도움 요청에 답하기**: 답은 지식으로 쌓여 같은 질문에 AI가 바로 답해요

### 🙋 수행자

- 📷 **장비 비춰서 레슨 찾기**: 카메라로 장비를 알아봐요 (목록에서 골라도 돼요)
- 📖 **배우기 → 해보기 → 통과**: 단계마다 전수자 시연 영상을 보고, 직접 해 보고, 통과해요
- 🤖 **AI 완료 확인**: 카메라 화면을 보고 "거의 됐어요 / 진행 중이에요 / 작업 전과 같아요"를 실시간으로 알려 줘요. **확신할 때만** 통과시켜요
- 📍 **"여기" 표시**: 지금 단계에서 다룰 곳을 카메라 화면 위에 표시해요
- ❓ **AI에게 질문**: 근거(전수자 영상 구간·설명서)와 함께 답해요. 모르면 전수자에게 자동으로 넘겨요
- ⭐ **북마크·저장한 답·보낸 도움 요청·레슨 기록**

### 🧠 AI (모두 무료 모델, GPU 한 장으로 동작)

| 기능 | 성능 (실제 측정) |
|---|---|
| 영상 → 단계 초안 | 단계 구조 정확도 **1.0** (정답 단계 대비 precision) |
| 단계 완료 확인 | 하지 않았는데 통과 **0/68**, 서버 판정 **0.18초** |
| "여기" 위치 | 맞음 **202** / 잘못 **4** (평가 세트 6개) |
| 장비 인식 | 독립 iPhone 사진 **104/104** |
| 질문 답변 | 지어낸 답 **0**, 답이 없는 질문은 전수자에게 **24/24** |

자세한 알고리즘·모델·실험 과정은 [ai/README.md](ai/README.md)에 있어요.

---

## 기술 스택

| 영역 | 기술 |
|---|---|
| 📱 앱 (`frontend/`) | Expo SDK 58 · React Native 0.88 · TypeScript · expo-camera |
| 🖥️ 백엔드 (`backend/`) | Node.js 22 내장 기능만 (`node:http`, `node:sqlite`) · 설치할 패키지 없음 |
| 🤖 AI 서버 (`ai/server/`) | Python · llama.cpp · d1-2B(완료 판정) · Qwen3.5-2B(질문 답) · Qwen3-VL-8B(영상 분석) · faster-whisper(음성 인식) · Grounding DINO · DINOv2 · MediaPipe |
| 🧪 가짜 AI 서버 (`ai/mock/`) | 진짜 서버 코드 + 시나리오 부품 · numpy · pillow · opencv (GPU 없음) |
| 🔗 팀 공용 서버 | cloudflared 터널 + 접속 키 |

---

## 프로젝트 구조

```text
What-Next/
├── frontend/        📱 모바일 앱 (Expo)
├── backend/         🖥️ 앱 백엔드 — 사용자·북마크·기록 저장, AI 서버 중계
├── ai/
│   ├── server/      🤖 진짜 AI 서버 (GPU)
│   ├── mock/        🧪 가짜 AI 서버 (GPU 없이 개발용, 응답 형식은 진짜와 같음)
│   └── scripts/     🔗 팀 공용 AI 서버 실행기
├── docs/            📚 팀 개발 방법, AI API 가이드
├── scripts/         ▶️ 팀원 실행기 (dev.ps1 / dev.sh)
└── README.md
```

```text
앱 ──▶ 백엔드 :8900 ──▶ AI 서버 :8800
       /api/v1/*  백엔드가 직접 처리 (사용자·북마크·기록)
       /api/*     AI 서버로 그대로 중계 (판정·"여기"·질문·인식·영상 분석)
```

---

## 빠르게 시작하기

### 준비물

| 필요한 것 | 버전 |
|---|---|
| Node.js | 22.13 이상 |
| Python | 3.11 이상 (가짜 AI 서버용) |
| Expo Go | 휴대폰 앱 (Play 스토어 / App Store) |

**GPU는 필요 없어요.** 평소에는 가짜 AI 서버로 개발해요.

### 1. 받기

```bash
git clone https://github.com/HSU-TtokBuGis/What-Next.git
cd What-Next
cd frontend && npm install && cd ..
```

### 2. 가짜 AI 서버 + 백엔드 켜기

```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1          # Windows
```
```bash
./scripts/dev.sh                                                  # macOS · Linux
```

처음 한 번은 필요한 패키지를 자동으로 설치해요. 아래처럼 나오면 준비 완료예요.

```text
가짜 AI 서버  http://127.0.0.1:8800
백엔드       http://127.0.0.1:8900   (AI 연결됨)
```

### 3. 앱 보기

| 방법 | 명령 |
|---|---|
| 🌐 브라우저 (가장 빠름) | `cd frontend` → `npx expo start --web` → `http://localhost:8081/?api=http://127.0.0.1:8900` |
| 📱 휴대폰 | `scripts\dev.ps1 -Expo` (macOS: `./scripts/dev.sh --expo`) → QR 스캔 (PC와 **같은 Wi-Fi**) |

### 4. 진짜 AI로 시험하기 (통합 테스트·시연)

AI 담당이 공용 서버를 열고 주소와 키를 보내 주면, 아래처럼 연결해요.

```powershell
scripts\dev.ps1 -Ai https://xxxx.trycloudflare.com -AiKey <키>
```

막히면 [docs/TEAM_DEV.md의 문제 해결](docs/TEAM_DEV.md#7-문제-해결)을 보세요.

---

## 문서 안내

| 나는 | 읽을 문서 |
|---|---|
| 처음 왔어요 / 실행 방법 | [docs/TEAM_DEV.md](docs/TEAM_DEV.md) |
| 📱 앱 개발 | [frontend/README.md](frontend/README.md) → [docs/AI_API_GUIDE.md](docs/AI_API_GUIDE.md) → [Figma 화면별로 가짜 서버에서 보는 법](ai/mock/README.md#3-figma-화면별로-보는-법) |
| 🖥️ 백엔드 개발 | [backend/README.md](backend/README.md) → [docs/AI_API_GUIDE.md](docs/AI_API_GUIDE.md) |
| 🤖 AI가 어떻게 동작하는지 | [ai/README.md](ai/README.md) (알고리즘·모델·성능·앱 연동 흐름) |
| 🧪 가짜 AI 서버 | [ai/mock/README.md](ai/mock/README.md) |
| 🔧 진짜 AI 서버 (AI 담당) | [ai/server/README.md](ai/server/README.md) |

---

## 업데이트 내역

### 2026-11-19 — 팀 개발 준비 · 품질 점검
- 🧪 **가짜 AI 서버** 추가: GPU 없이 앱 전체 기능 개발 가능. 진짜 서버와 응답 형식 자동 비교(요청 59개, 차이 0)
- 🔗 **팀 공용 AI 서버**: cloudflared 터널 + 접속 키로 팀원이 진짜 AI에 연결
- ✅ **Figma 화면 상태 44개 자동 점검**, 앱 전체 흐름 자동 테스트
- 🪵 잘못된 요청은 백엔드·AI 서버 창에 한 줄씩 기록 (팀원이 원인을 바로 볼 수 있게)
- 📚 팀 개발 설명서, AI API 가이드, AI 파트 README 정리

### 2026-11-18 — 모바일 앱 · 휴대폰 시연
- 📱 Figma 디자인대로 **Expo 앱**과 **앱 백엔드** 완성 (수행자 레슨·질문·보관함, 전수자 내 작업·촬영·초안 검토·도움 요청 답변)
- 📍 휴대폰 시연에서 "여기"가 물체 옆에 그려지던 문제 해결 (잘못 22 → 4)
- 💬 "이거 어떻게 해요?" 같은 추천 질문에 바로 답하기 (0/6 → 6/6)

### 2026-11-15 ~ 17 — 레슨 모드 · 실시간 정확도
- 📖 **레슨 모드**(배우기 → 해보기 → 통과) 도입, '작업 전' 화면 비교로 AI 확인률 13% → 56%
- 📍 "여기" 작업 위치 표시, 다른 장소에서도 물체 단위로 찾기 (4 → 22/23)
- 🗣️ 손 없이 쓰기, 음성 질문, 안내 읽어 주기
- 🧪 영상 4개 × 모델 7종 비교로 기본 모델 구성 확정

### 2026-11-14 — 전수자 → 수행자 시나리오 연결
- 🎥 영상 업로드 → AI 초안 → 검토·승인 → 장비 인식 → 단계 확인 → 질문 → 전수자 답변까지 연결
- 🔌 여러 장비로 확장 (네스프레소 · 다이슨 드라이기 · 삼성 버즈 · 삼성 프린터)

### 2026-11-03 ~ 13 — 실시간 판정 구조 설계 (v2)
- 단계 상태 5가지, 2초 시간 제한, 손떨림 보정 자동 관찰 등 실시간 판정 구조 설계

### 2026-10 ~ 11-03 — 첫 실험 (v1)
- 작업 영상에서 단계를 뽑을 수 있는지 로컬 모델과 클라우드 모델 비교, 수행자 시제품
- 2026-10-04 저장소 시작, 프로젝트 구조 초기화

---

## 앞으로 할 일

- [ ] 로그인·조직(현장)별 레슨 관리 (지금은 기기별 사용자)
- [ ] 전수자 답변 도착 푸시 알림 (지금은 앱이 몇 초마다 확인)
- [ ] 전수자 화면에서 설명서 내용 승인
- [ ] 처음 보는 장비에서 AI 완료 확인 정확도 높이기 (현장 사용 기록 활용)
- [ ] 레슨 버전 관리

---

<div align="center">

**Team TtokBuGis** · Hansung University · Advanced Mobile Programming Project

</div>
