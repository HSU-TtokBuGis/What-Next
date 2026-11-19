# 관련 사례·연구 조사 (2026-11-14)

What-Next와 같은 문제(전문가 시연 영상 → 단계별 지식 → 현장 작업자가 카메라로 따라 하며 확인·질문)를 다룬 연구와 서비스를 정리했다.
각 항목마다 **What-Next에 가져온 것**과 **가져오지 않은 것**을 함께 적었다.

> 수치는 각 출처가 스스로 보고한 값이고 재검증하지 않았다. 서비스 소개는 대부분 회사 홍보 자료다.

## 1. 연구

| 사례 | 핵심 | What-Next에 반영한 것 | 반영하지 않은 것 |
|---|---|---|---|
| **Vid2Coach** (UT Austin·UC Berkeley, UIST 2025) [1] | how-to 영상에서 Step과 **완료 기준**을 뽑는다. 스마트글라스 카메라로 진행을 지켜보다가, 완료로 보이면 "왜 완료로 봤는지"를 함께 알린다. 시각만으로 판단이 어려우면 **촉각·소리로 확인하라고 안내**한다. | Step마다 `complete / in_progress / mistakes` 기준(v2부터 유지). 시각 판정이 어려운 Step은 `ASSISTED_MANUAL`(기준 문구 + 전수자 완료 장면 + "N초 지켜보세요" 안내)으로 둔다. | BLV(시각장애) 전용 RAG 지침 |
| **ProcAgent** (2026-06, arXiv 2607.24770) [2] | 엣지(Jetson Orin) 단일 기기 절차 안내. **propose-and-verify**: 가벼운 연속 인식이 먼저 후보를 내고, 애매하거나 이탈 가능성이 있을 때만 VLM으로 검증한다. 상징적 task graph와 LLM 대화 agent를 함께 쓴다. | ① 실시간 경로: 클라이언트 motion gate가 후보 순간을 고르고 d1-2B가 검증한다. ② 2회 연속 COMPLETE 확정. ③ Step 그래프(순서)는 Procedure가 맡고, 대화는 Q&A가 맡는다. | 행동 인식 기반 연속 step 추적 (학습 데이터 필요) |
| **AI 작업자 안내 – 조립/분해, ego/exo 영상 + 구조화된 작업 지식** (arXiv 2608.22617) [3] | 전문가 시연 영상을 Step으로 나누고, 현장에서 현재 Step을 인식하며, **해당 Step의 전문가 클립을 다시 보여준다.** | 전수자 영상에서 Step별 **완료 장면·시작 전 장면**을 자동으로 뽑아 수행자 화면에 보여준다(Stage D). | 비디오 모델로 현재 Step 자동 인식 (자동 Step 이동은 하지 않는다는 원칙 유지) |
| **ShowHowTo** (CVPR 2025) [4] | narrated 영상에서 ASR 문장 → LLM이 Step을 요약 → Step마다 keyframe을 연결한다. **ASR 품질이 Step 품질을 좌우한다**(YouTube ASR 대신 WhisperX). | STT = Whisper medium, 단어 단위 시각(E1). 발화 문장을 Step 경계의 1차 근거로 삼는다(`speech_units`). | 이미지 생성 |
| **LUSE / Drop-DTW, StepFormer, DenseStep2M** [5][6] | ASR 문장으로 Step을 제안하고 영상 구간에 정렬한다. 장면 경계·로컬 ASR·프레임을 VLM에 함께 넣는다. 발화 시각은 실제 행동과 어긋날 수 있다. | 발화 구간 관찰 끝 = 다음 발화 시작(최대 +4초). "말한 직후 행동"을 포함한다(v1 실측: 버튼 발화 53.0초 → 실제 누름 53.5~54.5초). **말 없는 대기 구간**(≥6초)은 별도 관찰 단위로 둔다. | 대규모 학습 |
| **HoloAssist** (Microsoft) [7] | 언제 개입할지가 핵심이다. 항상 말하지 않는다. | 범용 AI(`AI_ASSIST`)는 **COMPLETE를 확신할 때만 말한다.** "다르다"고 단정하지 않는다(False Guidance 방지). | 대화형 개입 생성 |
| **위상상관(phase correlation) 기반 영상 안정화** (Cigla, CVPRW 2024 등) [8] | 블록 단위 위상상관으로 전역 이동을 추정한다. 엣지 GPU에서 실시간으로 돈다. | 시간 상태 Step의 window 판정에서 **frame 간 전역 이동을 FFT 위상상관으로 보정한 뒤** ROI 신호를 본다(`temporal.py`). E4: 손떨림을 키운 조건에서 흐름 판별 AUC가 보정 없이 0.55, 보정 후 0.92~0.95. | Kalman 궤적 평활(판정에는 불필요) |

## 2. 서비스 (해외)

| 서비스 | 공개된 기능 | 시사점 |
|---|---|---|
| Strivr **WorkWise** [9] | 1인칭 작업 영상을 단계별 시각 지침(SOP)으로 바꾼다. "인당 30분 미만 촬영". | "영상 한 번 찍으면 매뉴얼"은 이미 시장의 기대치다. 차별점은 **현장 확인 + 질문 → 전수자 답변 → 지식 누적** 루프에 있다. |
| **Poka** [10] | 모바일로 공정을 촬영하면 AI가 작업 지침을 만든다. 작성 시간 77% 단축(자사 발표). | 초안 생성 + 사람 승인 흐름이 표준이다. |
| **Docsie** (2026-01) [11] | 기존 교육 영상에서 Step과 스크린샷 SOP를 자동 생성한다. | keyframe 자동 선택은 기본 기능이다. What-Next는 **손이 없고 멈춘 완료 장면**을 고르는 규칙으로 품질을 올렸다. |
| Innovapptive, Workerbase [12][13] | 영상·음성 → 텍스트 지침. 막히면 영상/음성 도움을 받는다. | 현장 질문 기능은 일반화되는 추세다. |
| Taqtile Manifest [14] | 숙련자 tribal knowledge를 AR 지침으로 만든다. | AR 오버레이는 정확한 위치 추적이 전제다. What-Next는 **좌표를 확신할 때만** 영역을 그린다(v2 Target-Only 원칙 유지). |

## 3. 국내 동향

- **산업통상자원부 숙련기술 디지털화 R&D**: 명장 암묵지를 데이터화하고 AI로 구현한다. 30개 과제, 과제당 16억 원 [15].
  - 실증 과제는 "AI가 추출한 판단 근거를 **숙련자가 검수·교정**"하는 구조다 → What-Next의 전수자 검토·승인 단계와 같다.
- **SK AX** [16]: 현장 대화를 영상·음성으로 기록한다. 생성형 AI로 판단 기준·주의 신호·실패 경험을 정리하고, **RAG 사내 AI로 후배가 질문**하게 한다.
  - What-Next의 Q&A와 같은 방향이다. What-Next는 여기에 **답이 없으면 전수자에게 되묻고 그 답을 지식에 넣는 루프**를 더한다.
- **딥파인 등 스마트글라스 작업 지원** [17]: 설비를 보면 도면이 뜨는 방식이다. 장비 인식 → 지식 표시가 출발점이다.

## 4. 정리: What-Next 설계에 남긴 결정

1. **전수자 쪽은 "초안 자동 생성 + 사람 승인"** — 모든 연구·서비스가 같다. AI 초안을 그대로 공개하지 않는다.
2. **발화가 Step 경계의 1차 근거, 화면이 결과 상태의 근거** — narrated video 연구의 표준 파이프라인이다. v1 Gemini와 E1 Whisper 결과도 이를 지지한다.
3. **실시간 검증은 propose-and-verify + 보수적 확정** — ProcAgent, HoloAssist. 범용 모델은 확신할 때만 말한다.
4. **답이 없을 때 사람에게 넘기는 것** — 특허·고객지원 시스템의 human handoff 패턴이다. What-Next의 고유 가치는 **그 답을 다시 지식으로 쌓는 것**이다.

## 5. 3라운드 추가 조사 (다물체 일반화, 2026-11-14)

| 주제 | 핵심 | What-Next에 반영 |
|---|---|---|
| VLM의 물체 상태 이해 (STATUS Bench, "Do Pre-trained VLMs Encode Object States?") [18][19] | 공개 VLM 대부분이 엄격한 일관성 평가에서 zero-shot 상태 판정이 **우연 수준**. 미세조정이 필요 | E11 결과(d1-2B 새 물체 coverage 0/48)와 일치 → 범용 판정은 "확신할 때만"으로 두고, 기본은 완료 장면 비교 + 직접 확인 |
| zero-shot 절차 실수 감지 (ZeProM, PMD in the wild) [20][21] | 단일 VLM으로 실수 감지·구간 분할. 실제 환경 zero-shot은 우연 수준을 넘기 어렵다는 보고 | 판정 대신 **안내(PiP·완료 장면·위치)** 를 1순위로. 승인 전 자체 검사로 잘못된 '완료'만 막는다 |
| 구조화된 절차 검증 (2026 학위논문) [22] | end-to-end VLM 검증의 한계 → Step 순서·상태를 구조로 확인 | 발화 절 = Step 골격(코드), LLM은 역할 분류·문장만 |
| narration 기반 Step 학습 (distant supervision, 기사-영상 grounding) [23][24] | ASR 문장은 잡음이 많은 약한 지도 신호, 해설(commentary)과 지시가 섞인다 | 절 역할 분류(행동/결과/정보/소개) — 결과 절은 앞 Step의 완료 기준 근거로 |
| 표시등(LED) 카메라 판독 (특허·제품 문서) [25][26] | 위치 고정 → HSV 밝기·색 임계 → 시간 필터. 작은 표시등은 해상도·노출에 민감 | 버즈 표시등은 640px 입력에서 몇 픽셀 → 자동 판정하지 않고 위치 안내 + 직접 확인 |

## 6. 4라운드 광범위 조사 → 적용 설계 (2026-11-14)

### 6.1 누가 무엇을 어떻게 풀었나

| 사례 (분류) | 그들의 문제 → 해결 | 우리 문제 | 적용 결과 |
|---|---|---|---|
| **Vuforia Step Check** (PTC, 상용) [27] | 조립·검사 Step 판정. CAD + 작업자가 준 합격/불합격 예시로 학습, 작업자 결정으로 계속 개선 | 범용 판정 0/52, 수행자 시점 데이터 없음 | **HITL 예시 수집** (확인 → 양성, Step 진입 직후 → 음성) + Step별 승격 검토. 기본 꺼짐 |
| **Retrocausal Pathfinder** (상용) [28] | 시연 영상 몇 개 + Step 라벨로 작업 모델 → 실시간 Step 추적·실수 경고 | 영상 하나로 Step 판정 | **Step별 few-shot 참조 판정** (E14) |
| **DINOv2 참조 유사도 조립 검사** (arXiv 2505.07256) [29] | 미리 분류한 참조 이미지와 코사인 유사도 → 조건이 바뀌어도 재학습 없음 | 같은 문제 | DINOv2 임베딩 + 대상 crop (E14) |
| **SAVA-X** (CVPR 2026) [30] | 외부 시점 시연 vs 1인칭 실행 → Step 오류 판정. 핵심 난제 = 시점·속도 차이, 시점 정렬 모듈 | 전수자/수행자 시점 차이 (E8) | 시점 차이는 **수행자 쪽 데이터로 기준값을 다시 잡아야** 함을 확인 (E14) |
| **VidOSC** (CVPR 2024) [31] | 상태 변화 = 시작/변화 중/끝, 물체 무관 상태 어휘, VLM 의사 라벨 | 완료 기준 | 양성=끝 상태, 음성=시작 상태 참조 구조 |
| **PREGO / TI-PREGO** (CVPR 2024) [32] | 현재 행동 인식 + 절차 순서 예측, 어긋나면 실수 | — | 'Step 진입 직후 = 이 Step 시작 전 = 앞 Step 완료' 라벨 규칙에 순서를 씀 |
| **AssistQ** (ECCV 2022) [33], **Vid2Coach** (UIST 2025) [1] | 질문에 시연 영상의 행동·장면으로 답함 / Step마다 완료 기준, 시각으로 안 되면 다른 감각 안내 | Q&A가 글로만 답함 | **Q&A 답에 전수자 영상 클립** (`clip`) |
| **COIN, BCEA** (conformal 판정 보류) [34][35] | 보정 데이터로 기준값 → 오답률 상한 보장. 답/보류/증거 더 모으기 | 틀린 '완료' 0 유지 | 승격 기준을 **split conformal** (새 음성 오판 ≤ 1/(n+1), 음성 29장 → ≤ 3.3%) |
| **HoloAssist, YETI** [7][36] | 개입 시점은 실수 심각도에 따라. SSIM 장면 변화 + 물체 수 변화로 개입 시점 | 자동 확인 타이밍 | 기존 handheld 장면 안정성 트리거와 같은 원리 (유지) |
| **Augmentir, 국내 명장 암묵지 AI 사업(산업부 480억)** [37][38] | 영상 → 절차서, **사람 검토가 통제 단계** | — | 우리 승인 절차와 같은 설계 (검증) |
| HITL 시각검사 (Rožanec 2023 등) [39] | 불확실 → 사람, 사람 확인 → 라벨, 재학습 시 망각 주의 | — | 참조 집합에 추가만 (재학습 없음 → 망각 없음) |

### 6.2 적용하지 않은 것과 이유
- Gemini Live / 클라우드 실시간 판정: 무료 등급은 rate limit·데이터 정책, v1에서 실시간 경로 지연 과다 → 오프라인 분석·비교 실험용으로만.
- AR 오버레이(Vuforia·VIRNECT·Taqtile): 정확한 3D 추적이 전제 → 모바일 단일 카메라 프로토타입 범위 밖.
- 학습형 cross-view 모델(AE2, CVAR, SAVA-X 학습): 대규모 짝 데이터 필요 → 현재 데이터로 불가.

## 7. 외부 지식(설명서·LLM 일반 지식) 보강 검토 (7라운드, 2026-11-15)

| 조사 | 내용 | 시사점 |
|---|---|---|
| Vid2Coach (UIST 2025) [1] | 영상 Step에 외부 지침을 RAG로 보충 | 외부 지식은 보충용으로 효과 |
| Paprika / 지식 기반 절차 영상 QA [40][41] | wikiHow·지식 그래프를 영상 이해·QA에 결합 | 일반 절차 지식에 도움 |
| 설명서 QA 환각 연구 (삼성 TV 설명서) [42] | 설명서에 없는 질문에서 지어낸 답이 가장 많음 | '근거 없으면 답하지 않음' 필수 |
| 지식 충돌 연구 (FaithfulRAG 등) [43][44] | 출처 충돌 시 모델이 틀린 쪽을 따르기 쉬움, 고정 우선순위 불가 | 전수자 영상 우선 + 충돌 경고 |

실측: Gemini 검색 grounding은 무료 등급에서 사용 불가(429). Gemini 일반 지식은 다이슨 쿨샷 위치를 영상과 반대로 말함.
HP 서버의 "SL-M2030 설명서" 파일이 실제로는 SL-C306x 설명서 → 모델 확인을 코드로 강제.
충돌 검사(LLM)는 삽입한 충돌 5개 중 4개를 잡음 (쿨샷 위치는 놓침) → 안전망일 뿐, 참고는 항상 "전수자 확인 전" 표시.
→ 설계: VLM·Step 생성에는 넣지 않음 / 전수자 검토 제안(승인한 것만 반영) / Q&A는 전수자 근거가 없을 때만 표시된 참고.

## 출처

1. Vid2Coach — https://arxiv.org/abs/2506.00717
2. ProcAgent — https://arxiv.org/pdf/2607.24770
3. AI-based worker guidance in assembly and disassembly — https://arxiv.org/pdf/2608.22617
4. ShowHowTo (CVPR 2025) — https://arxiv.org/pdf/2412.01987
5. StepFormer — https://arxiv.org/pdf/2304.13265
6. DenseStep2M 개요 — https://chatpaper.com/paper/273768
7. HowToDIV / AR 절차 안내 데이터셋(관련 연구 정리 포함) — https://arxiv.org/pdf/2602.01038
8. Efficient Video Stabilization via Partial Block Phase Correlation on Edge GPUs (CVPRW 2024) — https://openaccess.thecvf.com/content/CVPR2024W/EVW/papers/Cigla_Efficient_Video_Stabilization_via_Partial_Block_Phase_Correlation_on_Edge_CVPRW_2024_paper.pdf
9. Strivr WorkWise — https://workwise.strivr.com
10. Poka digital work instructions — https://www.poka.io/en/digital-work-instructions/
11. Docsie (manufacturing SOP from videos) — https://www.docsie.io/blog/articles/workers-already-filming-documentation-you-havent-processed-it/
12. Innovapptive — https://www.innovapptive.com/products/sap-mobile-work-instructions
13. Workerbase AI Knowledge Capture — https://marketplace.workerbase.com/product/AI-Knowledge-Capture
14. Taqtile — https://taqtile.com/webinars/document-tribal-knowledge/
15. 명장 노하우 AI 접목 (2026-07) — https://v.daum.net/v/20260726053115071
16. SK AX, 공장 숙련자 노하우 — https://www.skax.co.kr/company/news-room/ax-now-ai가-공장-숙련자의-노하우도-배울-수-있을까/
17. 딥파인 스마트글라스 AI (2026-04) — https://www.mt.co.kr/future/2026/04/29/2026042916341859752
18. STATUS Bench (object state understanding) — https://arxiv.org/html/2512.03479v2
19. Do Pre-trained Vision-Language Models Encode Object States? — https://www.themoonlight.io/review/do-pre-trained-vision-language-models-encode-object-states
20. ZeProM, zero-shot procedural mistake detection — https://arxiv.org/pdf/2512.01946v1
21. Procedural mistake detection in the wild — https://arxiv.org/pdf/2412.11927v4
22. Post-completion procedural verification (2026 thesis) — https://tesidottorato.depositolegale.it/handle/20.500.14242/369749
23. Learning To Recognize Procedural Activities with Distant Supervision — https://arxiv.org/pdf/2201.10990
24. Learning to Ground Instructional Articles in Videos through Narrations (ICCV 2023) — https://arxiv.org/pdf/2306.03802
25. System and method to detect LEDs and their states in an AR context (US 12,254,665) — https://patentsgazette.uspto.gov/week11/OG/html/1532-3/US12254665-20250318.html
26. IndicatorEye – detecting indicator lights with a camera — https://community.homey.app/t/indicatoreye-detecting-indicator-lights-with-a-camera-and-using-them-in-homey/157357.md
27. PTC Vuforia Step Check — https://www.ptc.com/en/blogs/ar/vuforia-step-check-brings-ai-enhanced-visual-inspection-to-manufacturing
28. Retrocausal Pathfinder — https://www.macnica.com/americas/mai/en/technology/macnica-iot-solutions/pathfinder-by-retrocausal
29. DINOv2 reference similarity for vehicle assembly inspection — https://arxiv.org/pdf/2505.07256v1.pdf
30. SAVA-X (CVPR 2026) — https://arxiv.org/html/2603.12764
31. VidOSC, Learning Object State Changes in Videos (CVPR 2024) — https://vision.cs.utexas.edu/projects/VidOSC
32. PREGO (CVPR 2024) / TI-PREGO — https://arxiv.org/abs/2404.01933 , https://arxiv.org/pdf/2411.02570
33. AssistQ (ECCV 2022) — https://arxiv.org/pdf/2203.04203
34. COIN: selective QA with provable risk guarantees — https://arxiv.org/html/2506.20178v1
35. BCEA: Look Again Before You Abstain — https://arxiv.org/pdf/2606.16667
36. YETI proactive interventions — https://arxiv.org/pdf/2501.09355
37. Augmentir — https://www.augmentir.com/product
38. 명장 노하우 AI 접목, 숙련기술 디지털화 — https://v.daum.net/v/20260726053115071
39. Human in the AI loop for visual inspection — https://arxiv.org/pdf/2307.05508
40. Procedure-aware pretraining (Paprika) — https://arxiv.org/pdf/2303.18230
41. Procedural video QA with external knowledge — https://arxiv.org/pdf/2503.14957v2
42. Manual QA hallucination (Samsung TV manual) — https://arxiv.org/pdf/2502.19545v2
43. FaithfulRAG — https://arxiv.org/pdf/2506.08938
44. Transparent knowledge conflict handling — https://arxiv.org/html/2601.06842
