"""s01 개발(dev) 데이터: 전수자 원본 영상에서 대표 프레임 30장 추출 + annotation.

  ai/.venv/Scripts/python server/scripts/build_s01_dev_set.py

- 원본: ai/test/inputs/test1_nespressoMachine.mp4 (공용 자산, 읽기만)
- static_spatial_v1 29장(Test Set)과 완전히 다른 데이터다. verifier 설계/threshold/reference는 이 dev set에서만 정한다.
- 라벨은 Claude가 프레임을 직접 보고 붙였다 (label_source = claude_visual_annotation, 사람 검수 전).
- action_in_progress(손으로 컵을 잡고 놓는 중)는 INCOMPLETE.
"""

import hashlib
import json
import subprocess
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
VIDEO = AI / "test" / "inputs" / "test1_nespressoMachine.mp4"
OUT = AI / "server" / "data" / "dev" / "s01_expert_v1"

C, I, U = "COMPLETE", "INCOMPLETE", "UNKNOWN"
# (timestamp_s, label, subtype, note)
FRAMES = [
    (0.0, I, "cup_missing", "컵이 화면에 없음. 머신 앞 카운터에 드립 트레이만 있음 (영상 시작부터 컵이 화면 밖)"),
    (3.0, I, "cup_missing", "컵 없음, 드립 트레이만"),
    (4.5, I, "cup_missing", "컵 없음, 카메라가 머신 쪽으로 이동"),
    (5.5, I, "cup_missing", "컵 없음, 드립 트레이만"),
    (6.0, I, "cup_missing", "컵 없음 (컵이 들어오기 직전)"),
    (6.25, I, "cup_moving", "손에 든 컵이 화면 왼쪽 아래에서 들어옴"),
    (6.5, I, "approaching_target", "손에 든 컵이 드립 트레이 위로 접근"),
    (6.75, I, "placing_cup", "손이 손잡이를 잡고 컵을 내려놓는 중"),
    (7.0, I, "placing_cup", "손이 손잡이를 잡은 채 컵이 목표 위치에 있음"),
    (7.5, I, "placing_cup", "손이 손잡이를 잡은 채"),
    (8.0, I, "placing_cup", "손이 손잡이를 잡은 채"),
    (8.25, I, "placing_cup", "손이 손잡이에서 떨어지기 직전"),
    (8.5, U, "releasing_blur", "손을 떼는 순간, motion blur — 완료 여부 판단 보류"),
    (8.75, C, "hand_released_after_placement", "손을 뗐고 컵이 머신 정면 아래 드립 트레이 위에 있음"),
    (9.0, C, "hand_released_after_placement", "컵 정위치, 손 없음"),
    (9.5, C, "cup_correctly_placed", "컵 정위치, 손가락이 머신 버튼 쪽 (컵과 무관)"),
    (11.0, C, "cup_correctly_placed", "컵 정위치, 손이 레버 조작"),
    (14.0, C, "cup_correctly_placed", "컵 정위치, 헤드 열림 + 손"),
    (18.0, C, "cup_correctly_placed", "컵 정위치, 헤드 열림 + 캡슐 넣는 손"),
    (22.0, C, "cup_correctly_placed", "컵 정위치, 손이 헤드 위"),
    (30.0, C, "cup_correctly_placed", "컵 정위치, 손가락이 버튼 위"),
    (40.0, C, "cup_correctly_placed", "컵 정위치, 손 없음"),
    (55.0, C, "cup_correctly_placed", "컵 정위치, 손 없음"),
    (75.0, C, "cup_correctly_placed", "컵 정위치, 커피 추출 중"),
    (100.0, C, "cup_correctly_placed", "컵 정위치, 커피 추출 중"),
    (130.0, C, "cup_correctly_placed", "컵 정위치, 커피 추출 중"),
    (145.0, C, "cup_correctly_placed", "컵 정위치, 커피가 찬 컵"),
    (152.0, C, "cup_correctly_placed", "컵 정위치, 커피가 찬 컵"),
    (158.0, C, "cup_correctly_placed", "컵 정위치, 헤드 열림 + 손"),
    (162.0, C, "cup_correctly_placed", "컵 정위치, 헤드 닫힘"),
]


def main():
    img_dir = OUT / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    samples = []
    for t, label, subtype, note in FRAMES:
        fid = f"s01dev_t{t:06.2f}".replace(".", "_")
        path = img_dir / f"{fid}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t}", "-i", str(VIDEO), "-frames:v", "1",
                        "-q:v", "2", str(path)], check=True)  # ffmpeg가 회전 메타데이터를 적용 (1080x1920 세로)
        samples.append({"frame_id": fid, "timestamp_s": t, "step_id": "s01", "label": label, "subtype": subtype,
                        "note": note, "image": f"images/{fid}.jpg", "source_video": "test/inputs/test1_nespressoMachine.mp4",
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "label_source": "claude_visual_annotation", "human_verified": False})
    counts = {k: sum(s["label"] == k for s in samples) for k in (C, I, U)}
    meta = {
        "dataset_id": "s01_expert_v1", "role": "development (verifier 설계 · reference · threshold 결정 전용)",
        "not_test_set": "static_spatial_v1(29장)과 완전히 다른 데이터. 이 dev set 결과로 test set을 해석하지 않는다",
        "source_video": "test/inputs/test1_nespressoMachine.mp4", "step_id": "s01",
        "labels": {"COMPLETE": "컵이 추출구 예상 낙하 위치 아래에 놓였고 손을 뗌",
                   "INCOMPLETE": "컵 없음 / 손에 든 상태 / 이동·접근·놓는 중 (action_in_progress 포함)",
                   "UNKNOWN": "판단 보류 (motion blur 등)"},
        "observability_note": "영상에서 컵은 화면 밖에서 들어오므로 'before pickup'은 관찰되지 않는다 → cup_missing으로 기록",
        "counts": counts, "n": len(samples), "samples": samples,
    }
    (OUT / "annotations.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(OUT, counts)


if __name__ == "__main__":
    main()
