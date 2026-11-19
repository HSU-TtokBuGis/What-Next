# ai/server 방향 — 전수자·수행자 시나리오를 끝까지 동작시키기

## 0. 왜 server인가

v2는 수행자 Visual Check 한 축을 깊게 팠다(검증 데이터, 승격 gate, 손떨림, iPhone 평가).
하지만 제품 시나리오의 나머지가 비어 있었다.

| 시나리오 단계 | v2 | server |
|---|---|---|
| ① 전수자가 사용 설명 영상을 한 번 찍어 올린다 | 없음 (영상 → Step은 v1 Gemini 실험뿐, v2 Procedure는 사람이 변환) | `POST /api/expert/videos` + 전수자 화면(`/expert`) |
| ② AI 서버가 STT와 프레임을 시간축으로 맞춰 Step을 만든다 | 없음 | Whisper(단어 시각) → 발화·대기 구간 관찰(VLM) → Step 초안 → 코드 검증 → 참고 장면 → capability·spec 자동 생성 |
| ③ 전수자 검토·승인 | 개념만 (`review.status`) | 검토 화면: 지시문·완료 기준·주의 수정, Step 삭제, 승인 차단 규칙 |
| ④ 수행자가 앱을 켜고 물체를 비춰 인식한다 | 없음 (목록 선택) | `POST /api/recognize` (open-vocabulary 검출 + 색 분포 instance 비교) |
| ⑤ 카메라 화면에서 Step별 절차를 안내한다 | 있음 (12 Step, 영역 표시, 완료 장면) | 유지 + 자동 생성 Skill에도 같은 안내 |
| ⑥ Step 완료를 확인한다 | 2/12 자동 (장비별 수작업 spec) | + 범용 AI 보조 확인(AI_ASSIST) 자동 배정, 시간 상태(흐름 멈춤) 자동 확인, deadline 강제 |
| ⑦ 모르면 질문 → 전수자 분석 근거로 답한다 | 없음 ("준비 중" 버튼) | Q&A: 진행 질문 즉시 + 전수자 발화·관찰·Step 근거 검색 + LLM(근거 인용 필수) |
| ⑧ 근거가 없으면 전수자에게 요청 → 답변이 QnA로 쌓인다 | 없음 | 요청함(같은 질문 묶음) → 전수자 답변 → QnA 저장 → 다음 질문부터 즉시 답 + 수행자 알림 |

v2 원본은 수정하지 않았다(`ai/v2/`). server는 v2 코드·데이터·테스트를 복사해(패키지 `whatnext`) 그 위에 쌓았다.
v2 테스트 205개는 server에서도 그대로 통과한다.

## 1. 전체 구조

```text
┌──────────────────────── 전수자 (offline job, 수 분) ────────────────────────┐
 영상 업로드 ─▶ ffprobe / 오디오 추출
            ─▶ STT  Whisper medium (CPU 21 s / 163 s 영상, 단어 시각)           knowledge/transcript.json
            ─▶ 화면 변화 곡선 (4 fps luma diff)
            ─▶ 관찰 단위 = 발화 문장 + 6 s 이상 무발화 대기 구간
            ─▶ Stage A 관찰  단위별 keyframe 4장 → 로컬 Qwen3-VL-8B (또는 Gemini 영상+오디오)  knowledge/observations.json
            ─▶ Stage B 구조화 LLM이 문구만, 시각·sampling·timeout은 코드가               procedure.json (draft)
            ─▶ Stage C 검증  발화 실재(STT 대조), 결과 상태 criteria, 회전 어휘, 누락 발화  report.validation
            ─▶ Stage D 참고 장면 손 없음(MediaPipe) + 멈춤(activity) 프레임 자동 선택     reference_frames/
            ─▶ Stage E capability·spec 범용 AI 확인 / 시간 변화 self-calibration / 수동    specs/, skill.json
 전수자 검토 화면 ─▶ 수정 ─▶ 승인 (error가 있으면 거절) ─▶ 수행자에게 공개
└────────────────────────────────────────────────────────────────────────────┘
┌──────────────────────── 수행자 (실시간) ────────────────────────────────────┐
 사진 1장 ─▶ 장비 인식 (GDINO 장비 이름 + 색 분포)  ─▶ Skill
 Live Camera ─▶ Step 안내 (AI와 무관, 즉시) · 영역 표시 · 전수자 완료 장면
             ─▶ HANDHELD_AUTO motion gate (손떨림 보정, 기본값) ─▶ 사진 1장 check   ─▶ d1-2B ≤ 2 s
             ─▶ 시간 상태 Step: 3 s × 4 fps 묶음 ─▶ 서버 위상상관 보정 + ROI 움직임 ─▶ TemporalGate
 질문 ─▶ Fast Path(진행 질문) ─▶ 근거 검색(Step·발화·관찰·전수자 QnA) ─▶ Qwen3.5-2B 근거 인용 답
     └▶ 근거 없음 ─▶ 전수자 요청 ─▶ 전수자 답변 ─▶ QnA 저장 + 수행자 알림
└────────────────────────────────────────────────────────────────────────────┘
```

## 2. v2에서 바꾼 결정과 이유

| 결정 | 이유 (근거) |
|---|---|
| Visual Check 기본형을 **장비별 수작업 spec → 자동 생성 범용 spec**으로 | 제품 모델("영상만 올리면 된다"). E3: 범용 d1 = FC 0.8%, coverage 30% → '확인됨'만 말하는 보조 역할(AI_ASSIST)에 맞다 |
| 범용 AI의 INCOMPLETE를 "다릅니다"로 표시하지 않음 (`NOT_CONFIRMED`) | E3에서 양성의 70%가 COMPLETE를 받지 못했다 → INCOMPLETE를 그대로 보여 주면 틀린 안내. 우선순위: False COMPLETE > False Guidance |
| 전수자 완료 장면은 **모델 입력이 아니라 사람 비교용** | E3/E3b: 완료 장면을 함께 넣으면 d1·Qwen8B 모두 False COMPLETE 증가 |
| 실시간 판정 모델 = d1-2B, Q&A = Qwen3.5-2B, 전수자 분석 = Qwen3-VL-8B(로컬)/Gemini | `model_review.md`. RTX 3050에서 8B는 판정 1회 4.2 s → 실시간 불가 |
| 실제 경로에 deadline 강제 (d1 1.8 s, GPU 대기 1.5 s → CHECK_BUSY) | v2 실제 경로 timeout 10 s가 설계(≤2 s)와 모순 |
| 시간 상태 = "흐름 관찰 후 멈춤 2회"일 때만 COMPLETE | E4: 추출 전·초반 가는 줄기는 화면이 멈춰 있어 단순 '멈춤'은 False COMPLETE |
| 시간 상태 임계값 = 전수자 영상 self-calibration, 분리 안 되면 자동 확인 배정 안 함 | 사람이 숫자를 넣지 않는다. 승격 gate를 자동화 |
| 깜빡임(표시등) Step은 ASSISTED_MANUAL + "N초 지켜보세요" | E4: 휴대 촬영에서 자동 ROI로 분리 실패 |
| 기본 trigger = HANDHELD_AUTO | `handheld_review.md` |
| 장비 인식 = instance(색 분포), SIFT 폐기 | E5: SIFT 재현율 0.11 (단색 가전), GDINO+색 분포 43/44 |
| Q&A 답은 근거 id 인용 필수, 안전 단어는 근거가 약하면 즉시 전수자 전달 | 근거 밖 답(hallucination) 방지. 전수자가 답하면 그 답이 근거가 된다 |
| 승인 전 Skill은 수행자에게 보이지 않음, 승인 후 수정 불가(새 버전) | 인수인계 지식의 책임 소재 |

## 3. 유지한 v2 원칙

- 원본 데이터·AI 초안 불변: `procedure.draft_ai.json`과 review history를 보존한다.
- Step 이동은 사용자 버튼만 한다(`auto_advance=false`). AI 오류가 나도 COMPLETE로 대신하지 않는다.
- 좌표를 확신할 때만 영역을 그린다(Target-Only). 방향 화살표는 그리지 않는다.
- 정확도·지연·가용성은 따로 기록한다. 늦은 정답은 accuracy PASS + realtime FAIL로 남긴다.

## 4. 남은 일 (우선순위)

0. **전수자가 말하지 않은 기준 보강** (E7) — AI 초안은 발화에 충실해서 "추출구 아래" 같은 암묵적 기준이 빠진다. 그대로 쓰면 범용 확인이 False COMPLETE를 낸다.
   - 검토 화면에서 AI_ASSIST Step의 완료 기준 확인을 필수로 한다.
   - 위치 관계 기준에 기준 물체가 없으면 경고한다.
1. **두 번째 장비로 전 과정 검증** — 범용 정책(FC율)·파이프라인 Step 품질의 일반화 증거. 지금은 네스프레소 1대뿐이다.
2. 실기기 HANDHELD calibration, temporal ROI 크기 정규화.
3. 전수자 검토 화면에서 capability 조정(AI_ASSIST → 수동). 위험 Step에서 AI 확인을 끄기 위해서다.
4. AI_ASSIST 사용 로그(판정 + 사용자 직접 확인) → Step별 샘플 → specialized spec 승격 (Data Flywheel).
5. 표시등 깜빡임: 전수자 영상 표시등 patch template matching + 주기성 특징.
6. 백엔드 연동 (`backend_contract.md`): 인증, 푸시 알림, 저장 정책, Skill 버전 관리.
