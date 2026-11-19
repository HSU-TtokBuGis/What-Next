"""TemporalROIVerifier — recent window(여러 frame)에서 ROI 움직임으로 '진행 중(ACTIVE) / 멈춤(STILL)'을 판정한다.

  sample.image = [JPEG bytes | path, ...]   (client가 window_sec 동안 fps로 모은 frame, 시간 순)
  → window 첫 frame에서 reference object 검출 → 상대 ROI
  → phase correlation 손떨림 보정 (temporal.estimate_shifts) → 보정된 ROI crop
  → motion energy → ACTIVE(≥ active_min) / STILL(≤ still_max) / 그 사이 UNKNOWN

이 verifier는 window 1개의 상태만 낸다. 'COMPLETE'는 세션의 TemporalGate가 결정한다:
  ACTIVE를 한 번 이상 본 뒤 STILL이 still_windows_required번 연속 → COMPLETE
  (E4: 추출 시작 전·초반 가는 줄기 구간은 화면이 거의 멈춰 있어 STILL 하나로 COMPLETE를 내면 False COMPLETE)
"""

import io
import json
import time

import numpy as np

from ..benchmark import EvidenceResult, EvidenceVerifier
from ..temporal import estimate_shifts, motion_features, stabilized_crops, to_gray
from .object_presence import roi_to_pixels
from .safety import COMPLETE, INCOMPLETE, UNKNOWN

MAX_SHIFT_FRAC = 0.12     # window 안 누적 이동이 긴 변의 12%를 넘으면 카메라가 크게 움직인 것 → UNKNOWN


def _open(src):
    from PIL import Image, ImageOps
    im = Image.open(io.BytesIO(src)) if isinstance(src, (bytes, bytearray)) else Image.open(src)
    return ImageOps.exif_transpose(im).convert("RGB")


class TemporalROIVerifier(EvidenceVerifier):
    verifier_type = "temporal_roi"
    window_input = True

    def __init__(self, spec, detector, *, gates=(), image_loader=None, name=None, use_gates=True, actor_providers=None,
                 work_edge=480):
        self.spec, self.detector, self.work_edge = spec, detector, work_edge
        self.t = spec.temporal
        self.name = name or f"{self.verifier_type}:{spec.spec_id}"
        self.last = None

    def assess(self, step, sample):
        t0 = time.perf_counter()
        frames = sample.image if isinstance(sample.image, (list, tuple)) else [sample.image]
        ev = {"verifier_type": self.verifier_type, "spec_id": self.spec.spec_id, "n_frames": len(frames),
              "signal": self.t.get("signal"), "window_state": None}
        if len(frames) < 4:
            return self._finish(ev, t0, UNKNOWN, "window_too_short", f"frame {len(frames)}장 (최소 4장)")
        imgs = [_open(f) for f in frames]
        if len({im.size for im in imgs}) != 1:
            return self._finish(ev, t0, UNKNOWN, "frame_size_changed", "window 안에서 화면 방향/크기가 바뀜")
        grays = [to_gray(im, self.work_edge) for im in imgs]
        h, w = grays[0].shape
        small = imgs[0].copy()
        small.thumbnail((self.work_edge, self.work_edge))
        label = (self.spec.reference_object or {}).get("label")
        fa = self.spec.focus_area
        if fa["frame"] == "reference":
            dets, _ = self.detector.detect(small, [label])
            refs = [d for d in dets if d.label == label]
            ref = max(refs, key=lambda d: d.score) if refs else None
            ev["reference_confidence"] = ref.score if ref else None
            if ref is None or ref.score < float((self.spec.reference_object or {}).get("min_score", 0.25)):
                return self._finish(ev, t0, UNKNOWN, "reference_not_confident", f"'{label}'를 찾지 못함")
            roi, _ = roi_to_pixels(fa["box"], "reference", ref.box, (w, h))
        else:
            roi, _ = roi_to_pixels(fa["box"], "image", None, (w, h))
        roi = (max(0.0, roi[0]), max(0.0, roi[1]), min(float(w), roi[2]), min(float(h), roi[3]))
        if roi[2] - roi[0] < 4 or roi[3] - roi[1] < 4:
            return self._finish(ev, t0, UNKNOWN, "roi_out_of_frame", "확인 영역이 화면 밖")
        shifts = estimate_shifts(grays)
        max_shift = max(float(np.hypot(dx, dy)) for dx, dy, _ in shifts)
        ev.update(roi_px=[round(v, 1) for v in roi], work_size=[w, h], max_shift_px=round(max_shift, 1),
                  stabilization="phase_correlation")
        if max_shift > MAX_SHIFT_FRAC * max(w, h):
            return self._finish(ev, t0, UNKNOWN, "camera_moved", f"카메라 이동이 큼 ({max_shift:.0f}px)")
        feat = motion_features(stabilized_crops(grays, roi, shifts))
        if feat is None:
            return self._finish(ev, t0, UNKNOWN, "roi_left_frame", "보정 후 확인 영역이 화면 밖으로 나감")
        ev["features"] = feat
        e = feat["energy"]
        if e <= float(self.t["still_max"]):
            ev["window_state"] = "STILL"
            return self._finish(ev, t0, COMPLETE, "window_still", f"움직임 {e:.2f} ≤ {self.t['still_max']}")
        if e >= float(self.t["active_min"]):
            ev["window_state"] = "ACTIVE"
            return self._finish(ev, t0, INCOMPLETE, "window_active", f"움직임 {e:.2f} ≥ {self.t['active_min']} (진행 중)")
        ev["window_state"] = "BETWEEN"
        return self._finish(ev, t0, UNKNOWN, "window_ambiguous", f"움직임 {e:.2f} (경계)")

    def _finish(self, ev, t0, label, rule, reason):
        ev.update(final_result=label, rule=rule, reason=reason,
                  latency_ms={"total_in_verifier": round((time.perf_counter() - t0) * 1000, 1)})
        self.last = ev
        return EvidenceResult(label, evidence=json.dumps(ev, ensure_ascii=False))


class TemporalGate:
    """세션·Step별 시간 누적. verifier window 결과 → 최종 COMPLETE / INCOMPLETE / UNKNOWN."""

    def __init__(self, require_active_first=True, still_windows_required=2):
        self.require_active, self.need = require_active_first, still_windows_required
        self.seen_active, self.still_streak = 0, 0

    def update(self, window_state):
        if window_state == "ACTIVE":
            self.seen_active += 1
            self.still_streak = 0
            return INCOMPLETE, "temporal_active"
        if window_state == "STILL":
            self.still_streak += 1
            if self.require_active and not self.seen_active:
                return INCOMPLETE, "temporal_not_started"
            if self.still_streak >= self.need:
                return COMPLETE, "temporal_stopped"
            return UNKNOWN, "temporal_confirming"
        self.still_streak = 0
        return UNKNOWN, "temporal_uncertain"

    def snapshot(self):
        return {"seen_active": self.seen_active, "still_streak": self.still_streak, "still_required": self.need}
