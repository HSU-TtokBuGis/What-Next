# Visual Check 검토 — 설계 방향에 맞는가, 그리고 무엇을 바꿨나

## 1. v2 Visual Check의 문제 (검토 결론)

| 항목 | v2 상태 | 제품 시나리오와의 충돌 |
|---|---|---|
| 자동 확인 Step | 12개 중 2개 (s01 컵, s04 캡슐) | 2개 모두 **이 머신의 dev 사진으로 좌표(dx/dtop/wr, Focus Area box)와 임계값(0.85)을 맞춘 spec**이다 |
| 새 Step을 자동 확인으로 올리는 방법 | dev 촬영 → 라벨 → 실험 → 정책 보정 → 승격 gate | 새 물체마다 AI 담당자가 붙어야 한다. "전수자가 영상만 올리면 된다"와 맞지 않다 |
| 설계 문서의 런타임 | 5상태 + StepTracker + deadline 강제 (`runtime.py`) | 실제 경로(`performer.py`)는 3상태이고 d1 timeout이 **10초**였다. 2초 요구와 모순 |
| 시간 상태 (깜빡임·추출) | 미구현 (ASSISTED_MANUAL) | 설계 문서의 `temporal_state` verifier가 없다 |
| 결과 표현 | INCOMPLETE = "현재 상태가 완료 기준과 다릅니다" | 범용 판정에서 INCOMPLETE는 근거가 약하다(E3에서 양성의 70%가 COMPLETE를 받지 못함) → **틀린 안내(False Guidance)** |

설계 방향(Procedure-Aware Multi-Verifier, False COMPLETE 최우선 회피, 사용자만 Step 이동) 자체는 맞다.
부족한 점은 **새 장비에서 자동으로 생기는 경로**가 없었다는 것이다.

## 2. server의 Visual Check 구조

```text
전수자 영상 ─ 파이프라인 Stage E ─▶ Step별 capability + spec 자동 생성 (사람이 좌표·임계값을 넣지 않음)

capability        verifier               언제                         결과 표현
AUTO_VERIFY       specialized spec       데이터로 승격된 Step (s01·s04)   COMPLETE / INCOMPLETE / UNKNOWN 그대로
AI_ASSIST         criteria_choice (d1)   정지 상태·공간 관계 Step          COMPLETE만 '확인됨', 나머지는 '직접 확인해 주세요'
AI_ASSIST         temporal_roi           흐름·움직임이 멈추는 대기 Step     window 누적(흐름 관찰 → 멈춤 2회) 후에만 COMPLETE
ASSISTED_MANUAL   없음                   깜빡임·순간 행동·보정 실패         영역 표시 + 완료 장면 + "N초 지켜보세요"
MANUAL_ONLY       없음                   카메라로 볼 수 없는 상태          단순 확인
```

- **Data Flywheel**: AI_ASSIST 판정과 사용자의 직접 확인이 쌓이면 Step별 PASS/FAIL 샘플이 생긴다. 이것으로 specialized spec(AUTO_VERIFY)으로 승격한다. 승격 gate는 v2 그대로 쓴다(FC 0, coverage ≥ 0.5, p90 ≤ 2초).
- **deadline**:
  - 실제 경로에 적용했다. d1 timeout 1.8초, GPU 대기 최대 1.5초. 넘으면 `CHECK_BUSY`로 즉시 응답한다.
  - 응답마다 `within_deadline`을 기록한다.
- **자동 Step 이동 없음, COMPLETE fallback 없음**: v2 원칙을 그대로 둔다.

## 3. 근거 실험

### E3 — 장비별 보정 없는 범용 판정 (d1-2B, 327 판정, 사전 고정 정책 p ≥ 0.80)

| 조건 | False COMPLETE | coverage | 지연 p50 / p90 |
|---|---|---|---|
| A: 현재 frame + 기준 문구 | **2/236 (0.8%)** | 27/91 (30%) | 155 / 183 ms |
| B: + 전수자 완료 장면 | 4/236 (1.7%) | 10/91 (11%) | 207 / 242 ms |

- **전수자 완료 장면을 함께 넣으면 오히려 나빠졌다.** 2B 결정 모델은 두 장 비교를 못 한다 → 범용 기본형은 A(`criteria_choice`).
  - 완료 장면은 사람이 비교하도록 화면에 보여 준다.
- Step별 coverage는 s04 1.0, s02 0.78, s01·s05·s11 0이다.
  - **"확인됨"은 믿을 만하지만 자주 말하지 못한다.** 그래서 AI_ASSIST는 COMPLETE가 아니면 "직접 확인"으로 넘긴다.

### E3b — 더 큰 모델이면? (Qwen3-VL-8B Q4, 같은 85장 subset)

| 모델 | False COMPLETE | coverage | 지연 p50 |
|---|---|---|---|
| d1-2B A | 1/46 | 11/39 | 0.16 s |
| Qwen3-VL-8B A | 3/46 | 19/39 | 4.2 s |
| Qwen3-VL-8B B (+완료 장면) | 8/46 | 25/39 | 4.8 s |

- 8B는 판정을 더 많이 내리지만 False COMPLETE도 늘고, RTX 3050에서 2초를 넘는다 → 실시간 경로에서 제외. **완료 장면 비교는 8B에서도 FC를 늘렸다.**

### E4 — 시간 상태 (전수자 영상, 3초 @ 4 fps window, GDINO 상대 ROI)

| 신호 | 원본 영상: 보정 없음 → 보정 | 손떨림 추가(±2.5%): 보정 없음 → 보정 |
|---|---|---|
| s09 추출 흐름 (ROI 움직임) | AUC 0.90 → **0.94** | AUC 0.55 → **0.92** |
| s07 표시등 깜빡임 | 분리 실패 (AUC ≤ 0.63) | 분리 실패 |

- **s09**:
  - 추출 초반의 가는 줄기(72~81초)와 버튼을 누른 뒤 추출 전(56~69초)은 화면이 거의 멈춰 있다 → "멈춤" 하나로 COMPLETE를 내면 False COMPLETE다.
  - 그래서 **흐름(ACTIVE)을 본 뒤 멈춤(STILL)이 2번 연속**일 때만 COMPLETE로 한다(`TemporalGate`).
  - 이 규칙에서 window 단위 False COMPLETE는 0~1/63이다.
  - 임계값은 전수자 영상의 진행 중/끝난 뒤 구간으로 **자동 보정**한다. 분리가 안 되면(AUC < 0.9) 자동 확인을 배정하지 않는다.
- **s07**:
  - 표시등 위치를 정확히 주면(oracle) 밝기 215↔249, 약 2초 주기 신호가 있다.
  - 하지만 손에 든 카메라에서 자동 ROI로는 아이콘을 안정적으로 잡지 못했다. 정답 "켜짐 유지" 구간도 카메라 재조정과 섞여 있다.
  - → `ASSISTED_MANUAL` + "3초 지켜보세요". 다음 후보: 전수자 영상의 표시등 patch template matching + 주기성(FFT) 특징.

## 4. 남은 위험

- E3·E4 평가 데이터는 **네스프레소 1대**다. 다른 장비에서 범용 정책의 FC율은 아직 측정하지 않았다 → 두 번째 장비 영상이 필요하다.
- AI_ASSIST의 "확인됨"(FC 0.8%)도 0은 아니다. 안전과 직결된 Step은 전수자가 검토 화면에서 capability를 ASSISTED_MANUAL로 내릴 수 있게 하는 것이 다음 작업이다.
- temporal_roi 임계값은 전수자 촬영 거리 기준이다. 수행자가 훨씬 가깝거나 멀면 움직임 에너지 크기가 달라진다.
  - 완화책: ROI 크기 정규화. 실기기 측정이 필요하다.
