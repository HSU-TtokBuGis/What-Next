"""ObjectPresenceVerifier — "승인된 관심 영역(ROI)에 target object가 있는가"를 판정하는 범용 verifier (PTC Focus Area 방식).

object 이름·ROI·threshold는 전부 VerificationSpec에서 받는다. 코드는 특정 장비·Step을 모른다.
ROI 좌표계 (relation.roi_frame):
  "reference" : reference object box 기준. x = (px − ref.x0) / ref_w, y = (py − ref.y1) / ref_w (ref 폭 단위, 아랫변 원점)
  "image"     : 이미지 기준. x = px / W, y = py / H (reference가 없거나 불안정할 때; 시점 변화에 약함)
판정:
  roi_frame=reference인데 reference 미검출·저신뢰              → UNKNOWN
  target 후보(score ≥ candidate, 크기 size_outer 안) 중
    중심이 roi_inner 안 + containment ≥ min_containment + 크기 size_inner 안 + score ≥ complete → COMPLETE
    중심이 roi_outer 안인 후보가 있으나 COMPLETE 조건 미충족 (경계·저신뢰·부분 걸침) → UNKNOWN
  그 외 (target 없음 / 모두 roi_outer 밖)                         → INCOMPLETE
safety gate는 지원하지 않는다 (spec에 gate가 있으면 오류). 손 상호작용은 trigger=user_check 절차로 다룬다.
"""

import json
import time
from dataclasses import asdict

from ..benchmark import EvidenceResult, EvidenceVerifier
from . import bbox
from .safety import COMPLETE, INCOMPLETE, UNKNOWN


def roi_to_pixels(roi, frame, ref_box=None, image_size=None):
    """ROI {"x": [lo, hi], "y": [lo, hi]} → pixel box."""
    if frame == "reference":
        rw = max(bbox.width(ref_box), 1e-6)
        return (ref_box[0] + roi["x"][0] * rw, ref_box[3] + roi["y"][0] * rw,
                ref_box[0] + roi["x"][1] * rw, ref_box[3] + roi["y"][1] * rw), rw
    w, h = image_size
    return (roi["x"][0] * w, roi["y"][0] * h, roi["x"][1] * w, roi["y"][1] * h), w


def presence_decision(spec, detections, image_size):
    rel, rf, tgt = spec.relation, spec.reference_features, spec.target_object
    frame = rel.get("roi_frame", "reference")
    ref_spec = spec.reference_object or {}
    ev = {"roi_frame": frame, "reference": None, "targets": [], "rule": None, "reason": None}
    ref_box = None
    if frame == "reference":
        refs = [d for d in detections if d.label == ref_spec.get("label")]
        ref = max(refs, key=lambda d: d.score) if refs else None
        if ref is None or ref.score < float(ref_spec.get("min_score", 0.0)):
            ev.update(reference=asdict(ref) if ref else None, rule="reference_not_confident",
                      reason=f"reference object '{ref_spec.get('label')}' 미검출 또는 저신뢰 → ROI를 만들 수 없음")
            return UNKNOWN, ev
        ev["reference"], ref_box = asdict(ref), ref.box
    inner, unit = roi_to_pixels(rf["roi_inner"], frame, ref_box, image_size)
    outer, _ = roi_to_pixels(rf["roi_outer"], frame, ref_box, image_size)
    ev.update(roi_inner_px=[round(v, 1) for v in inner], roi_outer_px=[round(v, 1) for v in outer])
    s_in, s_out = rf["size_inner"], rf["size_outer"]
    min_cont = float(rf.get("min_containment", 0.5))
    rows = []
    for t in sorted((d for d in detections if d.label == tgt["label"] and d.score >= float(tgt["candidate_min_score"])),
                    key=lambda d: -d.score):
        size = bbox.width(t.box) / unit
        if not s_out[0] <= size <= s_out[1]:
            continue
        c = bbox.center(t.box)
        cont = bbox.intersection(t.box, inner) / max(bbox.area(t.box), 1e-6)
        rows.append({**asdict(t), "size_ratio": round(size, 4), "containment_ratio": round(cont, 4),
                     "center_inside_inner": bbox.contains_point(inner, c), "center_inside_outer": bbox.contains_point(outer, c),
                     "size_inside_inner": s_in[0] <= size <= s_in[1]})
    ev["targets"] = rows
    hit = [r for r in rows if r["center_inside_inner"] and r["containment_ratio"] >= min_cont and r["size_inside_inner"]
           and r["score"] >= float(tgt["complete_min_score"])]
    if hit:
        ev.update(rule="target_inside_roi", selected=hit[0],
                  reason=f"'{tgt['label']}'가 ROI 안 (score {hit[0]['score']:.2f}, containment {hit[0]['containment_ratio']:.2f})")
        return COMPLETE, ev
    near = [r for r in rows if r["center_inside_outer"]]
    if near:
        ev.update(rule="target_near_roi_or_low_confidence", selected=near[0],
                  reason="ROI 경계·저신뢰·부분 걸침 후보 → 보류")
        return UNKNOWN, ev
    ev.update(rule="target_outside_roi" if rows else "no_target",
              reason="검출된 target이 모두 ROI 밖" if rows else f"'{tgt['label']}' 후보 없음")
    return INCOMPLETE, ev


class ObjectPresenceVerifier(EvidenceVerifier):
    verifier_type = "object_presence"

    def __init__(self, spec, detector, *, gates=(), image_loader=None, name=None, use_gates=True, actor_providers=None):
        if spec.relation.get("type") != "inside_roi":
            raise ValueError(f"object_presence는 relation.type=inside_roi만 지원한다: {spec.relation.get('type')}")
        if gates and use_gates:
            raise ValueError("object_presence는 safety gate를 지원하지 않는다 (trigger=user_check 사용)")
        self.spec, self.detector = spec, detector
        from .spatial_relation import _load_image
        self.image_loader = image_loader or _load_image
        self.max_edge = int(spec.detector.get("input_max_edge", 1024))
        self.labels = spec.base_labels()
        self.name = name or f"{self.verifier_type}:{spec.spec_id or 'spec'}"
        self.last = None

    def assess(self, step, sample):
        if self.spec.step_id and step.step_id != self.spec.step_id:
            raise ValueError(f"spec {self.spec.spec_id}는 step {self.spec.step_id}용이다: {step.step_id}")
        t0 = time.perf_counter()
        img = self.image_loader(sample.image, self.max_edge)
        t1 = time.perf_counter()
        dets, det_ms = self.detector.detect(img, self.labels)
        label, ev = presence_decision(self.spec, dets, img.size)
        sel = ev.get("selected") or {}
        evidence = {
            "verifier_type": self.verifier_type, "spec_id": self.spec.spec_id, "trigger": self.spec.trigger,
            "target_object": self.spec.target_object.get("label"),
            "reference_object": (self.spec.reference_object or {}).get("label"),
            "target_bbox": sel.get("box"), "target_confidence": sel.get("score"),
            "reference_bbox": (ev.get("reference") or {}).get("box"),
            "reference_confidence": (ev.get("reference") or {}).get("score"),
            "roi": {"frame": ev["roi_frame"], "inner_px": ev.get("roi_inner_px"), "outer_px": ev.get("roi_outer_px")},
            "containment_ratio": sel.get("containment_ratio"), "center_inside": sel.get("center_inside_inner"),
            "detected_objects": [asdict(d) for d in dets], "base_result": label, "final_result": label, **ev,
            "image_size": list(img.size),
            "latency_ms": {"image_prep": round((t1 - t0) * 1000, 1), "detector": det_ms,
                           "total_in_verifier": round((time.perf_counter() - t0) * 1000, 1)},
        }
        self.last = evidence
        return EvidenceResult(label, evidence=json.dumps(evidence, ensure_ascii=False))
