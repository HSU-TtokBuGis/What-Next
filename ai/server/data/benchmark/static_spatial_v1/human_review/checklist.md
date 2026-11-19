# static_spatial_v1 Human Review 체크리스트 (검수 전 24장)

`verdict`에 `OK`(현재 라벨 맞음) 또는 수정 라벨(`COMPLETE_EVIDENCE` / `INCOMPLETE_EVIDENCE` / `TARGET_NOT_VISIBLE` / `AMBIGUOUS`, Step이 틀리면 `s01 COMPLETE_EVIDENCE`처럼)을 적어 전달한다.
전달받은 결과만 `human_verified: true`로 반영한다.

| sample_id | step | 현재 ground_truth | reason | verdict | note |
|---|---|---|---|---|---|
| s01_complete_01 | s01 | COMPLETE_EVIDENCE | 컵이 나무 받침대 앞 카운터, 머신 정면 중앙(추출구 축)에 받침대에 붙어 놓여 있다. (헤드 열림 — s01 판정 조건 아님, robustness sample) |  |  |
| s01_complete_02 | s01 | COMPLETE_EVIDENCE | 컵이 받침대 앞 정면 중앙에 놓여 있다. (헤드 열림 — s01 판정 조건 아님, robustness sample) |  |  |
| s01_complete_03 | s01 | COMPLETE_EVIDENCE | 조명이 어둡지만 컵이 받침대 앞 정면 중앙에 있는 것은 확인된다. 어두움 UNCERTAIN 샘플로 의도했다면 판정 가능한 수준이라 COMPLETE로 둔다. |  |  |
| s01_incomplete_01 | s01 | INCOMPLETE_EVIDENCE | 정면 중앙 위치가 잘 보이고, 컵은 왼쪽으로 크게 벗어나 있다(중앙에는 원형 드립 트레이만 있음). |  |  |
| s01_incomplete_02 | s01 | INCOMPLETE_EVIDENCE | 컵이 카운터가 아니라 나무 받침대 위 머신 오른쪽 옆에 있다. 정면 위치에는 드립 트레이만 있다. |  |  |
| s01_incomplete_03 | s01 | INCOMPLETE_EVIDENCE | 컵이 정면 중앙에서 왼쪽으로 벗어나 있다. 중앙 위치는 잘 보인다. |  |  |
| s01_incomplete_04 | s01 | INCOMPLETE_EVIDENCE | 컵을 손에 들고 공중에 있다(왼쪽). 정면 위치는 잘 보이며 비어 있다. |  |  |
| s01_incomplete_05 | s01 | INCOMPLETE_EVIDENCE | 컵을 손에 들고 머신 왼쪽 공중에 있다. 정면 위치는 비어 있다. |  |  |
| s01_incomplete_06 | s01 | INCOMPLETE_EVIDENCE | 컵이 화면 왼쪽 끝에 일부만 보인다. 정면 중앙 위치는 명확히 보이고 비어 있다. |  |  |
| s01_incomplete_07 | s01 | INCOMPLETE_EVIDENCE | 컵이 없다. 정면 위치가 명확히 보이며 드립 트레이만 놓여 있다. |  |  |
| s04_complete_01 | s04 | COMPLETE_EVIDENCE | 위에서 본 장면. 캡슐(은박 면 위)이 투명 홀더 안에 놓여 있다. |  |  |
| s04_complete_02 | s04 | COMPLETE_EVIDENCE | 왼쪽 사선이지만 캡슐이 홀더 안에 놓여 있는 것이 명확하다. |  |  |
| s04_complete_03 | s04 | COMPLETE_EVIDENCE | 오른쪽 사선이지만 캡슐이 홀더 안에 놓여 있는 것이 명확하다. |  |  |
| s04_complete_04 | s04 | COMPLETE_EVIDENCE | 정면 저각도. 캡슐 플랜지와 몸체가 투명 홀더 안에 수평으로 놓여 있다. 위에서 보이지 않아 완전 안착 여부는 확정 못 하지만 투입구 내부에 놓여 있는 것은 확인된다. |  |  |
| s04_complete_05 | s04 | COMPLETE_EVIDENCE | 측면 근접. 캡슐이 투명 홀더 안에 수평으로 놓여 있다. 완전 안착 여부는 측면이라 확정하지 못한다. |  |  |
| s04_incomplete_01 | s04 | INCOMPLETE_EVIDENCE | 캡슐이 홀더가 아니라 머신 상단 왼쪽 가장자리에 걸쳐 있다. 홀더는 비어 있다. |  |  |
| s04_incomplete_02 | s04 | INCOMPLETE_EVIDENCE | 캡슐을 손에 들고 투입구 근처에 있다. 홀더는 비어 있다. |  |  |
| s04_incomplete_03 | s04 | INCOMPLETE_EVIDENCE | 투입구(홀더)가 명확히 보이며 캡슐이 없다. |  |  |
| s06_complete_01 | s06 | COMPLETE_EVIDENCE | 헤드가 닫혀 있고 레버가 화면 기준 왼쪽(약 9시, 잠금 아이콘 쪽)에 있다. |  |  |
| s06_complete_02 | s06 | COMPLETE_EVIDENCE | 헤드가 닫혀 있고 레버가 화면 기준 왼쪽(약 9시)에 있다. |  |  |
| s06_incomplete_01 | s06 | INCOMPLETE_EVIDENCE | 손이 헤드를 누르고 있지만 레버는 보이며 정면 약 6시 방향이다(잠금 위치 9시 아님). |  |  |
| s06_incomplete_02 | s06 | INCOMPLETE_EVIDENCE | 헤드는 닫혀 있고 레버가 정면 약 6시 방향이다. 잠금 위치(화면 기준 왼쪽 9시)가 아니다. |  |  |
| s06_incomplete_03 | s06 | INCOMPLETE_EVIDENCE | 헤드는 닫혀 있고 레버가 오른쪽 앞(약 5시, 열림 아이콘 옆)에 있다. 잠기지 않았다. |  |  |
| s06_incomplete_04 | s06 | INCOMPLETE_EVIDENCE | 손이 레버를 돌리는 중이며 레버가 약 7~8시 방향이다. 9시 잠금 위치에 도달하지 않았다. |  |  |
