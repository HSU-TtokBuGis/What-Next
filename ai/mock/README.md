# 가짜 AI 서버 (`ai/mock`)

> **GPU가 없어도 앱 전체를 개발하고 시험할 수 있게 해 주는 서버예요.**
> 진짜 AI 서버(`ai/server`)의 코드를 그대로 쓰고, GPU 모델이 하던 일만 "정해진 시나리오"로 바꿨어요.
> 그래서 **요청·응답 형식이 진짜와 똑같아요.** 앱과 백엔드는 가짜인지 진짜인지 몰라도 돼요.

| 처음이라면 | 바로 가기 |
|---|---|
| 일단 켜 보고 싶어요 | [1. 켜기](#1-켜기) |
| Figma 화면 하나하나를 앱에서 보고 싶어요 | [3. Figma 화면별로 보는 법](#3-figma-화면별로-보는-법) |
| 요청·응답이 어떻게 생겼는지 궁금해요 | [AI API 가이드](../AI_API_GUIDE.md) |
| 앱·백엔드가 AI 서버와 어떻게 연동하는지 궁금해요 | [ai/README.md §3](../README.md#3-앱백엔드는-ai-서버와-이렇게-연동해요) |

---

## 1. 켜기

저장소 맨 위에서 실행기 한 줄이면 켜져요. 처음 한 번은 필요한 패키지(약 60 MB)를 `ai/mock/.venv`에 자동으로 설치해요.

```powershell
powershell -ExecutionPolicy Bypass -File ai\mock\run_mock.ps1     # Windows
./ai/mock/run_mock.sh                                              # macOS · Linux
```

```text
가짜 AI 서버  http://127.0.0.1:8800   (GPU 없음 · 응답 형식은 진짜 AI 서버와 같음)
```

이렇게 나오면 준비 완료예요. 백엔드의 AI 서버 주소를 `http://127.0.0.1:8800`으로 두면 돼요. 끌 때는 Ctrl+C예요.

- 브라우저로 `http://127.0.0.1:8800/`을 열면 **동작하는 레슨 참고 화면**, `/expert`는 전수자 참고 화면이에요 (디자인은 Figma와 달라요).
- 브라우저(Expo 웹)에서 가짜 서버를 바로 불러도 돼요(CORS 허용). 휴대폰 앱에서 PC의 가짜 서버로 붙으려면 `--host 0.0.0.0`으로 켜고 `http://<PC IP>:8800`을 써요.

| 옵션 (뒤에 붙이면 돼요) | 뜻 |
|---|---|
| `--reset` | 질문·요청·새 작업을 지우고 처음 상태로 |
| `--port 8801` | 다른 포트로 |
| `--host 0.0.0.0` | 다른 기기(휴대폰, 다른 PC)에서도 접속 |
| `--check pass --latency-ms 2000` | 시작할 때부터 시나리오 지정 (§4) |

필요한 것은 Python 3.11 이상과 패키지 3개(numpy, pillow, opencv-python-headless, [requirements.txt](requirements.txt))뿐이에요. GPU, CUDA, torch, 모델 파일은 없어도 돼요.

---

## 2. 무엇이 들어 있나요

### 2-1. 레슨 (Skill)

전수자 영상으로 만든 레슨 4개가 들어 있어요. 단계·완료 기준·전수자 발화·설명서 내용은 진짜 데이터예요.
**사진·영상은 git에 올리지 않았어요** (시연 장면이라 AI 담당 PC에만 있어요). 그래서 팀원 PC에서는 같은 이름의 **회색 대체 이미지**와 **대체 시연 영상**(`placeholder_clip.mp4`, 3초)이 나와요. 화면 흐름·기능은 똑같이 시험할 수 있어요. 실제 시연은 다른 제품으로 새로 찍은 영상을 공용 진짜 서버에 올려서 해요.

| Skill | 상태 | 이걸로 볼 수 있는 것 |
|---|---|---|
| `buds_auto` 버즈 충전 (5단계) | 승인됨 | 수행자 레슨 기본 흐름. 모든 단계가 **AI 확인 단계**(`AI_ASSIST`) |
| `nespresso_auto` 네스프레소 (11단계) | 승인됨 | s06~s08은 **직접 확인 단계**(`ASSISTED_MANUAL`) → "AI가 보기에 비슷해요" 참고 의견 화면 |
| `printer_auto` 프린터 조립 (4단계) | 승인됨 | 짧은 레슨, 마지막 단계 화면 |
| `dyson_auto` 다이슨 드라이기 (7단계) | **검토 대기** | 전수자 '초안 검토 → 고치기 → 승인'. s02·s05에 **완료 기준 경고**가 일부러 들어 있어요 |

- 설명서 제안(주의·사실)은 미리 승인해 두었어요. 그래서 배우기 화면의 "주의 · 설명서"와 질문 답의 "설명서" 출처를 볼 수 있어요.
- 질문, 도움 요청, 전수자 답변, 승인, 새 작업은 `ai/mock/.state/`에 저장돼요. 서버를 껐다 켜도 남아요. 처음으로 돌리려면 `--reset` 또는 `POST /mock/reset`을 써요.

### 2-2. 진짜 서버와 같은 것, 다른 것

| | 가짜 | 진짜 |
|---|---|---|
| 요청·응답 형식 | **같아요** (요청 59개 자동 비교, 형식 차이 0 → [CONTRACT_REPORT.md](CONTRACT_REPORT.md)) | |
| 통과 확정·잘못된 행동 안내·질문 답 규칙 | **같은 코드** | |
| 완료 판정 | 화면과 상관없이 **시나리오 순서대로** | 카메라 화면을 실제로 봐요 |
| 사진·시연 영상 | 회색 대체 이미지·대체 영상 (AI 담당 PC에서는 실제 장면) | 전수자 영상의 실제 장면 |
| "여기" 상자 | 전수자가 정한 상자 좌표를 그대로 돌려줘요. **가짜 카메라 화면의 물체와는 안 맞을 수 있어요** | 화면에서 물체를 찾아요. 못 찾으면 그리지 않아요 |
| 질문 답 | 전수자 발화·설명서 **원문 인용**만 해요 (문장 생성 모델 없음). 그래서 진짜보다 전수자에게 넘기는 질문이 조금 많아요 | 생성 모델이 근거 안에서 문장을 만들어요 |
| 전수자 영상 분석 | 20초, 항상 다이슨 모양의 초안 | 영상 내용으로 몇 분 동안 분석 |
| 승인 전 자체 검사 | 전수자 원본 영상이 없으면(팀원 PC) 참고 장면 한 장으로 대신해요. 결과는 같아요 | 원본 영상에서 장면을 뽑아 검사해요 |
| 예전 방식 Skill `nespresso_coffee` | 없어요 | 목록에 하나 더 있어요 (`legacy: true`, 앱은 숨겨요) |

---

## 3. Figma 화면별로 보는 법

시나리오는 **서버를 다시 켜지 않고** 바꿀 수 있어요. 바꾸는 방법은 [4. 시나리오 바꾸기](#4-시나리오-바꾸기)에 있어요.

### 3-1. 수행자

| Figma 화면 | 가짜 서버에서 보는 법 |
|---|---|
| 앱 시작 · 준비 중 / 오류 | 앱을 켜면 준비 중이 보여요. 가짜 서버(또는 백엔드)를 끄면 오류 화면이 나와요 |
| 장비 선택 · 카메라 인식 | 기본은 버즈로 인식돼요. `recognize`를 `none`(인식 실패), `ambiguous`(후보가 비슷함), `printer_auto`(특정 레슨)로 바꿔 보세요 |
| 레슨 · 배우기 · 영상 | 모든 단계 (시연 영상이 있어요) |
| 레슨 · 배우기 · 사진 대체 | `clips: off` → 영상 대신 시작 전·완료 사진 두 장 |
| 해보기 · 준비 | [해볼게요]를 누른 직후 (카메라 준비 중) |
| 해보기 · 시작 전 12% | 버즈 단계에서 [해볼게요] 후 첫 자동 확인 |
| 해보기 · 관찰 25% | `pass_after: 6`으로 두면 2~3번째 확인에서 보여요 |
| 해보기 · 진행 45% | `pass_after - 2`번째 확인 (기본값이면 2번째) |
| 해보기 · 거의 70% | `pass_after - 1`번째 확인 (기본값이면 3번째) |
| 해보기 · 유지 90% | `pass_after`번째 확인부터 (기본값이면 4번째) |
| 해보기 · 직접 확인 85% | 네스프레소 s06~s08, 3번째 확인부터 |
| 해보기 · 시야 주의 10% | `locate: none` → "여기"를 4번 연속 못 찾으면 |
| 해보기 · AI 확인 중 / 완료 확인 로딩 | `latency_ms: 2000` → 응답이 2초 늦게 와요 |
| 결과 · 통과 바텀시트 · AI | 카메라를 2~4초 비추면 자동 통과. 또는 3번 확인 뒤 [다 했어요] |
| 결과 · 통과 바텀시트 · 직접 | 다시 확인 시트에서 [맞게 했어요] |
| 결과 · 통과 바텀시트 · 마지막 | 마지막 단계를 통과 |
| 결과 · 다시 확인 · 시작 전 | [해볼게요] 후 **바로** [다 했어요] → `hint.code = NO_CHANGE` |
| 결과 · 다시 확인 · 미확인 | `check: never`로 두고 몇 번 비춘 뒤 [다 했어요] |
| 결과 · 다시 확인 · 직접 | 네스프레소 s06에서 [다 했어요] |
| 레슨 완료 · 그만두기 모달 | 마지막 단계 통과 / 레슨 중 ✕ |
| 질문 시트 · 레슨 안내 | "이거 어떻게 해요?", "다 됐는지 어떻게 알아요?" |
| 질문 시트 · 전수자 영상 | "케이스 뚜껑은 어떻게 열어요?" (버즈) |
| 질문 시트 · 설명서 | "충전 케이스 표시등이 빨간색이면 무슨 뜻이에요?" (버즈) |
| 질문 시트 · 전수자에게 전달됨 | "보증기간은 얼마나 돼요?" (영상·설명서에 없는 질문) |
| 질문 시트 · 전수자 답변 | 전수자 화면에서 그 요청에 답한 뒤, 같은 질문을 다시 |
| AI 답변 생성 중 | `latency_ms: 2000` |

### 3-2. 전수자

| Figma 화면 | 가짜 서버에서 보는 법 |
|---|---|
| 내 작업 · 승인됨 / 검토 대기 | 처음부터 보여요 (버즈·네스프레소·프린터 / 다이슨) |
| 영상 업로드 중 → AI 분석 중 (진행률 %) | 아무 영상이나 올리면 20초 동안 단계별로 진행돼요 (`analysis_seconds`로 조절) |
| 분석 실패 → 다시 분석 | `analysis: fail` |
| 초안 검토 · 완료 기준 경고 · 촬영 방향 | 다이슨 s02 ("화면 오른쪽") |
| 초안 검토 · 완료 기준 경고 · 여러 조건 | 다이슨 s05 ("~있으며 ~") |
| 고치면 경고가 사라짐 → 승인 | 경고 단계를 고치면 서버가 다시 점검해요. 승인하면 수행자 목록에 바로 나와요 |
| 받은 도움 요청 → 답변 | 수행자가 전달된 질문을 만들면 생겨요 |
| 비어 있음 | `POST /mock/reset` 직후의 '받은 도움 요청' |

---

## 4. 시나리오 바꾸기

가짜 AI 서버(8800 포트)에 **직접** 보내요. 백엔드를 거치지 않아요.

```bash
curl http://127.0.0.1:8800/mock                                   # 지금 설정과 설명 보기
curl -X POST http://127.0.0.1:8800/mock/config -H "Content-Type: application/json" -d "{\"check\": \"pass\"}"
curl -X POST http://127.0.0.1:8800/mock/config -H "Content-Type: application/json" -d "{\"pass_after\": 6, \"latency_ms\": 2000}"
curl -X POST http://127.0.0.1:8800/mock/reset                     # 처음 상태로
```
```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8800/mock/config -ContentType "application/json" -Body '{"check":"pass"}'
```

| 설정 | 값 | 무엇이 바뀌나요 |
|---|---|---|
| `check` | **`normal`** · `pass` · `never` · `error` | 완료 판정. `normal`은 아래 표대로, `pass`는 항상 완료, `never`는 항상 아직, `error`는 판정 오류(`CHECK_ERROR`) |
| `pass_after` | 숫자 (기본 **4**) | `normal`에서 몇 번째 자동 확인부터 완료인지 |
| `locate` | **`box`** · `none` | "여기" 상자를 줄지, 못 찾았다고 할지 |
| `recognize` | **`auto`** · `none` · `ambiguous` · `<skill_id>` | 장비 인식 결과 |
| `analysis` | **`normal`** · `fail` | 전수자 영상 분석 성공·실패 |
| `analysis_seconds` | 숫자 (기본 **20**) | 분석에 걸리는 시간 |
| `latency_ms` | 숫자 (기본 **150**) | 판정·"여기"·인식·질문 응답에 더하는 지연 |
| `clips` | **`on`** · `off` | 단계별 시연 영상을 줄지 |

**`check: normal`일 때 단계마다 일어나는 일** (자동 확인 = 화면이 멈췄을 때 앱이 보내는 `/check`)

| 몇 번째 확인 | 서버 응답 | 앱 화면 |
|---|---|---|
| 1 | 아직 + 작업 전과 같음 | 시작 전 12% |
| … | 아직 | 관찰 25% (`pass_after`가 5 이상일 때) |
| `pass_after - 2` | 아직, AI 1순위 `in_progress` | 진행 45% |
| `pass_after - 1` | 판단 보류 (1순위는 완료, 확신 부족) | 거의 70% |
| `pass_after` 이후 | 완료 | 유지 90% → 연속 2번이면 `confirmed: true` → 통과 |

- [다 했어요]를 너무 일찍(위 표에서 '진행'보다 먼저) 누르면 `confirmed: false` + `hint.code: "NO_CHANGE"`가 와요.
- 직접 확인 단계(`status: MANUAL`)는 3번째 확인부터 `assist.similar: true`(비슷해요)가 와요.

---

## 5. 파일 안내

| 파일 | 하는 일 |
|---|---|
| [run_mock.ps1](run_mock.ps1) · [run_mock.sh](run_mock.sh) | 실행기 (처음 한 번 패키지 자동 설치) |
| [mock_ai_server.py](mock_ai_server.py) | 서버 본체. 진짜 `WhatNextApp`에 가짜 부품을 끼우고, `/mock/*` 경로를 더해요 |
| [fakes.py](fakes.py) | 가짜 부품: 판정(`ScriptedCheck`), 자기 보정(`FakeSelfCal`), "여기"(`FakeMatcher`), 장비 인식(`FakeRecognizer`), 영상 분석(`FakePipeline`), 설정(`MockConfig`) |
| [placeholder_clip.mp4](placeholder_clip.mp4) | 대체 시연 영상 (3초, 회색 화면). 팀원 PC에서 모든 시연 영상 자리에 쓰여요 |
| `clips/` | 실제 시연 영상 조각 (git 제외, AI 담당 PC에만. 있으면 대체 영상 대신 써요) |
| [build_clips.py](build_clips.py) | 위 영상 조각을 다시 만드는 스크립트 (AI 담당용, 원본 영상 필요) |
| [test_mock.py](test_mock.py) | 단위 테스트 18개 |
| [check_figma_flows.py](check_figma_flows.py) | **Figma 화면 흐름 점검 70개**: 앱·백엔드 없이 AI API 가이드의 요청과 화면 규칙만으로 확인 |
| [contract_probe.py](contract_probe.py) · [compare_contract.py](compare_contract.py) | 진짜·가짜 서버에 같은 요청 59개를 보내 응답 형식을 비교해요 |
| [CONTRACT_REPORT.md](CONTRACT_REPORT.md) | 마지막 비교 결과 |

---

## 6. 검증하기

```powershell
# 저장소 맨 위에서 (ai/mock/.venv는 run_mock을 한 번 실행하면 생겨요. macOS는 ai/mock/.venv/bin/python)
ai\mock\.venv\Scripts\python -m unittest ai/mock/test_mock.py        # 단위 테스트 18개
ai\mock\.venv\Scripts\python ai/mock/check_figma_flows.py             # Figma 화면 흐름 70개 (앱·백엔드 없이)
```

**AI 서버 API를 바꿨다면 (AI 담당)** 진짜와 가짜가 여전히 같은지 꼭 확인해요.

1. 진짜 서버를 **버려도 되는 저장소**로 켜요. 질문 전달·수정·승인을 실제로 해요. 가짜와 같은 레슨 구성으로 만들려면 `mock_ai_server.prepare_store(경로)`를 쓰면 돼요.
2. `python ai/mock/contract_probe.py <진짜 주소> real.json [--key 접속키]`
3. `python ai/mock/contract_probe.py http://127.0.0.1:8800 mock.json`
4. `python ai/mock/compare_contract.py real.json mock.json > ai/mock/CONTRACT_REPORT.md` → **차이 0**이어야 해요
5. [AI_API_GUIDE.md](../AI_API_GUIDE.md)를 고쳐요

마지막 결과(2026-11-19): 요청 59개 · 같음 58 · 허용된 차이 1(예전 방식 Skill 표시) · **형식 차이 0**

---

## 7. 문제 해결

| 증상 | 해결 |
|---|---|
| `Python 3.11 이상이 필요해요` | Python을 설치해요 (Windows는 설치할 때 **Add to PATH** 체크). 새 터미널에서 다시 실행해요 |
| 패키지 설치가 실패했어요 | 인터넷 연결을 확인하고 다시 실행해요. 계속 실패하면 `ai/mock/.venv` 폴더를 지우고 다시 해요 |
| `8800` 포트를 이미 쓰고 있어요 | 켜 둔 서버를 끄거나 `--port 8801`처럼 다른 포트로 켜요 |
| 휴대폰에서 연결이 안 돼요 | `--host 0.0.0.0`으로 켰는지, 휴대폰과 PC가 **같은 Wi-Fi**인지, Windows 방화벽에서 Python을 허용했는지 확인해요. 앱이 `http://`를 막을 수도 있어요 (Android `usesCleartextTraffic`, iOS ATS 예외를 개발용으로 켜요) |
| 에뮬레이터에서 연결이 안 돼요 | Android 에뮬레이터는 PC를 `http://10.0.2.2:8800`으로 불러요 (`127.0.0.1`은 에뮬레이터 자신이에요). iOS 시뮬레이터는 `http://127.0.0.1:8800` |
| 브라우저에서 `CORS` 오류가 나요 | 가짜 서버는 CORS를 허용해요. 주소(포트)가 맞는지, 서버가 켜져 있는지 확인해요 |
| 질문·요청이 계속 쌓여 헷갈려요 | `--reset`으로 켜거나 `POST /mock/reset` |
| 요청이 실패해요 | 서버 창에 `[시각] 400 POST /api/... — 이유`처럼 한 줄이 남아요. 앱이 받은 `error` 문구와 같아요 |
