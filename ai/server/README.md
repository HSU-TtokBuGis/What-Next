# 진짜 AI 서버 (`ai/server`)

> 앱이 실제로 쓰는 AI 서버예요. 전수자 영상 분석, 단계 완료 판정, "여기" 작업 위치, 장비 인식, 질문 답변이 모두 여기 있어요.
> 예전 이름은 `v2_branch`였어요. 2차 설계 실험(v2)의 코드를 바탕으로 **전수자 → 수행자 시나리오 전체가 동작하도록** 이어 만들었어요. (v1·v2 실험 결과 요약: [../README.md §7](../README.md#7-v1--v2--server-이렇게-발전했어요))

| 이런 걸 찾는다면 | 여기를 보세요 |
|---|---|
| AI 파트 전체 소개 (알고리즘·모델·성능·발전 과정·앱 연동 흐름) | [../README.md](../README.md) |
| GPU 없이 개발하기 (가짜 AI 서버) | [../mock/README.md](../mock/README.md) |
| API 요청·응답 (프론트·백엔드용) | [docs/AI_API_GUIDE.md](../../docs/AI_API_GUIDE.md) |
| 이 서버를 켜고, 고치고, 실험하기 | **이 문서** |

```text
전수자: 작업 영상 1번 촬영·업로드 → AI가 음성과 화면을 시간축으로 맞춰 단계 초안 생성 → 검토·수정 → 승인
수행자: 장비를 비춰 인식 → 카메라 화면에서 단계별 안내 → AI가 완료 확인 → 모르면 질문
        → 전수자 영상·설명서 근거로 답 / 근거가 없으면 전수자에게 요청 → 전수자 답이 지식으로 쌓임
```

---

## 목차

1. [폴더 구조](#1-폴더-구조)
2. [처음 준비하기 (새 GPU PC)](#2-처음-준비하기-새-gpu-pc)
3. [실행하기](#3-실행하기)
4. [코드 안내](#4-코드-안내)
5. [데이터와 저장소](#5-데이터와-저장소)
6. [테스트](#6-테스트)
7. [실험하기](#7-실험하기)
8. [라운드별 기록](#8-라운드별-기록)

---

## 1. 폴더 구조

```text
server/
├─ whatnext/          서버 코드 (Python 패키지)
│  ├─ expert/            전수자: 영상 → 레슨 초안 → 검토·승인
│  ├─ verifiers/         완료 판정기 (범용 선택지 판정, 시간 상태, 자기 보정 …)
│  └─ static/            웹 시험 화면 (수행자 learn.html, 전수자 expert.html)
├─ scripts/           서버·모델 실행기, 전수자 분석 CLI, 실험 스크립트(exp_*)
├─ data/              레슨·평가 세트·설명서 (일부만 git에 올라가요, §5)
├─ docs/              라운드별 실험 기록, 설계 결정, 백엔드 계약
├─ tests/             Python 278개 + js/ 48개 (GPU·네트워크 없이)
├─ runs/              실행 결과·로그 (git 제외)
└─ requirements.txt   Python 패키지 목록
```

---

## 2. 처음 준비하기 (새 GPU PC)

팀원은 이 과정이 필요 없어요. **가짜 AI 서버**([../mock/](../mock/))를 쓰면 돼요.

1. **Python 3.13 가상환경**을 `ai/.venv`에 만들고 패키지를 설치해요. torch는 CUDA 빌드로 설치해요.
   ```powershell
   cd ai
   python -m venv .venv
   .\.venv\Scripts\python -m pip install torch==2.14.1 torchvision==0.29.1 --index-url https://download.pytorch.org/whl/cu126
   .\.venv\Scripts\python -m pip install -r server/requirements.txt
   ```
2. **ffmpeg·ffprobe**가 PATH에 있어야 해요(영상 자르기, 소리 뽑기).
3. **llama.cpp** Windows CUDA 빌드 `b11960`을 `ai/runtime/llama-b11960/`에 풀어 둬요.
4. **모델 파일**을 `ai/models/` 아래에 폴더 이름 그대로 둬요.

| 폴더 | 용도 | 꼭 필요한가요 |
|---|---|---|
| `d1-2b/` (`d1-2B-Q8_0.gguf` + mmproj) | 실시간 완료 판정, 질문 답할 수 있나 판정 | ✅ |
| `qwen3.5-2b/` (`Qwen3.5-2B-Q4_K_M.gguf` + mmproj) | 질문 답 작성 | ✅ (`--qa-llm local`) |
| `qwen3-vl-8b/` (`Qwen3VL-8B-Instruct-Q4_K_M.gguf` + mmproj) | 전수자 영상 분석 | ✅ (영상 분석을 할 때) |
| `grounding-dino-tiny/` (HF 형식) | 장비·물체 찾기 | ✅ |
| `dinov2-base/`, `dinov2-small/` (HF 형식) | "여기" 매칭, 작업 전 대비 변화, 장비 인식 | 권장 (없으면 그 기능이 약해지거나 꺼져요) |
| `mediapipe-hand-landmarker/` | 손 없는 완료 장면 고르기 | 권장 |
| `lfm3-vl-2b/` | `--preset gpu8` 두 번째 의견 | 선택 |
| `multilingual-e5-small/` | 질문을 뜻으로 검색 | 선택 |

정확한 파일 이름과 포트는 [scripts/model_server.py](scripts/model_server.py)의 `MODELS`에 있어요. 선택 패키지 `kiwipiepy`(한국어 형태소)가 없으면 그 기능만 자동으로 빠져요.

---

## 3. 실행하기

### 3-1. 자주 쓰는 명령 (`ai/`에서)

```powershell
# 혼자 쓰기: 통합 서버 + 실시간 모델 (d1-2B, Qwen3.5-2B, Grounding DINO, DINOv2)
.\.venv\Scripts\python server/scripts/whatnext_server.py --start-models
#   수행자 웹 시험 화면 http://127.0.0.1:8800/   ·   전수자 http://127.0.0.1:8800/expert

# 팀 공용 서버: 접속 키 + cloudflared 터널. 끝에 나오는 AI_URL·AI_KEY를 팀에 보내요
powershell -ExecutionPolicy Bypass -File scripts\start_shared_ai.ps1

# 휴대폰 앱까지 한 번에 (AI 서버 + 백엔드 + Expo Go)
powershell -ExecutionPolicy Bypass -File ..\frontend\scripts\start_phone.ps1

# 시연·테스트용 저장소 만들기 (레슨 4개 승인 + 설명서 제안 승인)
.\.venv\Scripts\python server/scripts/prepare_mobile_store.py --store server/runs/mobile_store [--reset]

# 전수자 영상 분석만 (CLI)
.\.venv\Scripts\python server/scripts/expert_pipeline.py --video test/inputs/test1_nespressoMachine.mp4 `
    --skill-id nespresso_auto --title "네스프레소 캡슐 커피 추출" --equipment "커피 머신" --observer local --structurer llm
```

GPU가 8 GB라서 서버는 **실시간 모델과 전수자 분석 모델(Qwen3-VL-8B)을 번갈아 띄워요.** 분석하는 동안에는 수행자 판정이 `CHECK_BUSY`로 안전하게 실패하고, 레슨 안내는 계속돼요. 서버를 어떻게 끄든 모델 프로세스(llama-server)도 같이 꺼지고, 다음에 켤 때 남은 것도 정리해요.

### 3-2. `whatnext_server.py` 옵션

| 옵션 | 기본값 | 설명 |
|---|---|---|
| `--host`, `--port` | 127.0.0.1, 8800 | 휴대폰에서 직접 붙을 때는 `--host 0.0.0.0` |
| `--start-models` | 끔 | llama-server 모델을 서버가 직접 띄워요. 없으면 이미 떠 있는 모델을 써요 |
| `--store` | `server/data/store` | 레슨·질문·작업을 저장할 폴더. 시연할 때는 `prepare_mobile_store.py`로 만든 폴더를 써요 |
| `--access-key` | 환경 변수 `WHATNEXT_ACCESS_KEY` | 공용 서버 접속 키. 설정하면 `X-Access-Key`가 맞는 요청만 받아요 |
| `--experiment-log [폴더]` | 끔 | 판정·질문 기록(JSONL)을 남겨요 |
| `--save-frames` | 끔 | 기록에 판정한 화면(jpg)도 저장해요. 실기기 결과를 다시 돌려 볼 수 있어요 (참가자 동의 필요) |
| `--qa-llm` | `local` | 질문 답 작성 모델: `local`(Qwen3.5-2B) · `lfm3` · `gemini` · `none` |
| `--selfcal` | `on` | 작업 전 화면 대비 변화로 판정을 돕는 자기 보정 |
| `--target-match` | `on` | "여기" 작업 위치 표시 |
| `--preset gpu8` | `none` | 8 GB 권장 구성: d1 + LFM3 두 모델 합의 판정 + LFM3 질문 답 |
| `--second-opinion lfm3` | `none` | 두 번째 의견 판정 (d1 + LFM3-VL-2B) |
| `--expert-vlm` | `qwen8b` | 전수자 분석 모델. `gemini`면 GPU 교체가 없어 분석 중에도 판정이 계속돼요 (`ai/.env`에 `GEMINI_API_KEY`) |
| `--expert-observer` | `local` | 관찰 단계: `local` · `gemini` · `replay`(저장된 관찰 재사용) |
| `--https` | 끔 | 자체 서명 인증서로 HTTPS (같은 Wi-Fi 휴대폰 브라우저 카메라용) |
| `--collect-examples`, `--qa-glossary`, `--qa-manual-reference` | 끔 | 실험용 (현장 예시 수집, 용어 사전, 승인 안 된 설명서 참고) |

---

## 4. 코드 안내

### 4-1. 큰 그림

| 파일 | 하는 일 |
|---|---|
| [whatnext/app.py](whatnext/app.py) | **서버 앱.** 전수자·수행자 API를 한곳에 모아요. 라우트 목록은 `WhatNextApp.routes()` |
| [whatnext/performer_api.py](whatnext/performer_api.py) | HTTP 서버, 요청 크기 제한, 접속 키 검사, 오류 형식 |
| [whatnext/performer.py](whatnext/performer.py) | 수행자 세션: view, 판정 흐름, **통과 확정(`confirmed`)·잘못된 행동 안내(`hint`)·AI 참고 의견(`assist`)** |
| [whatnext/target_match.py](whatnext/target_match.py) | "여기" 작업 위치 (특징점 → DINOv2 → 주변 특징점 → 물체 단위) |
| [whatnext/recognition.py](whatnext/recognition.py) | 장비 인식 (Grounding DINO + 색 분포 + DINOv2) |
| [whatnext/qa.py](whatnext/qa.py) · [knowledge.py](whatnext/knowledge.py) | 질문 답변: 바로 답, 근거 검색, 답할 수 있나 판정, 전수자 요청·답변 |
| [whatnext/store.py](whatnext/store.py) | 파일 저장소 (레슨·질문·작업) |
| [whatnext/llm.py](whatnext/llm.py) | 모델 호출 (llama-server OpenAI 호환 / Gemini REST / 시험용 가짜) |
| [whatnext/temporal.py](whatnext/temporal.py) | 위상상관 손떨림 보정, 작업 위치 움직임 신호 |

### 4-2. 전수자 (`whatnext/expert/`)

| 파일 | 하는 일 |
|---|---|
| `pipeline.py` | 분석 전체 순서와 작업(job) 진행률 |
| `media.py` · `stt.py` | ffprobe·소리·프레임·화면 변화 곡선 / Whisper 음성 인식 (단어 시각) |
| `observe.py` · `structure.py` | Stage A 관찰 / Stage B 단계 초안 (단계 목록은 코드, 문장은 LLM) |
| `validate.py` | Stage C 근거 검증, 완료 기준 경고(`VIEWPOINT`, `MULTI`) |
| `references.py` · `capability.py` · `calibrate.py` | Stage D 완료 장면 고르기 / Stage E 확인 방식 정하기 / 기다리는 단계 기준값 자동 맞춤 |
| `targets.py` · `recog_enroll.py` · `refine.py` | "여기" 영역 제안 / 인식용 사진 등록 / 완료 장면으로 기준 다듬기 |
| `review.py` · `selftest.py` | 검토 화면 데이터·고치기·승인 / 승인 전 자체 검사 |
| `manual.py` · `knowledge_extras.py` | 설명서 PDF 읽기·제안 / 예상 질문(FAQ)·용어 사전 |

### 4-3. 판정기 (`whatnext/verifiers/`)

| 파일 | 하는 일 |
|---|---|
| `reference_compare.py` (`CriteriaChoiceVerifier`) · `choice_models.py` | **범용 판정** (`criteria_choice`): d1-2B에 완료 기준과 선택지(완료/진행 중/아직/안 보임)를 주고 확률을 받아요. 자동 생성 레슨이 모두 이걸 써요 |
| `temporal_roi.py` | 기다리는 단계: 사진 묶음 + 손떨림 보정 + "움직였다가 멈춤" |
| `selfcal.py` | 자기 보정: 작업 전 화면과 전수자 완료 장면 사이에서 지금 화면이 어디에 가까운가 (DINOv2) |
| `second_opinion.py` | 두 번째 의견 (LFM3-VL-2B) |
| `router.py` · `spec.py` | 단계마다 어떤 판정기를 쓸지, 판정 결과 형식 |
| 나머지 | v2 실험에서 온 판정기 (`focus_area_choice`, 위치 관계, 물체 있음 등). 예전 방식 레슨이 써요 |

---

## 5. 데이터와 저장소

| 폴더 | 내용 | git |
|---|---|---|
| `data/store/skills/` | 자동 생성 레슨. **시연 레슨 4개**(`buds_auto`, `nespresso_auto`, `printer_auto`, `dyson_auto`)만 올려요. 가짜 서버·앱 E2E·공용 서버가 이걸로 시작해요 | 4개만 (작업 파일 `work/` 제외) |
| `data/skills/` | 예전 방식 레슨(`nespresso_coffee`) + 지식 | ✅ |
| `data/eval/`, `data/benchmark/`, `data/dev/` | 평가 세트 (정답 단계, 질문 세트, 판정용 사진 목록) | ✅ (사진 원본 일부 제외) |
| `data/procedures/`, `data/verification_specs/` | v2에서 온 절차·판정 기준 | ✅ |
| `data/uploads/` | 업로드된 전수자 영상 | ❌ |
| `runs/` | 실행 결과, 로그, 시연 저장소(`mobile_store`, `team_store`) | ❌ |

레슨 하나의 폴더는 이렇게 생겼어요.

```text
skills/buds_auto/
├─ skill.json              레슨 정보, 단계별 확인 방식, "여기" 영역, 승인 상태
├─ procedure.json          단계 (안내, 완료 기준, 주의, 근거 시각)
├─ procedure.draft_ai.json AI가 만든 원본 초안 (지우지 않아요)
├─ reference_frames/       단계별 완료·시작 전 장면
├─ recognition/            장비 인식용 사진
├─ specs/                  범용 판정 기준
├─ knowledge/              음성 인식 결과, 관찰, 설명서(external.json), FAQ 초안, 용어 사전
└─ report.json             분석 보고 (시간, 검증 결과)
```

---

## 6. 테스트

```powershell
cd ai
.\.venv\Scripts\python -m unittest discover -s server/tests     # 278개 (GPU·네트워크 없음, 약 30초)
node --test server/tests/js/*.test.js                           # 48개 (손떨림 보정, 자동 관찰, 웹 화면 규칙)
```

- `tests/test_branch_scenario.py`: 전수자 → 수행자 시나리오 전체를 가짜 모델로 HTTP까지 확인해요.
- `tests/test_performer.py`: 판정 흐름, 통과 확정, 잘못된 행동 안내, 세션 이동.
- `tests/test_offline.py`, `test_evidence_benchmark.py`: v2에서 온 기본 테스트.

**API(요청·응답 형식)를 바꿨다면** 가짜 서버와 다시 맞춰야 해요. 순서는 [../mock/README.md §6](../mock/README.md#6-검증하기)에 있어요. 진짜·가짜 형식 차이가 0인지 확인하고, [docs/AI_API_GUIDE.md](../../docs/AI_API_GUIDE.md)를 고쳐요.

---

## 7. 실험하기

- 실험 스크립트는 `scripts/exp_*.py`예요. 이름의 E번호가 [docs/](docs/)의 실험 기록과 이어져요. 예: `exp_target_bg.py` = E33 ("여기" 배경 매칭).
- 결과는 `runs/<실험 이름>_<시각>/`에 남아요(git 제외). 수치는 해당 라운드 문서에 옮겨 적어요.
- 실기기 기록 다시 보기: `--experiment-log --save-frames`로 켠 서버의 기록을 `scripts/replay_session.py`로 다시 돌려요.
- 원칙: **고치기 전에 평가 세트를 정하고**, 특정 장비에 맞춘 땜질 대신 원리로 고치고, 새 장비·새 장소에서 다시 확인해요. 효과 없던 시도도 문서에 남겨요.

---

## 8. 라운드별 기록

| 라운드 (날짜) | 주제 | 문서 |
|---|---|---|
| 1R (11-14) | 시나리오 ①~⑧ 연결, 실험 E1~E7 | [experiments.md](docs/experiments.md), [direction.md](docs/direction.md) |
| 2R (11-14) | 정확성·실시간성 | [accuracy_realtime.md](docs/accuracy_realtime.md) |
| 3R (11-14) | 여러 장비 (다이슨·버즈·프린터) | [multi_object.md](docs/multi_object.md) |
| 5R (11-15) | 모델 비교 (영상 4 × 7종) | [model_comparison.md](docs/model_comparison.md), [model_review.md](docs/model_review.md) |
| 6R (11-15) | 질문·인식·완료 확인 고도화 | [improvement_round6.md](docs/improvement_round6.md) |
| 8R (11-15) | 실시간 단계별 수행, 손 없이 쓰기 | [realtime_round8.md](docs/realtime_round8.md) |
| 9R (11-15) | "여기" 작업 위치 | [visual_target_round9.md](docs/visual_target_round9.md) |
| 10R (11-15) | 레슨 모드 (배우기 → 해보기 → 통과) | [lesson_round10.md](docs/lesson_round10.md) |
| 11R (11-15) | "여기"·AI 완료 판정 정확도 | [accuracy_round11.md](docs/accuracy_round11.md) |
| 12R (11-16) | 남은 약점 (영역 이중 확인, 상자 따라가기) | [accuracy_round12.md](docs/accuracy_round12.md) |
| 13R (11-16~17) | 실기기 반영 (물체 단위 "여기", 모든 단계 AI, 잘못된 행동 안내) | [realtime_round13.md](docs/realtime_round13.md) |
| 14R (11-18) | 모바일 앱 (Expo) + 앱 백엔드 | [../../frontend/README.md](../../frontend/README.md), [../../backend/README.md](../../backend/README.md) |
| 15R (11-18~19) | 휴대폰 시연 반영 ("여기" 배경 매칭 차단), 질문 답 보강, 팀 개발 (가짜 서버·공용 서버·접속 키) | [phone_demo_round15.md](docs/phone_demo_round15.md) |

그 밖의 문서: [backend_contract.md](docs/backend_contract.md)(AI ↔ 백엔드 계약) · [filming_guide.md](docs/filming_guide.md)(전수자 촬영 가이드) · [mobile_test.md](docs/mobile_test.md)(휴대폰 실기기 테스트) · [visual_check_review.md](docs/visual_check_review.md) · [handheld_review.md](docs/handheld_review.md) · [research.md](docs/research.md)(사례·연구 조사) · [확장고려사항.md](docs/확장고려사항.md)(지금 범위 밖)

### 지금 상태 (2026-11-19)

- 시나리오 전체가 실제 모델로 동작해요(영상 4개 전체 흐름 44/44).
- 휴대폰 시연에서 찾은 "여기"가 물체 옆에 그려지던 문제를 고쳤어요(잘못 22 → 4).
- 팀 개발: 가짜 AI 서버(진짜와 형식 차이 0), 공용 진짜 서버(cloudflared + 접속 키), Figma 화면 상태 44개 점검.
- 시연 저장소를 만들 때 설명서 제안(주의·사실)도 승인해요. 그래서 앱에서 "주의 · 설명서"와 "설명서" 출처 답이 보여요.
- 테스트: Python 278, JS 48, 가짜 서버 16 + 화면 상태 44, 백엔드 9, 앱 규칙 10, 앱 E2E (가짜·진짜 코드).
