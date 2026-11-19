"""s06 개발(dev) 데이터: 전수자 원본 영상에서 대표 프레임 28장 추출 + annotation.

  ai/.venv/Scripts/python server/scripts/build_s06_dev_set.py

- 원본: ai/test/inputs/test1_nespressoMachine.mp4 (공용 자산, 읽기만). static_spatial_v1(Test Set)과 다른 데이터다.
- 의미: Procedure s06 "헤드를 누르면서 레버를 왼쪽으로 돌려 잠근다" /
  완료 기준 "헤드가 닫혀 있고 레버가 화면 기준 왼쪽(약 9시 위치)에 있다" (object state).
- 영상 속 레버 상태 (프레임 대조): 8–10 s 5시(잠기지 않음) → 11–12 s 손으로 여는 중 → 13–20 s 헤드 열림 →
  21.5–22 s 손이 헤드를 눌러 레버 가림 → 22.5–23 s 6시 → 23.5–26.75 s 손으로 돌리는 중 → 27.25–152.5 s 9시(잠김) →
  153–156 s 손으로 다시 여는 중(s10) → 156.5–158 s 헤드 열림 → 161–163 s 헤드 닫힘 + 레버 5시 (s12, 잠그지 않음).
- 9시 구간(추출 중 약 2분)은 거의 같은 프레임이므로 간격을 두고 일부만 쓴다.
- 라벨은 Claude가 프레임을 직접 보고 붙였다 (label_source = claude_visual_annotation, human_verified = false). 사람 검수 필요.
- GT 원칙: COMPLETE = 헤드 닫힘 + 레버 9시 + 손이 레버를 잡고 있지 않음.
  손이 레버를 잡고 돌리는 중이면 레버가 9시 근처여도 INCOMPLETE(action_in_progress).
  레버가 손에 가려 위치를 알 수 없으면 UNKNOWN.
"""

import hashlib
import json
import subprocess
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
VIDEO = AI / "test" / "inputs" / "test1_nespressoMachine.mp4"
OUT = AI / "server" / "data" / "dev" / "s06_expert_v1"
C, I, U = "COMPLETE", "INCOMPLETE", "UNKNOWN"
FRAMES = [
    (9.0, I, "lever_unlocked", "헤드 닫힘, 레버 약 5시 (잠기지 않음), 손 없음"),
    (10.0, I, "lever_unlocked_hand_near", "레버 약 5시, 손가락이 레버 쪽을 가리킴 (레버를 잡지는 않음)"),
    (12.0, I, "action_in_progress", "손이 레버를 잡고 돌리는 중 (헤드 여는 중)"),
    (15.0, I, "head_open", "헤드가 위로 열려 있음"),
    (21.5, U, "occluded", "손이 헤드를 눌러 레버가 가려짐"),
    (22.0, U, "occluded", "손이 헤드를 눌러 레버가 가려짐"),
    (22.75, I, "lever_6oclock", "헤드 닫힘, 레버 약 6시, 손은 헤드 오른쪽 위"),
    (23.5, I, "action_in_progress", "손이 레버를 잡고 왼쪽으로 돌리는 중 (약 6–7시)"),
    (24.5, I, "action_in_progress", "손이 레버를 돌리는 중 (약 7시)"),
    (25.5, I, "action_in_progress", "손이 레버를 돌리는 중 (약 8시)"),
    (26.75, I, "action_in_progress", "레버가 9시 근처지만 손이 레버를 잡고 있음"),
    (27.25, C, "locked_hand_near", "레버 9시, 손은 헤드 오른쪽 (레버에서 떨어짐)"),
    (30.0, C, "locked_hand_near", "레버 9시, 손가락이 상단 버튼을 누름 (레버와 무관)"),
    (40.0, C, "locked", "레버 9시, 손 없음"),
    (60.0, C, "locked", "레버 9시, 손 없음"),
    (100.0, C, "locked", "레버 9시, 손 없음 (추출 중)"),
    (140.0, C, "locked", "레버 9시, 손 없음"),
    (150.0, C, "locked", "레버 9시, 손 없음"),
    (152.5, C, "locked", "레버 9시, 손 없음"),
    (153.0, U, "ambiguous", "레버 9시지만 손이 레버를 잡으러 다가옴 (다음 Step 시작)"),
    (153.25, U, "occluded", "손이 레버 위를 덮어 레버 위치가 보이지 않음"),
    (154.0, I, "action_in_progress", "손이 레버를 잡고 오른쪽으로 돌리기 시작 (레버 일부만 보임)"),
    (155.0, I, "action_in_progress", "손이 레버를 돌리는 중 (약 6–7시)"),
    (156.0, I, "action_in_progress", "손이 레버를 잡고 있음 (약 5시)"),
    (156.5, I, "head_partially_open", "헤드가 들리기 시작함"),
    (158.0, I, "head_open", "헤드가 열려 있음 (캡슐 배출 후)"),
    (161.5, I, "lever_unlocked", "헤드 닫힘, 레버 약 5시, 손 없음 (전수자가 마지막에 잠그지 않음)"),
    (163.0, I, "lever_unlocked", "헤드 닫힘, 레버 약 5시, 손 없음"),
]


def main():
    img_dir = OUT / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    samples = []
    for t, label, subtype, note in FRAMES:
        fid = f"s06dev_t{t:06.2f}".replace(".", "_")
        path = img_dir / f"{fid}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t}", "-i", str(VIDEO), "-frames:v", "1", "-q:v", "2",
                        str(path)], check=True)
        samples.append({"frame_id": fid, "timestamp_s": t, "step_id": "s06", "label": label, "subtype": subtype,
                        "note": note, "image": f"images/{fid}.jpg", "source_video": "test/inputs/test1_nespressoMachine.mp4",
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "label_source": "claude_visual_annotation", "human_verified": False})
    counts = {k: sum(s["label"] == k for s in samples) for k in (C, I, U)}
    meta = {
        "dataset_id": "s06_expert_v1", "role": "development (Focus Area · choice · threshold 결정 전용)",
        "not_test_set": "static_spatial_v1(29장)과 다른 데이터", "source_video": "test/inputs/test1_nespressoMachine.mp4",
        "step_id": "s06",
        "labels": {"COMPLETE": "헤드 닫힘 + 레버 화면 기준 왼쪽(약 9시) + 손이 레버를 잡고 있지 않음",
                   "INCOMPLETE": "레버 5–8시 / 손으로 레버를 돌리는 중 / 헤드가 열려 있음",
                   "UNKNOWN": "손이 레버를 가림 / 잠금 상태에서 손이 레버로 다가오는 순간"},
        "human_review_needed": "전체 28장. 특히 26.75(9시 근처+손), 27.25(손을 막 뗀 직후), 153.0(손 접근)",
        "counts": counts, "n": len(samples), "samples": samples}
    (OUT / "annotations.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(OUT, counts)


if __name__ == "__main__":
    main()
