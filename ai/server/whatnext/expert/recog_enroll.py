"""장비 인식 등록 — 전수자 영상 전체에서 여러 각도의 장비 crop을 모은다 (6라운드).

E11: 등록 이미지가 Step 완료·시작 장면 8장뿐(대부분 정면) → 프린터 뒷면·옆면 화면에서 다른 장비로 오인식 (6/10).
NVIDIA Retail Object Recognition (DINOv2 + 최근접 이웃): "어떤 각도를 참조 집합에 넣느냐가 시점 범위를 정한다".
→ 영상 전체를 every초 간격으로 훑어 장비가 검출된 장면의 crop을 저장 (skill_dir/recognition/vNN.jpg + views.json).
"""

import io
import json

from PIL import Image


def enroll_views(video, label, detector, frame_fn, duration, *, every=3.0, min_score=0.3, max_n=30, exclude=()):
    """반환 [(t, jpeg_crop, score)]. exclude = [(t0, t1)] 평가용으로 비워 둘 구간."""
    out, t = [], 0.5
    while t < duration - 0.3 and len(out) < max_n:
        if not any(a <= t <= b for a, b in exclude):
            img = Image.open(io.BytesIO(frame_fn(t))).convert("RGB")
            img.thumbnail((640, 640))
            dets, _ = detector.detect(img, [label])
            dets = [d for d in dets if d.label == label and d.score >= min_score]
            if dets:
                d = max(dets, key=lambda d: d.score)
                b = io.BytesIO()
                img.crop(tuple(int(v) for v in d.box)).save(b, "JPEG", quality=90)
                out.append((round(t, 2), b.getvalue(), round(d.score, 3)))
        t += every
    return out


def save_views(skill_dir, views, label):
    d = skill_dir / "recognition"
    d.mkdir(parents=True, exist_ok=True)
    meta = []
    for i, (t, jpg, score) in enumerate(views):
        (d / f"v{i:02d}.jpg").write_bytes(jpg)
        meta.append({"file": f"v{i:02d}.jpg", "t": t, "score": score})
    (d / "views.json").write_text(json.dumps({"label": label, "views": meta}, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(meta)
