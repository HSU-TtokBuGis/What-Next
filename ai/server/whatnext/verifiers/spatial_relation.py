"""SpatialRelationVerifier — "target object가 reference object 기준 Target Zone 안에 있는가"를 판정하는 범용 verifier.

object 이름·zone·threshold·safety gate는 전부 VerificationSpec에서 받는다. 코드는 특정 장비·Step을 모른다.
  reference 미검출·저신뢰                        → UNKNOWN (좌표계를 만들 수 없음)
  inner zone 안에 확신 target                    → COMPLETE 후보 → safety gates
  outer zone 안 target 후보 (경계·저신뢰)          → UNKNOWN
  그 외 (target 없음, 또는 모두 outer zone 밖)     → INCOMPLETE
"""

import json
import time
from dataclasses import asdict

from ..benchmark import EvidenceResult, EvidenceVerifier
from . import bbox
from .safety import COMPLETE, INCOMPLETE, UNKNOWN, check_transition


def _in_zone(f, zone):
    return all(zone[k][0] <= f[k] <= zone[k][1] for k in zone)


def base_decision(spec, detections):
    """safety gate 적용 전 spatial relation 판정 → (label, evidence, selected_target_box)."""
    ref_spec, tgt = spec.reference_object or {}, spec.target_object
    rf = spec.reference_features
    ref_label = ref_spec.get("label")
    refs = [d for d in detections if d.label == ref_label]
    ref = max(refs, key=lambda d: d.score) if refs else None
    ev = {"reference": None, "targets": [], "rule": None, "reason": None}
    if ref is None or ref.score < float(ref_spec.get("min_score", 0.0)):
        ev.update(reference=asdict(ref) if ref else None, rule="reference_not_confident",
                  reason=f"reference object '{ref_label}' 미검출 또는 저신뢰")
        return UNKNOWN, ev, None
    ev["reference"] = asdict(ref)
    feats = spec.relation.get("features") or list(rf["zone_inner"])
    rows = []
    for t in sorted((d for d in detections if d.label == tgt["label"] and d.score >= float(tgt["candidate_min_score"])),
                    key=lambda d: -d.score):
        allf = bbox.relative_features(t.box, ref.box)
        f = {k: allf[k] for k in feats}
        rows.append({**asdict(t), "features": f, "in_inner": _in_zone(f, rf["zone_inner"]),
                     "in_outer": _in_zone(f, rf["zone_outer"])})
    ev["targets"] = rows
    hit = [r for r in rows if r["in_inner"] and r["score"] >= float(tgt["complete_min_score"])]
    if hit:
        ev.update(rule="target_in_zone", selected=hit[0], reason=f"'{tgt['label']}'가 Target Zone 안 (score {hit[0]['score']:.2f})")
        return COMPLETE, ev, tuple(hit[0]["box"])
    near = [r for r in rows if r["in_outer"]]
    if near:
        ev.update(rule="target_near_zone_or_low_confidence", selected=near[0], reason="zone 경계 또는 저신뢰 후보 → 보류")
        return UNKNOWN, ev, tuple(near[0]["box"])  # safety gate가 UNKNOWN을 refine할 때 쓸 target 후보 box
    ev.update(rule="target_outside_zone" if rows else "no_target",
              reason="검출된 target이 모두 zone 밖" if rows else f"'{tgt['label']}' 후보 없음")
    return INCOMPLETE, ev, None


class SpatialRelationVerifier(EvidenceVerifier):
    """assess(step, sample) → EvidenceResult(COMPLETE_EVIDENCE | INCOMPLETE_EVIDENCE | UNKNOWN).

    detector: .detect(image, labels) -> (detections, latency_ms). gates: spec.safety_gates로 만든 gate 객체 목록.
    """

    verifier_type = "spatial_relation"

    def __init__(self, spec, detector, *, gates=(), image_loader=None, name=None, use_gates=True, actor_providers=None):
        if spec.relation.get("type", "target_zone") != "target_zone":
            raise ValueError(f"지원하지 않는 relation: {spec.relation.get('type')}")
        self.spec, self.detector, self.gates = spec, detector, list(gates) if use_gates else []
        self.actor_providers = dict(actor_providers or {})   # {source 이름: ActorProvider} — gate.actor_source로 선택
        for g in self.gates:
            if g.actor_source and g.actor_source not in self.actor_providers:
                raise ValueError(f"gate {g.id}의 actor_source '{g.actor_source}' provider가 주입되지 않았다")
        self.image_loader = image_loader or _load_image
        self.max_edge = int(spec.detector.get("input_max_edge", 1024))
        self.name = name or f"{self.verifier_type}:{spec.spec_id or 'spec'}{'' if self.gates else ':no_gate'}"
        self.labels = spec.base_labels()
        self.decoupled = bool(spec.detection_groups)
        self.last = None

    def assess(self, step, sample):
        if self.spec.step_id and step.step_id != self.spec.step_id:
            raise ValueError(f"spec {self.spec.spec_id}는 step {self.spec.step_id}용이다: {step.step_id}")
        t0 = time.perf_counter()
        img = self.image_loader(sample.image, self.max_edge)
        t1 = time.perf_counter()
        dets, det_ms = self.detector.detect(img, self.labels)
        calls = [{"group": "base" if self.decoupled else "shared", "labels": list(self.labels), "latency_ms": det_ms}]
        base, ev, target_box = base_decision(self.spec, dets)
        final, gate_evs, group_dets, skipped = base, [], {}, []
        for g in self.gates:
            if self.decoupled:
                if not g.needs_evaluation(final, target_box):  # 조건부: 결과를 바꿀 수 없으면 actor 검출 생략
                    skipped.append({"gate_id": g.id, "input": final, "reason": "gate cannot change this result"})
                    continue
                key = f"provider:{g.actor_source}" if g.actor_source else g.detection_group
                if key not in group_dets:
                    if g.actor_source:                     # 외부 ActorProvider (예: keypoint model)
                        gd, gms = self.actor_providers[g.actor_source].observe(img, [g.actor])
                        labels = [g.actor]
                    else:                                  # 같은 detector의 별도 group 호출
                        labels = self.spec.detection_groups[g.detection_group]
                        gd, gms = self.detector.detect(img, labels)
                    group_dets[key] = gd
                    calls.append({"group": key, "labels": list(labels), "latency_ms": gms})
                gate_input = group_dets[key]               # actor는 gate 입력, target box는 base 결과
            else:
                gate_input = dets                            # shared query (기존 동작)
            before = final
            final, gev = g.apply(final, gate_input, target_box)
            check_transition(before, final, g.id)
            if gev:
                gate_evs.append(gev)
        changed = [e for e in gate_evs if e["output"] != e["input"]]
        evidence = {
            "verifier_type": self.verifier_type, "spec_id": self.spec.spec_id,
            "target_object": self.spec.target_object.get("label"),
            "reference_object": (self.spec.reference_object or {}).get("label"),
            "detection_mode": "decoupled" if self.decoupled else "shared",
            "detected_objects": [asdict(d) for d in dets],
            "gate_detected_objects": {k: [asdict(d) for d in v] for k, v in group_dets.items()},
            "base_result": base, **ev,
            "safety_gates": gate_evs, "safety_gates_skipped": skipped, "final_result": final,
            "reason": ev["reason"] if not changed else f"{ev['reason']} → safety gate {changed[-1]['gate_id']}: "
                      f"{changed[-1]['input']}→{changed[-1]['output']} ({changed[-1]['actor']}–{changed[-1]['target']} "
                      f"{changed[-1]['result']})",
            "image_size": list(img.size),
            "detector_calls": calls,
            "latency_ms": {"image_prep": round((t1 - t0) * 1000, 1), "detector": det_ms,
                           "detector_total": round(sum(c["latency_ms"] for c in calls), 1),
                           "total_in_verifier": round((time.perf_counter() - t0) * 1000, 1)},
        }
        self.last = evidence
        return EvidenceResult(final, evidence=json.dumps(evidence, ensure_ascii=False))


def _load_image(path, max_edge):
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        if im.format == "JPEG":                 # 축소 디코딩 (DCT scaling): 4032px iPhone 원본 디코딩 시간을 줄인다 (E10)
            im.draft("RGB", (max_edge, max_edge))
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((max_edge, max_edge))
        return im.copy()
