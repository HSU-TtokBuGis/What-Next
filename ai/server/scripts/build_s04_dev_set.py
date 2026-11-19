"""s04 개발(dev) 데이터: 전수자 원본 영상에서 대표 프레임 24장 추출 + annotation.

  ai/.venv/Scripts/python server/scripts/build_s04_dev_set.py

- 원본: ai/test/inputs/test1_nespressoMachine.mp4 (공용 자산, 읽기만). static_spatial_v1(Test Set)과 다른 데이터다.
- 의미: Procedure s04 "캡슐을 홀더에 맞춰 넣는다" / 완료 기준 "캡슐이 홀더 안에 (은박 면이 위로 보이게) 놓여 있다".
  이번 verifier는 '홀더 안에 있는가'(containment)를 판정한다. 은박 면 방향(상태)은 판정 대상이 아니다.
- 라벨은 Claude가 프레임을 직접 보고 붙였다 (label_source = claude_visual_annotation, 사람 검수 전).
- 실제 영상에 있는 상태만 넣었다. COMPLETE 구간(캡슐이 홀더에 놓이고 헤드가 닫히기 전)은 약 1.5 s뿐이다.
"""

import hashlib
import json
import subprocess
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
VIDEO = AI / "test" / "inputs" / "test1_nespressoMachine.mp4"
OUT = AI / "server" / "data" / "dev" / "s04_expert_v1"
C, I, U = "COMPLETE", "INCOMPLETE", "UNKNOWN"
FRAMES = [
    (12.0, U, "occluded", "헤드가 닫혀 있어 홀더가 보이지 않음 (레버로 여는 중)"),
    (13.0, I, "target_missing", "헤드가 열렸고 홀더가 비어 있음"),
    (14.0, I, "target_missing", "홀더 비어 있음, 손이 헤드를 들어 올림"),
    (15.0, I, "target_missing", "홀더 비어 있음"),
    (15.5, I, "outside_roi", "손이 오른쪽 그릇에서 캡슐을 꺼내는 중 (캡슐은 홀더 밖)"),
    (16.0, I, "outside_roi", "캡슐을 쥔 손이 그릇 쪽 (홀더 밖)"),
    (16.5, I, "target_missing", "홀더 비어 있음, 캡슐은 화면 밖 손에"),
    (17.0, I, "approaching", "손에 든 캡슐이 홀더 위로 접근"),
    (17.5, I, "action_in_progress", "손이 캡슐을 비스듬히 홀더에 가져감"),
    (18.0, I, "action_in_progress", "손이 캡슐을 홀더 위에서 맞추는 중 (부분 걸침)"),
    (18.5, I, "action_in_progress", "손가락이 캡슐을 홀더에 누르는 중"),
    (18.75, I, "action_in_progress", "손가락이 캡슐 위에 있음"),
    (19.0, U, "ambiguous", "손을 떼는 순간 (motion blur) — 판단 보류"),
    (19.25, C, "inside_roi", "캡슐이 홀더 안, 손 없음"),
    (19.5, C, "inside_roi", "캡슐이 홀더 안, 손 없음"),
    (20.0, C, "inside_roi", "캡슐이 홀더 안, 손은 헤드 위 (캡슐과 무관)"),
    (20.5, C, "inside_roi", "캡슐이 홀더 안, 손이 헤드를 내리는 중"),
    (20.75, C, "inside_roi", "헤드가 내려오지만 캡슐은 홀더 안에 보임"),
    (21.0, U, "occluded", "헤드가 거의 닫혀 홀더가 가려짐"),
    (156.75, U, "occluded", "헤드가 닫혀 있음 (추출 후, 레버 조작 중)"),
    (157.0, U, "partial_containment", "헤드가 열리며 사용한 캡슐이 홀더에서 비스듬히 빠지는 중"),
    (157.25, I, "outside_roi", "사용한 캡슐이 헤드와 함께 들려 홀더 밖, 홀더 비어 있음"),
    (158.0, I, "target_missing", "캡슐 배출 후 홀더 비어 있음"),
    (159.0, I, "target_missing", "홀더 비어 있음, 손이 헤드를 잡음"),
]


def main():
    img_dir = OUT / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    samples = []
    for t, label, subtype, note in FRAMES:
        fid = f"s04dev_t{t:06.2f}".replace(".", "_")
        path = img_dir / f"{fid}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t}", "-i", str(VIDEO), "-frames:v", "1", "-q:v", "2",
                        str(path)], check=True)
        samples.append({"frame_id": fid, "timestamp_s": t, "step_id": "s04", "label": label, "subtype": subtype,
                        "note": note, "image": f"images/{fid}.jpg", "source_video": "test/inputs/test1_nespressoMachine.mp4",
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "label_source": "claude_visual_annotation", "human_verified": False})
    counts = {k: sum(s["label"] == k for s in samples) for k in (C, I, U)}
    meta = {
        "dataset_id": "s04_expert_v1", "role": "development (verifier 설계 · ROI · threshold 결정 전용)",
        "not_test_set": "static_spatial_v1(29장)과 다른 데이터", "source_video": "test/inputs/test1_nespressoMachine.mp4",
        "step_id": "s04",
        "labels": {"COMPLETE": "캡슐이 홀더 안에 놓여 있고 손이 캡슐을 다루지 않음",
                   "INCOMPLETE": "홀더가 보이고 캡슐이 없거나 홀더 밖 / 손으로 넣는 중",
                   "UNKNOWN": "홀더가 가려짐 / 손을 떼는 순간 / 부분 걸침으로 판단 보류"},
        "scope_note": "완료 기준의 '은박 면이 위로'(방향)는 이 dev set과 verifier의 판정 대상이 아니다",
        "counts": counts, "n": len(samples), "samples": samples}
    (OUT / "annotations.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(OUT, counts)


if __name__ == "__main__":
    main()
