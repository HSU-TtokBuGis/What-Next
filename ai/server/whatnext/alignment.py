"""전수자 시점 맞추기 안내 (view_align/1).

E8에서 전수자 영상 기반 보정이 실패한 원인은 시점 차이였다 (전수자: 위에서 가까이 / 수행자: 정면 원거리).
PiP로 전수자 '시작 전' 장면을 보여 주는 것에 더해, 수행자 카메라가 그 장면과 얼마나 다른지 알려 준다.

  같은 검출기(GDINO)로 전수자 장면과 현재 frame에서 장비(equipment_en, 없으면 Step 대상) 상자를 찾고
  정규화 중심(cx, cy)과 면적 비율을 비교한다.
    면적비 < 0.55 → "조금 더 가까이"     > 1.8 → "조금 뒤로 (장비가 다 보이게)"
    중심 차이 > 0.14 → 카메라를 그 방향으로 (장비가 화면 오른쪽에 치우치면 카메라를 오른쪽으로)
  score = 1 − (중심 거리 + |log 면적비|/2) 를 0–1로 자른 값. aligned = 힌트 없음.
판정(COMPLETE)을 바꾸지 않는다 — 안내만 한다.
"""

import io
import math
import threading
import time

from PIL import Image, ImageOps

AREA_NEAR, AREA_FAR, CENTER_TOL = 0.55, 1.8, 0.14


def _norm_box(img, box):
    w, h = img.size
    x0, y0, x1, y1 = box
    return {"cx": (x0 + x1) / 2 / w, "cy": (y0 + y1) / 2 / h, "area": max(1e-6, (x1 - x0) * (y1 - y0) / (w * h))}


def compare(ref, live):
    """ref/live: {"cx","cy","area"} (0–1). 반환 (score, hints)."""
    hints = []
    ratio = live["area"] / ref["area"]
    if ratio < AREA_NEAR:
        hints.append("조금 더 가까이 비춰 주세요")
    elif ratio > AREA_FAR:
        hints.append("조금 뒤로 물러나 장비가 다 보이게 해 주세요")
    dx, dy = live["cx"] - ref["cx"], live["cy"] - ref["cy"]
    if abs(dx) > CENTER_TOL:
        hints.append("카메라를 오른쪽으로 조금 옮겨 주세요" if dx > 0 else "카메라를 왼쪽으로 조금 옮겨 주세요")
    if abs(dy) > CENTER_TOL:
        hints.append("카메라를 아래쪽으로 조금 내려 주세요" if dy > 0 else "카메라를 위쪽으로 조금 올려 주세요")
    dist = math.hypot(dx, dy) + abs(math.log(ratio)) / 2
    return round(max(0.0, min(1.0, 1.0 - dist)), 3), hints


class ViewAligner:
    def __init__(self, detector, *, min_score=0.25, max_edge=640):
        self.det, self.min_score, self.max_edge = detector, min_score, max_edge
        self._ref = {}
        self._lock = threading.Lock()

    def _open(self, src):
        im = Image.open(io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else src)
        im.draft("RGB", (self.max_edge, self.max_edge))
        im = ImageOps.exif_transpose(im).convert("RGB")      # 휴대폰 사진의 EXIF 회전 (E15에서 발견: iPhone 사진 104장 모두 회전 6)
        im.thumbnail((self.max_edge, self.max_edge))
        return im

    def _box(self, img, label):
        dets, _ = self.det.detect(img, [label])
        dets = [d for d in dets if d.label == label and d.score >= self.min_score]
        return max(dets, key=lambda d: d.score) if dets else None

    def reference(self, key, ref_path, label):
        with self._lock:
            if key not in self._ref:
                img = self._open(str(ref_path))
                d = self._box(img, label)
                self._ref[key] = _norm_box(img, d.box) if d else None
            return self._ref[key]

    def align(self, frame, *, key, ref_path, label):
        t0 = time.perf_counter()
        base = {"contract": "view_align/1", "label": label}
        if not ref_path or not label:
            return {**base, "available": False, "reason": "전수자 장면 또는 장비 이름 없음"}
        ref = self.reference(key, ref_path, label)
        if ref is None:
            return {**base, "available": False, "reason": f"전수자 장면에서 '{label}'을 찾지 못함"}
        img = self._open(frame)
        d = self._box(img, label)
        if d is None:
            return {**base, "available": True, "aligned": False, "score": 0.0, "hints": ["장비가 화면에 보이게 비춰 주세요"],
                    "ref": ref, "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
        live = _norm_box(img, d.box)
        score, hints = compare(ref, live)
        return {**base, "available": True, "aligned": not hints, "score": score, "hints": hints,
                "ref": {k: round(v, 3) for k, v in ref.items()}, "live": {k: round(v, 3) for k, v in live.items()},
                "detector_score": round(d.score, 3), "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
