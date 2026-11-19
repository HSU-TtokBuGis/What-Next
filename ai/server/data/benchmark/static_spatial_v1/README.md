# static_spatial_v1 — 이미지 Ground Truth

수행자 실촬영 사진 29장(`ai/test/testPicture/`)의 Static/Spatial evidence 라벨이다.

**static_spatial_v1은 29개 실제 이미지 모두 사람이 직접 Ground Truth를 확인한 1차 feasibility benchmark이다.**

- `human_verified_samples: 29 / total_samples: 29`, `human_verification_complete: true`
- 모든 샘플: `human_verified: true`, `label_source: human_review`
- 검수 이력 (2026-11-04)
  - 1차: 기존 REVIEW 5장 확정 (review_04는 s04 → s01로 Step 수정)
  - 2차: 나머지 24장. Claude가 붙인 기존 step_id / ground_truth가 모두 올바름 → 수정 없음
- 검수 기록은 `human_review/`(contact sheet, `unverified.html`, `checklist.md`)에 그대로 보존한다. 파일 이름의 "unverified"는 검수 당시 상태를 뜻한다.

## 분포

| Step | COMPLETE_EVIDENCE | INCOMPLETE_EVIDENCE | TARGET_NOT_VISIBLE | AMBIGUOUS | Total |
|---|---:|---:|---:|---:|---:|
| s01 | 6 | 8 | 0 | 0 | 14 |
| s04 | 5 | 4 | 0 | 0 | 9 |
| s06 | 2 | 4 | 0 | 0 | 6 |
| 합계 | 13 | 16 | 0 | 0 | 29 |

**v1 평가 범위**: COMPLETE_EVIDENCE / INCOMPLETE_EVIDENCE 두 class만 평가한다.
TARGET_NOT_VISIBLE, AMBIGUOUS, MISTAKE_EVIDENCE는 실제 Ground Truth sample이 없으므로 v1에서는 **N/A**다 (`dataset.json`의 `evaluation_scope`).
s01 COMPLETE 6장 중 robustness sample: `head_open` 3장, `viewpoint_left` / `viewpoint_right` / `viewpoint_top` 각 1장.

| 파일 | 내용 |
|---|---|
| `dataset.json` | 샘플 metadata (`schema_version: static_spatial.label/2`) |
| `schema.json` | dataset JSON Schema |
| `images/` | 원본 byte 그대로의 복사본 (`sha256`으로 대조 가능, git 제외) |
| `review_sheet_1.jpg`, `review_sheet_2.jpg` | 29장 전체 (초록 = 사람 검수 완료) |

원본 `ai/test/testPicture/`는 수정하지 않는다.

## 라벨: 이미지에 보이는 evidence

| 라벨 | 의미 | Runtime mapping |
|---|---|---|
| `COMPLETE_EVIDENCE` | 완료 기준을 만족하는 증거가 명확히 보인다 | StepTracker의 **COMPLETE 후보** (연속 확인 후 확정) |
| `INCOMPLETE_EVIDENCE` | 대상·영역은 보이지만 완료 기준을 만족하지 않는다 | 일반적으로 **IN_PROGRESS** |
| `TARGET_NOT_VISIBLE` | 판단 대상·상호작용 영역 자체가 안 보인다 | **NOT_OBSERVED** |
| `AMBIGUOUS` | 보이지만 가림/blur/어두움 때문에 완료 여부 자체를 확정할 수 없다 | **UNCERTAIN** |
| `MISTAKE_EVIDENCE` | Procedure에 **명시된** mistake criterion의 증거가 보인다 (`mistake_id` 필수) | **MISTAKE** |

- **Verifier는 보이는 evidence를 판단하고, 최종 procedural state는 StepTracker가 결정한다.**
- `INCOMPLETE_EVIDENCE`는 `MISTAKE_EVIDENCE`가 아니다. 완료되지 않은 상태를 실수로 자동 해석하지 않는다.
- `MISTAKE_EVIDENCE`는 해당 Step의 `criteria.mistakes[].id`가 있을 때만 쓴다. 현재 29장 중 해당 샘플은 없다.
  예를 들어 s01 `cup_off_spout`은 Procedure에 `origin: proposed`로만 있어 검수 전이다. 그래서 컵이 벗어난 사진도 INCOMPLETE로 둔다.

## Step 판정 기준

| Step | 판정 의미 |
|---|---|
| s01 | 컵이 **커피 추출구의 예상 낙하 위치 바로 아래에 안정적으로** 놓여 있는가. 받침대 물체의 명칭과 헤드 열림/닫힘은 판정 조건이 아니다. 헤드가 열린 COMPLETE 사진은 reference의 부수 상태에 과적합하는지 확인하는 robustness sample이다 (`robustness_tags: ["head_open"]`) |
| s04 | 캡슐이 홀더 내부에 놓여 있는가. 손에 들고 근처에 있는 것은 완료가 아니다 |
| s06 | 헤드가 닫혀 있고 레버가 화면 기준 왼쪽(약 9시)에 있는가. s05는 사진 6장이 모두 헤드가 닫혀 있어 대비가 없으므로 쓰지 않았다 |

## REVIEW 판단 지침

1. 단순히 사선 촬영이라는 이유만으로 AMBIGUOUS 처리하지 않는다.
2. 공간 관계가 여전히 명확하면 COMPLETE_EVIDENCE 또는 INCOMPLETE_EVIDENCE.
3. 행동 중이지만 아직 완료 전임이 명확하면 INCOMPLETE_EVIDENCE.
4. 손이나 구조물 때문에 완료 여부 자체가 보이지 않으면 AMBIGUOUS.
5. 판단 대상 영역 자체가 보이지 않으면 TARGET_NOT_VISIBLE.

## 라벨 수정 규칙 (향후 재검수 시)

- 라벨이 틀리면 `ground_truth`와 `reason`을 고치고, 사람이 확인한 경우에만 `human_verified: true`.
- Step이나 라벨이 바뀌면 파일명을 `sXX_<complete|incomplete|notvisible|ambiguous|mistake>_NN.jpg`로 바꾸고 `sample_id`·`image`도 같이 고친다.
- 확정은 사용자가 한다. Claude는 사용자 지시 없이 `human_verified`를 바꾸지 않는다.

## 사람 검수 기록 (2026-11-04)

### 1차: REVIEW 5장

| 이전 이름 | 확정 이름 | 결과 | 근거 |
|---|---|---|---|
| review_01 (#04) | s01_complete_04 | s01 COMPLETE | 올바른 위치, 왼쪽 측면 viewpoint variation |
| review_02 (#05) | s01_complete_05 | s01 COMPLETE | 올바른 위치, 오른쪽 측면 viewpoint variation |
| review_03 (#12) | s01_incomplete_08 | s01 INCOMPLETE | 손으로 컵을 놓는 중, 아직 안정적으로 놓이지 않음 |
| review_04 (#20) | s01_complete_06 | s01 COMPLETE | **Step 수정 s04 → s01**. 위쪽 시점의 컵 위치 사진 |
| review_05 (#22) | s04_incomplete_04 | s04 INCOMPLETE | 캡슐을 넣는 중, 손을 떼고 안착하기 전 |

Claude 후보와 달랐던 결과(review_01의 대안 채택, review_02, review_04의 Step)는 샘플의 `review_note`에 남겼다.

### 2차: 나머지 24장

Claude가 붙인 step_id / ground_truth를 사람이 24장 모두 확인했다. 수정 없음.
검수에 쓴 자료는 `human_review/`에 기록으로 보존한다.

| 파일 | 용도 (검수 당시) |
|---|---|
| `unverified_p1.jpg` ~ `unverified_p4.jpg` | 한 페이지 6장, 장당 600×800. sample_id / step / GT / reason 표시 |
| `unverified.html` | 브라우저에서 원본 해상도 확인 |
| `checklist.md` | 결과 회신용 표 |

## Benchmark metric (evidence level)

`v2/whatnext_v2/benchmark.py`의 `load_image_dataset` → `run_evidence_benchmark` → `evidence_metrics` / `build_evidence_report`.
**Verifier의 evidence label을 GT evidence label과 그대로 비교한다. runtime state로 변환하지 않는다.**
(변환은 StepTracker의 책임이다.)

| metric | 정의 |
|---|---|
| total_samples / answered | 전체 샘플 수 / 응답(status=ok) 수 |
| accuracy | (conditional) 응답 중 정답 비율. unsupported label 예측은 오답. MISTAKE_EVIDENCE는 mistake_id까지 같아야 정답 |
| effective_accuracy | correct / total_samples. timeout/error/unavailable은 정답으로 세지 않는다 |
| correct_within_1s / 2s | 정답이면서 latency ≤ 1초 / ≤ 2초인 수와 비율 (분모 total_samples, 실패는 성공 아님) |
| per_class | supported class(GT support > 0): precision, recall, F1, support. unsupported: predicted_count만, P/R/F1 = null(N/A) |
| macro | supported class만 평균 (현재 COMPLETE / INCOMPLETE) |
| false_complete_count / rate | GT ≠ COMPLETE_EVIDENCE인데 pred = COMPLETE_EVIDENCE인 수 / 응답한 non-COMPLETE GT 수 |
| abstention_count / rate | pred ∈ {TARGET_NOT_VISIBLE, AMBIGUOUS}인 수 / 응답 수 |
| prediction_distribution | 응답의 label별 수 (5개 label 모두) |
| step_accuracy | s01 / s04 / s06별 n, correct, accuracy |
| confusion_matrix[gt][pred] | 응답만 집계. 행·열 모두 5개 label (support 0 label도 열로 보임) |
| latency_ms | 응답만 집계. mean, p50, p90, max (nearest-rank), ≤1s count/rate, ≤2s count/rate |
| reliability | timeout, error(예외·invalid label), unavailable(`VerifierUnavailable`), availability = answered / total |

기본값은 deadline으로 자르지 않는 것이다. 늦은 정답도 accuracy에서는 정답으로 세고, latency에서 실시간 기준 미달로 드러난다.
`timeout_s`를 주면 그 시간을 넘긴 호출을 timeout으로 기록한다.
report의 `ground_truth.warning`은 human_verified가 전체가 아닐 때 표시된다.
