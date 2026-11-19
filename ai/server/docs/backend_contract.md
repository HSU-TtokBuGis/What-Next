# AI 서버 ↔ 백엔드·프론트 계약 (server)

AI 파트는 HTTP API와 JSON 계약을 제공한다. 지금은 `whatnext/store.py`(파일 저장소)가 백엔드 역할을 임시로 한다.
백엔드가 붙으면 아래 **저장 객체**를 DB로 옮기고, AI 서버는 계산(분석·판정·답변)만 맡기면 된다.

## 1. 저장 객체

| 객체 | 생성 | 주요 필드 | 비고 |
|---|---|---|---|
| Skill | 전수자 파이프라인 (`status=draft`) → 전수자 승인 (`approved`) | skill_id, title, equipment(_en), steps{step_id: capability, verification_spec_id, target, observe_seconds}, review{history, selftest} | 수행자에게는 approved만 보인다. `equipment_en`은 검출기용 영어 이름 **하나** (장비 인식·시점 안내에 쓴다) |
| Procedure | 파이프라인 Stage B (`procedure.json`) | steps[{instruction, visual_target, criteria{complete, in_progress, mistakes}, verification, references, evidence{timestamps, observation_range, source_speech, spoken_results}, review}] | 승인 시 AI 초안은 `procedure.draft_ai.json`으로 보존된다. `spoken_results` = 전수자가 말한 결과("잘 꽂히면 녹색 불") |
| VerificationSpec | 파이프라인 Stage E / 데이터로 승격 | verifier_type, model, confidence_policy, focus_area, temporal | 자동 생성(`*.auto1`)과 specialized를 구분한다 |
| Reference frame | Stage D | sNN.jpg(완료), sNN_before.jpg | 영상 시각은 `skill.reference_frames.t`에 기록 |
| Knowledge | Stage A·1 | transcript.json(단어 시각), observations.json, glossary.json(용어 사전), faq_draft.json(예상 질문 초안) | Q&A 근거 (용어 사전은 `--qa-glossary`일 때만, FAQ는 승인분만) |
| Recognition views | 파이프라인 (6라운드) | recognition/vNN.jpg + views.json (전수자 영상 전체의 장비 crop) | 장비 인식 다각도 등록 |
| QnA entry | 전수자 답변 | qna_id, step_id, question, answer, answered_by, from_request | 다음 질문부터 근거로 검색된다 |
| Expert request | 수행자 질문 중 근거 없음 | request_id, skill_id, step_id, question, status(open/answered), session_ids, asked_count, answer | 같은 질문은 asked_count로 묶는다 |
| Job | 영상 업로드 | job_id, status(queued/running/done/failed), progress[{stage, message}], result.report | offline 수 분 |

## 2. 수행자 API

| method | path | 요청 | 응답 |
|---|---|---|---|
| GET | `/api/skills` | | 승인 Skill 목록 (Step별 capability, coverage) |
| POST | `/api/recognize` | `{image_base64}` | `skill_recognition/1` `{recognized, skill_id, title, ambiguous, candidates[{skill_id, similarity, detector_score}]}` |
| POST | `/api/sessions` | `{skill_id}` | session view (Step 1) |
| GET | `/api/sessions/{sid}` | | 현재 Step view |
| POST | `/api/sessions/{sid}/next` · `/previous` | | 사용자 이동 (AI와 무관) |
| POST | `/api/sessions/{sid}/check` | 사진 1장 `{image_base64, meta}` 또는 **시간 상태 Step** `{frames:[base64 ×4–40], meta}` | `step_check_result/1` (+ `capability`, `within_deadline`, `ui.state`) |
| POST | `/api/sessions/{sid}/manual_confirm` | `{image_base64?}` | AUTO_VERIFY 외 Step에서 사용자 직접 확인. 예시 수집이 켜져 있으면(`view.collect_examples`) 현재 화면을 함께 보내 **완료 예시**로 저장 |
| POST | `/api/sessions/{sid}/observe` | `{image_base64}` | 예시 수집 전용 (판정 없음). Step 진입 3초 안의 첫 화면을 **작업 전 예시**로 저장. `collect_examples`일 때만 호출 |
| GET | `/api/skills/{id}/clip/{start}-{end}.mp4` | | 전수자 영상 구간(최대 20초, 480p·음성). `qa_answer/1`의 `clip.url` |
| POST | `/api/sessions/{sid}/locate` | `{image_base64}` | `target_locate/1` (영역 표시만) |
| POST | `/api/sessions/{sid}/baseline` | `{image_base64}` | **레슨 모드(10라운드)**: [해볼게요] 직후 수행자가 대상을 비춘 화면을 이 Step의 '작업 전' 기준으로 등록 → `{step_id, baseline: bool, reason}`. AI_ASSIST Step만 true |
| POST | `/api/sessions/{sid}/ask` | `{question}` | `qa_answer/1` |
| POST | `/api/sessions/{sid}/escalate` | `{question}` | **앱 [도움 요청] (14라운드)**: AI가 답했어도 수행자가 전수자에게 묻기. `qa_answer/1` `status=NEEDS_EXPERT, source=escalated, request_id, user_requested=true`. 같은 열린 질문은 묶는다 (`asked_count`) |
| POST | `/api/sessions/{sid}/align` | `{image_base64}` (640px 정도) | `view_align/1` `{available, aligned, score, hints[], ref, live}` — 현재 frame이 전수자 '시작 전' 장면과 얼마나 다른 시점인지와 맞추는 방법 ("조금 더 가까이" 등). 판정과 무관한 안내. GPU가 판정 중이면 `available=false, reason=busy` |
| GET | `/api/sessions/{sid}/answers` | | 이 세션 질문에 전수자가 단 답변 |
| GET | `/api/skills/{id}/bundle` | | `skill_bundle/1` 온디바이스 번들 (Step·주의·완료 장면 URL·전수자 QnA·진행 질문 키워드, `version`). 앱이 캐시해 서버 없이 안내·진행 질문·QnA 조회 |

### Step view에서 프론트가 보는 필드

`step.capability` (AUTO_VERIFY · AI_ASSIST · ASSISTED_MANUAL · MANUAL_ONLY), `step.check_input` (frame | window),
`step.window {seconds, fps}`, `step.manual_allowed`, `step.observe_seconds`, `step.reference_image_url`(전수자 완료 장면), `step.reference_before_url`(전수자 시점 시작 전 장면 — 카메라 구석 PiP로 보여 주어 수행자가 같은 각도로 비추게 한다. 없으면 null), `step.completion_criteria`
`step.cautions[] {text, correction, severity, origin}` — origin: expert(전수자) · proposed(모델 제안, 검토됨) · manual(전수자가 승인한 설명서 주의사항, "(설명서)" 표시),
`step.manual_notes[] {text, kind, label}` — 이 Step에 연결된, 전수자가 승인한 설명서 사실·준비 (label 예: "제조사 설명서 (SM-R510) · 전수자 확인")
확인 결과 `evidence.timing_ms` = 단계별 지연(image_prep / detector / model / total_in_verifier), `within_deadline` = 2초 충족 여부,
`evidence.selfcal` = 세션 자기 보정 판정 상세(AI_ASSIST, 8라운드). `evidence.rule == "selfcal_reference"`이면 그 COMPLETE는 자기 보정이 낸 것

**작업 위치 영역 (9라운드):** `step.target.locatable == true`이면 `POST /api/sessions/{sid}/locate` (frame)가 `guidance.target_region`
(IMAGE_NORMALIZED BOX, `basis.source = "REFERENCE_MATCH"`, `basis.method = sift_homography | dino_patch | sift_local | object_match`(11라운드: 작업 위치 주변만, 13라운드: 물체 단위))을 돌려준다.
영역을 찾지 못하면 `target_region = null` — 그리지 않고 글자 안내만. 전수자 쪽: `GET/POST /api/expert/skills/{id}/targets`
(`{step_id, action: confirm | set | remove, box?: [x0,y0,x1,y1] 0~1}`), `POST /api/expert/skills/{id}/targets/propose`.

**레슨 모드 (10라운드, `docs/lesson_round10.md`):** Step마다 배우기 → 해보기 → 통과.
- `step.lesson_clip {start, end, url}` = 전수자 시연 구간 mp4 (최대 20초, Range 요청 지원 — iPhone Safari 재생 조건). 없으면 null → `reference_before_url`·`reference_image_url` 두 장으로 대신.
- [해볼게요] → `POST /baseline` (화면 1장). [다 했어요] → `POST /check` 의 `meta.trigger_reason = "user_claim"` (연속 안정성 조건 없이 그 1장으로 판정).
  `COMPLETE`면 'AI 확인 통과', 아니면 '내 화면 / 전수자 완료 장면' 비교 + [다시 해볼게요] / [맞게 했어요](= `manual_confirm`, `manual_allowed`일 때).
- 자동 확인(손이 멈췄을 때 `trigger_reason = "stream"`)은 연속 COMPLETE 2회로 통과.
- **통과 확정은 서버가 정한다 (13라운드): 앱은 `step_check_result.confirmed == true`일 때만 통과 화면을 띄운다.**
  자동 확인은 최근 3회(6초) 중 COMPLETE ≥ 2 + 나머지 '1순위 완료', [다 했어요]는 COMPLETE 또는 '1순위 완료 + 최근 5초 자동 COMPLETE'(`evidence.rule = claim_with_recent_complete`).
- `hint {code, message}`: 잘못된 행동 안내. 지금은 `NO_CHANGE`([다 했어요]인데 작업 전 화면과 거의 같음). 앱은 message를 다시 하기 화면에 보여 준다.
- 직접 확인 Step(ASSISTED_MANUAL, 참고 장면 있음)도 `/baseline`·`/check`를 보낸다 → `status = MANUAL` + `assist {similar, message}` (AI 참고 의견, 통과는 사람이 `manual_confirm`).
- 화면 표시 규칙 ('완료까지' 막대): COMPLETE 0.9, `evidence.rule` complete_low* 0.7, `evidence.choice = in_progress` 0.45, `evidence.selfcal.rule = selfcal_no_change` 0.12, `rule ∈ {no_target, target_outside_zone}` → "대상이 화면 안에 보이게".
- "여기" `target_locate.match`에 `on_target`(대상 상자 안 대응점 수, 15라운드)이 더해졌다. SIFT 변환은 이것이 4 이상 · 서로 다른 자리 8곳 이상 · 옮긴 상자 절반 이상 화면 안일 때만 쓴다. 앱이 할 일은 없다.
- `qa_answer/1` (15라운드): 앱 추천 질문은 `source=fast_path`이고 `intent`가 `how`·`done`·`mistake`다. 전수자가 승인한 Step 안내·완료 기준·잘못된 경우로 답한다. `how`에는 Step 시연 장면 `clip`이 붙는다. 전수자 요청은 같은 Step의 같은 질문끼리만 묶는다.
- check·locate `meta`에 앱이 `capture_ms`(사진 찍기 시간)·`frame_age_ms`를 보내면 실험 로그에 남긴다 (판정과 무관).
- "여기" `target_locate.match.method`: `sift_homography`·`sift_local`·`object_match`(다른 장소에서도 물체 단위로 찾음)은 바로 그리고, `dino_patch`는 두 번 연속 비슷할 때 그린다. 그 사이에는 기기에서 카메라 이동을 따라 상자를 옮긴다.
- [다 했어요] 판정에서 자기 보정이 통과해도 작업 위치 영역이 완료 반대쪽으로 바뀌었으면 거부한다 (`evidence.selfcal.rule = selfcal_region_not_changed`, `region_delta`, 12라운드).
- 실험 로그(`--experiment-log`)의 check 이벤트에 `choice`, `choice_probability`, `selfcal`이 남는다. `--save-frames`면 화면도 저장.
- 웹 경로: `/` = 레슨 화면, `/demo` = 기존 연속 확인 화면, `/expert` = 전수자.

**실시간 루프 규칙 (8라운드):** 같은 세션에서 Step에 들어온 직후의 check 프레임 2장(장비가 보이는 것)이 그 수행자 시점의 '시작 전' 기준이 된다.
따라서 앱은 Step 진입 직후부터 화면이 안정될 때마다 check를 보내야 한다(기존 HANDHELD_AUTO 그대로). 완료 확정은 연속 COMPLETE 2회.

### `step_check_result/1`의 `ui.state`

| ui.state | 의미 | 화면 |
|---|---|---|
| COMPLETE | 완료 (AUTO_VERIFY·AI_ASSIST 모두 확신) | ✓ 표시, [다음] 강조 |
| INCOMPLETE | AUTO_VERIFY가 기준과 다르다고 판정 | 교정 안내 |
| NOT_CONFIRMED | AI_ASSIST가 확신하지 못함 | "완료 장면과 비교해 직접 확인" + [직접 확인했어요] |
| TEMPORAL_WAIT | 시간 상태 Step 진행 중·확인 중 | "카메라를 둔 채 기다려 주세요" |
| UNKNOWN / CHECK_ERROR / CHECK_BUSY | 판단 불가·오류·GPU 대기 | 다시 확인 또는 직접 확인 |

### `qa_answer/1`

```json
{"contract": "qa_answer/1", "skill_id": "...", "step_id": "s04", "question": "...",
 "status": "ANSWERED | NEEDS_EXPERT", "answer": "...",
 "source": "fast_path | expert_video | expert_qna | escalated", "mode": "llm | extractive",
 "sources": [{"id": "speech:15.0", "kind": "speech", "t": 15.0, "text": "..."}],
 "request_id": "q-… (NEEDS_EXPERT일 때)", "safety": false, "latency_ms": 812.3,
 "answerability": 0.92, "answer_support": 0.8}
```

- `answerability`: d1이 판정한 "근거로 답할 수 있음" 확률. 0.65 미만이면 답하지 않고 전수자에게 전달한다.
- `answer_support`: 답변 핵심어 중 근거에 있는 비율. 0.6 미만이면 `mode=llm_unsupported_quote`로 근거 문장을 그대로 인용한다.
- `clip` (있을 때): `{start, end, url}` — 답의 근거가 된 전수자 영상 구간. 화면에 "▶ 전수자 영상 보기"로 재생 (AssistQ·Vid2Coach 방식). `related.clip`도 같다.
- `reference_info` (서버 `--qa-manual-reference`일 때만, 기본 끔 — E23 정답 약 1/3): `{text, label, source: manual|general}` — 전수자 영상에 답이 없을 때 설명서·일반 지식 문단을 **참고**로. label에 "전수자 확인 전"과 출처(설명서 모델·쪽 / 일반 정보·출처 없음)가 들어 있다. 안전 질문·충돌 문단·판정기 p < 0.5는 제외.
- `mode=verified_quote`: 판정기는 답할 수 있다고 했는데 생성 모델이 거절한 경우, 전수자 발화를 그대로 인용한다.
- `related` (NEEDS_EXPERT일 때만, 있을 수도 있음): `{id, text}` — answerability가 0.40–0.65로 애매해 전수자에게 보냈지만, 기다리는 동안 볼 수 있는 **관련 전수자 원문**. 화면에 "참고 (확실하지 않음)"로 표시한다. 답으로 단정하지 않는다.
- 답의 근거는 전수자 발화·승인 Step·전수자 QnA뿐이다. VLM 영상 관찰 문장은 환각이 섞여 있어 근거로 쓰지 않는다 (E11).

## 3. 전수자 API

| method | path | 요청 | 응답 |
|---|---|---|---|
| POST | `/api/expert/videos?skill_id=&title=&equipment=` | 본문 = 영상 bytes (Content-Type video/*) | job |
| POST | `/api/expert/jobs` | `{video_path, skill_id, title}` (서버의 test/inputs·uploads 안 파일) | job |
| GET | `/api/expert/jobs/{job_id}` | | 진행 상태 |
| POST | `/api/expert/jobs/{job_id}/retry` | | **앱 '분석 실패 → 다시 분석' (14라운드)**: 실패한 job만, 같은 영상·이름으로 새 job. 실패가 남긴 반쯤 만든 Skill 폴더(skill.json 없음)는 덮어쓴다 |
| GET | `/api/expert/skills` | | 전체 Skill (draft 포함) + 미답변 질문 수 |
| GET | `/api/expert/skills/{id}/review` | | 검토 화면 데이터 (Step, 근거 발화, 경고, capability). Step마다 `lint: [{code: VIEWPOINT\|MULTI, criterion, message}]` — 완료 기준을 **수정할 때마다 다시 점검**한 경고 (앱 '완료 기준 경고') |
| POST | `/api/expert/skills/{id}/edits` | `{steps: {s03: {instruction?, complete?, in_progress?, mistakes?, delete?}}, title?}` | 수정된 review |
| POST | `/api/expert/skills/{id}/approve` | `{criteria_confirmed: true, selftest?: true}` | 승인. 검증 error가 있거나, AI 자동 확인 Step의 기준을 수정·확인하지 않았으면 400. **승인 직전 자체 검사를 자동 실행**하고 결과를 `selftest`로 돌려준다 |
| POST | `/api/expert/skills/{id}/manual?model=SL-M2030&product=` | 본문 = 설명서 PDF bytes | 설명서 등록. **문서 앞부분에 모델 코드가 없으면 400** (다른 모델 설명서 방지). 문단을 knowledge/external.json에 저장 |
| GET | `/api/expert/skills/{id}/external` | | 설명서·일반 지식 제안 `{source, model, suggestions: [{kind: caution/missing_step/fact, text, step_order, vs_expert: consistent/not_in_video/conflict, conflict_note, status}], approved}` |
| POST | `/api/expert/skills/{id}/external/approve` | `{indices: [..]}` | 승인: 주의 → 해당 Step 주의사항(초안일 때), 사실·빠진 단계 → 승인된 설명서 사실(Q&A 근거). 충돌 경고는 승인되지 않음 |
| GET | `/api/expert/skills/{id}/faq` | | AI가 만든 예상 질문 초안 `{faqs: [{question, answer, quote, support, status}], glossary}` |
| POST | `/api/expert/skills/{id}/faq/approve` | `{indices: [..]}` 또는 `{all: true}`, 수정 시 `{edits: {i: answer}}` | 승인한 것만 전수자 QnA로 저장 (수행자 질문이 거의 같을 때 근거로 쓰임) |
| GET | `/api/expert/skills/{id}/examples` | | HITL 예시 현황 + Step별 few-shot 승격 검토 `{steps: {sNN: {pos, neg, status: collecting/candidate, fc_bound, coverage_loo}}}` (shadow — 판정에 자동으로 켜지 않음) |
| POST | `/api/expert/skills/{id}/selftest` | `{apply?: true}` | 자체 검사: AI 확인 Step의 판정 규칙을 전수자 영상의 **그 Step 시작 전 장면**에 돌려 '완료'라고 하면 그 Step을 직접 확인(ASSISTED_MANUAL)으로 내린다. `{vetoed: [step_id], steps: {..before/after 판정}}` (수 초) |
| POST | `/api/expert/skills/{id}/qna` | `{step_id, question, answer}` | 전수자가 미리 다는 QnA |
| GET | `/api/expert/requests` | | 미답변 질문 |
| POST | `/api/expert/requests/{rid}/answer` | `{skill_id, answer}` | 답변 → QnA 저장 |

## 3-1. 모바일 앱과 앱 백엔드 (14라운드)

- 앱: `frontend/` (Expo, Figma 화면). 앱은 **백엔드 주소 하나**만 안다. 판정 규칙은 위 §2를 그대로 따른다 (`confirmed`만 통과, `hint`·`assist`는 표시).
- 백엔드: `backend/` (Node, SQLite). 사용자·역할, 북마크, 저장한 답변, 보낸 도움 요청, 내 작업(업로드 job 추적·진행률), 레슨 기록을 맡고 `/api/*`는 AI 서버로 중계한다. API는 `backend/README.md`.
- 앱 카메라는 사진을 찍어 보낸다(960px JPEG). 연속 두 장이 비슷할 때만 자동 확인·"여기"를 요청한다 — 웹 레슨 화면의 멈춤 조건과 같은 뜻.

## 3-2. 팀 개발: 가짜 AI 서버 · 공용 AI 서버 접속 키 (15라운드)

- 팀원용 설명은 `docs/TEAM_DEV.md`(실행)와 `docs/AI_API_GUIDE.md`(요청·응답, 실제 응답 예시)에 있다. 이 문서는 AI 내부 기준이다.
- **가짜 AI 서버** `ai/mock/mock_ai_server.py`: 진짜 `WhatNextApp`에 판정·"여기"·인식·분석만 시나리오 부품(`ai/mock/fakes.py`)을 끼운다. numpy·pillow·opencv만 쓰고 GPU는 필요 없다. 시나리오는 `GET /mock`, `POST /mock/config`, `POST /mock/reset`으로 본다·바꾼다·되돌린다.
  - 진짜와의 응답 모양 비교: `ai/mock/contract_probe.py`(요청 59개 기록) → `compare_contract.py`. 2026-11-18 결과는 같음 57, 판정 결과가 달라 허용 2, **차이 0** (`ai/mock/CONTRACT_REPORT.md`).
  - 서버 API를 바꾸면 비교를 다시 돌리고 `docs/AI_API_GUIDE.md`를 갱신한다.
- **접속 키** `whatnext_server.py --access-key`(또는 `WHATNEXT_ACCESS_KEY`): 모든 요청에 헤더 `X-Access-Key`(또는 `?key=`)가 맞아야 한다. 틀리면 `401 {code: ACCESS_KEY}`. 백엔드는 `AI_KEY`로 붙인다. 공용 서버 실행: `ai/scripts/start_shared_ai.ps1`(cloudflared 터널 + 키).
- **llama-server 정리**: 모델 서버는 AI 서버 프로세스에 묶인다(Windows Job Object). 그래서 AI 서버가 강제로 꺼져도 함께 끝난다. 시작할 때 부모가 없는 llama-server를 정리한다(`model_server.kill_orphans`).
  - 계기: 강제로 끈 서버의 llama-server가 남아 GPU 7.8/8 GB를 잡았고, 전수자 분석의 Qwen3-VL-8B가 "300s 안에 ready 아님"으로 실패했다.
  - 8B 준비에 실패해도 그 프로세스를 끈다.

## 4. 백엔드가 맡아야 할 것 (AI 서버 범위 밖)

- 인증·권한: 전수자/수행자 구분, 현장(조직)별 Skill 접근
- 푸시 알림: 전수자 요청 도착, 수행자 질문에 답 도착 (지금은 polling)
- 영상·frame 저장 정책: 동의, 보관 기간. AI 서버는 실험 모드와 **예시 수집(`--collect-examples`, 기본 꺼짐)**에서만 frame을 저장한다. 예시 수집을 켜는 현장은 수행자 동의가 필요하다.
- Skill 버전 관리: 승인 후 수정 = 새 버전 (AI 서버는 승인된 Skill 수정을 거절한다)
