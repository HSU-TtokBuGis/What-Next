# 손떨림 보정 검토 (HANDHELD_AUTO + 시간 상태 window)

## 1. v2 구현 검토

`motion_estimator.js`(v2 HANDHELD_AUTO)의 구성과 판단은 다음과 같다.

| 구성 | 평가 |
|---|---|
| 192px luma sample, 3×3 blur, coarse-to-fine translation 탐색(±14px) + 밝기 offset 보정 | 맞는 선택이다. 휴대폰 손떨림의 대부분은 짧은 시간의 평행 이동이다. 노드 기준 약 4.7 ms/sample |
| 보정 후 residual grid → `VERY_STABLE / HANDHELD_OK / MANIPULATION / LARGE_CAMERA_MOVE` | 맞다. "카메라가 움직였다"와 "작업물이 움직였다"를 나눈다 |
| MANIPULATION 2 sample 연속일 때만 material scene 변경, 분석 중 손떨림만 있으면 결과 유지 | 맞다. STRICT는 1~2px 흔들림에도 결과를 버렸다 |
| best-frame(선명도 − residual), 600ms 이내 frame만 | 맞다 |
| overlay translation 추적, 8% 넘으면 숨김 | 맞다. 회전·scale은 추적하지 않는다는 한계를 문서에 적어 두었다 |
| **기본값이 MANUAL_TRIGGER**, HANDHELD는 `?check_mode=handheld` 실험 | **바꿈.** 손에 든 휴대폰이 기본 사용 형태다. synthetic 측정에서 STRICT는 손에 든 idle sample의 91~100%를 막았고, HANDHELD는 18~26%만 막았다 |
| 임계값 0.055는 synthetic calibration 값 (실제 iPhone 아님) | 유지하되 **실기기 calibration이 필요하다** (`?debug=1` → IDLE/작업 측정 → `performer_motion_calib.py`) |
| 시간 상태 Step에는 적용 안 됨 | **추가.** 아래 2절 |

## 2. server에서 추가·변경한 것

1. **기본 trigger mode = HANDHELD_AUTO** (`performer_ui.js parseCheckMode`).
   - `?check_mode=manual|strict`로 비교 실험이 가능하다. 모드 전환 버튼은 `?debug=1`에서만 보인다.
2. **서버 측 window 손떨림 보정** (`whatnext/temporal.py`, `verifiers/temporal_roi.py`)
   - 클라이언트가 3초 × 4fps frame 묶음을 보낸다.
   - 서버는 인접 frame의 **FFT 위상상관(phase correlation)**으로 전역 이동을 subpixel까지 추정한다. 누적한 뒤 frame0 기준으로 ROI를 따라가며 자른다.
   - 누적 이동이 긴 변의 12%를 넘으면 `camera_moved` → UNKNOWN이다. 판정하지 않는다.
   - 전역 밝기 변화(자동 노출)는 ROI 평균을 빼서 제거한다.
   - 구현은 numpy만 쓴다(OpenCV 없이). Android에서는 같은 식을 Y plane에 적용하면 된다.
3. **E4 결과**: 손떨림(±2.5% 무작위 이동)을 넣었을 때 흐름 판별 AUC가 보정 없이 0.55, 보정 후 0.92다.
   - 원본(전수자가 손에 들고 찍은 영상)에서도 0.90 → 0.94로 올랐다.
4. **테스트**:
   - `test_phase_correlation_recovers_shift`: 알려진 (-7, +5)px 이동을 ±0.6px 안으로 복원한다.
   - `test_temporal_verifier_stabilized_motion`: 손떨림만 있는 장면 = STILL, ROI 안 흐름 = ACTIVE.

## 3. 아직 하지 않은 것 (우선순위 순)

1. 실기기(iPhone/Android) IDLE·작업 calibration. synthetic 값을 실측으로 대체한다.
2. Android IMU 결합: gyro 회전 속도로 LARGE_CAMERA_MOVE를 바로 판정하고, gyro 적분으로 translation 탐색 중심을 준다. 결합 지점은 `classifyMotion` 입력이다(v2 문서 §12).
3. 회전·scale 보정(affine 위상상관 또는 특징점 homography). 현재는 큰 회전이면 판정하지 않는 쪽으로 안전하게 처리한다.
