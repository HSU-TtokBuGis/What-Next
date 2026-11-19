"""FocusAreaChoiceVerifier — Step별 관심 영역(Focus Area)만 잘라 choice model에 닫힌 선택지로 묻는 범용 verifier.

  frame → detector(reference object만) → reference 기준 Focus Area → crop → choice model(선택지 중 하나) → evidence

- 장비·Step 정보는 전부 VerificationSpec(focus_area, choices, confidence_policy, model)과 Procedure Step에 있다.
- detector는 작은 target의 존재를 판정하지 않는다. 안정적으로 보이는 reference object의 위치만 잡는다.
- reference 미검출·저신뢰 → UNKNOWN. 전체 이미지 fallback은 하지 않는다.
- Focus Area가 이미지 밖으로 많이 벗어나면(min_visible_fraction 미만) → UNKNOWN.
- 모델 답은 spec의 choice id 중 하나만 허용한다 (자유형 답 없음). evidence = choice.evidence.
- confidence_policy (null = 미적용, 즉 choice only):
    top1 evidence가 COMPLETE  : p(top1) ≥ complete_min_prob AND p(top1) − p(top2) ≥ complete_min_margin, 아니면 UNKNOWN
    top1 evidence가 INCOMPLETE: P(INCOMPLETE choices 합) ≥ incomplete_min_prob, 아니면 UNKNOWN
  정책은 COMPLETE를 UNKNOWN으로, INCOMPLETE를 UNKNOWN으로만 바꾼다 (COMPLETE를 만들지 않는다).
ROI 좌표 규약은 object_presence와 같다 ("reference": ref 폭 단위, x는 ref 왼쪽 변·y는 ref 아랫변 원점).

Observability gate (spec.observability가 있을 때만, 없으면 기존 동작 그대로):
  state를 묻기 전에 "판단에 필요한 영역이 충분히 관찰 가능한가"를 먼저 본다. 실패는 전부 UNKNOWN (COMPLETE를 만들지 않음).
  1) reference box가 이미지 경계에 닿음 → 기준이 잘려 상대 영역 위치를 믿을 수 없음   (reference_not_fully_in_frame)
     (기준 물체 검출 ≠ 판단 영역이 보임: 기준 물체 일부만 화면에 있으면 box 자체가 틀어져 영역이 엉뚱한 곳에 놓인다)
  2) required region이 화면 안에 min_region_visible_fraction 미만                   (required_region_not_fully_in_frame)
  3) (선택) visibility_question: 같은 crop에 '관찰 가능한가' 닫힌 선택지              (required_region_not_observable)
"""

import json
import time
from dataclasses import asdict

from ..benchmark import EvidenceResult, EvidenceVerifier
from . import bbox
from .object_presence import roi_to_pixels
from .safety import COMPLETE, INCOMPLETE, UNKNOWN

STATE_TEMPLATE = "작업 단계: {instruction}\n완료 기준: {criterion}"
FOCUS_TEMPLATE = "\n사진: {description}"
DEFAULT_INSTRUCTIONS = "사진에 보이는 현재 상태에 가장 잘 맞는 선택지 하나를 고른다."
PROMPT_VERSION = "focus-area-choice-ko/1"


def build_prompt(spec, step):
    """state / instructions / choice criteria를 Procedure Step + spec에서 만든다 (Step별 문자열은 코드에 없음).

    spec.question.state가 있으면 Step 지시문 대신 그 중립 관찰 문구를 쓴다 (상태 분류를 Step 문구에서 분리 —
    같은 영역·같은 선택지를 여러 Step이 공유할 때 지시문 때문에 답이 흔들리지 않게). 없으면 기존과 같다.
    """
    neutral = (spec.question or {}).get("state")
    state = neutral if neutral else STATE_TEMPLATE.format(instruction=step.instruction, criterion=" / ".join(step.criteria.complete))
    if spec.focus_area.get("description"):
        state += FOCUS_TEMPLATE.format(description=spec.focus_area["description"])
    instructions = (spec.question or {}).get("instructions") or DEFAULT_INSTRUCTIONS
    return state, instructions, {c["id"]: c["description"] for c in spec.choices}


def apply_policy(probs, choices, policy):
    """choice 확률 → (label, rule, detail). policy 값이 null이면 그 조건은 적용하지 않는다."""
    ev_of = {c["id"]: c["evidence"] for c in choices}
    ranked = sorted(probs.items(), key=lambda kv: -kv[1])
    top, p_top = ranked[0]
    margin = p_top - (ranked[1][1] if len(ranked) > 1 else 0.0)
    ev_probs = {}
    for cid, p in probs.items():
        ev_probs[ev_of[cid]] = ev_probs.get(ev_of[cid], 0.0) + p
    detail = {"top1": top, "p_top1": round(p_top, 6), "top2": ranked[1][0] if len(ranked) > 1 else None,
              "margin": round(margin, 6), "evidence_probabilities": {k: round(v, 6) for k, v in ev_probs.items()},
              "choice_evidence": ev_of[top]}
    ev = ev_of[top]
    pol = policy or {}
    if ev == COMPLETE:
        pmin, mmin = pol.get("complete_min_prob"), pol.get("complete_min_margin")
        if pmin is not None and p_top < pmin:
            return UNKNOWN, "complete_low_probability", detail
        if mmin is not None and margin < mmin:
            return UNKNOWN, "complete_low_margin", detail
        return COMPLETE, "complete_choice", detail
    if ev == INCOMPLETE:
        imin = pol.get("incomplete_min_prob")
        if imin is not None and ev_probs[INCOMPLETE] < imin:
            return UNKNOWN, "incomplete_low_probability", detail
        return INCOMPLETE, "incomplete_choice", detail
    return UNKNOWN, "unknown_choice", detail


def focus_box(spec, ref_box, image_size):
    """Focus Area pixel box (이미지 경계로 자르기 전)."""
    fa = spec.focus_area
    box, _ = roi_to_pixels(fa["box"], fa["frame"], ref_box, image_size)
    return box


def observability_metrics(ref_box, region_box, image_size):
    """reference가 화면 경계에서 얼마나 떨어져 있는지(가장 가까운 경계까지 거리 / 그 축 길이)와 required region 가시 비율."""
    w, h = image_size
    out = {"reference_edge_margin_min": None}
    if ref_box is not None:
        margins = {"left": ref_box[0] / w, "top": ref_box[1] / h, "right": (w - ref_box[2]) / w, "bottom": (h - ref_box[3]) / h}
        out["reference_edge_margin_min"] = round(min(margins.values()), 4)
        out["reference_edge_margins"] = {k: round(v, 4) for k, v in margins.items()}
    c = clip_box(region_box, image_size)
    area = max(bbox.area(region_box), 1e-6)
    out["required_region_visible_fraction"] = round((bbox.area(c) / area) if c[2] > c[0] and c[3] > c[1] else 0.0, 4)
    return out


def clip_box(box, image_size):
    w, h = image_size
    return (max(0.0, box[0]), max(0.0, box[1]), min(float(w), box[2]), min(float(h), box[3]))


class FocusAreaChoiceVerifier(EvidenceVerifier):
    verifier_type = "focus_area_choice"
    requires_choice_model = True

    def __init__(self, spec, detector, *, choice_model=None, gates=(), image_loader=None, name=None, use_gates=True,
                 actor_providers=None):
        if gates and use_gates:
            raise ValueError("focus_area_choice는 safety gate를 지원하지 않는다 (trigger=user_check 사용)")
        if choice_model is None:
            raise ValueError("focus_area_choice는 choice_model이 필요하다 (spec.model.provider)")
        self.spec, self.detector, self.choice_model = spec, detector, choice_model
        from .spatial_relation import _load_image
        self.image_loader = image_loader or _load_image
        self.det_max_edge = int(spec.detector.get("input_max_edge", 1024))
        self.source_max_edge = int(spec.focus_area.get("source_max_edge", 2048))
        self.model_max_edge = int(spec.model.get("max_edge", 768))
        self.min_visible = float(spec.focus_area.get("min_visible_fraction", 0.5))
        self.ref_spec = spec.reference_object or {}
        self.labels = [self.ref_spec["label"]] if spec.focus_area["frame"] == "reference" else []
        self.name = name or f"{self.verifier_type}:{spec.spec_id or 'spec'}"
        self.last = None
        self.last_crop = None

    def _reference(self, img):
        """detector 입력은 축소본. box는 원본(source) 좌표로 되돌린다."""
        small = img.copy()
        small.thumbnail((self.det_max_edge, self.det_max_edge))
        dets, det_ms = self.detector.detect(small, self.labels)
        scale = img.size[0] / small.size[0]
        refs = [d for d in dets if d.label == self.ref_spec["label"]]
        ref = max(refs, key=lambda d: d.score) if refs else None
        ref_box = tuple(v * scale for v in ref.box) if ref else None
        return ref, ref_box, dets, det_ms, small.size

    def assess(self, step, sample):
        if self.spec.step_id and step.step_id != self.spec.step_id:
            raise ValueError(f"spec {self.spec.spec_id}는 step {self.spec.step_id}용이다: {step.step_id}")
        t0 = time.perf_counter()
        self.last_crop = None
        img = self.image_loader(sample.image, self.source_max_edge)
        t1 = time.perf_counter()
        ev = {"verifier_type": self.verifier_type, "spec_id": self.spec.spec_id, "trigger": self.spec.trigger,
              "reference_object": self.ref_spec.get("label"), "focus_frame": self.spec.focus_area["frame"],
              "image_size": list(img.size), "model_provider": self.spec.model.get("provider"),
              "prompt_version": PROMPT_VERSION, "decision": None, "policy": dict(self.spec.confidence_policy)}
        lat = {"image_prep": round((t1 - t0) * 1000, 1), "detector": 0.0, "model": 0.0}
        ref_box = None
        if self.labels:
            ref, ref_box, dets, lat["detector"], det_size = self._reference(img)
            ev.update(reference_bbox=[round(v, 1) for v in ref_box] if ref_box else None,
                      reference_confidence=ref.score if ref else None, detector_input_size=list(det_size),
                      detected_objects=[asdict(d) for d in dets])
            if ref is None or ref.score < float(self.ref_spec.get("min_score", 0.0)):
                return self._finish(ev, lat, t0, UNKNOWN, "reference_not_confident",
                                    f"reference object '{self.ref_spec['label']}' 미검출 또는 저신뢰 → Focus Area 없음")
        box = focus_box(self.spec, ref_box, img.size)
        clipped = clip_box(box, img.size)
        vis = (bbox.area(clipped) / max(bbox.area(box), 1e-6)) if clipped[2] > clipped[0] and clipped[3] > clipped[1] else 0.0
        ev.update(focus_area_px=[round(v, 1) for v in box], focus_area_clipped_px=[round(v, 1) for v in clipped],
                  focus_area_visible_fraction=round(vis, 4))
        if vis < self.min_visible:
            return self._finish(ev, lat, t0, UNKNOWN, "focus_area_out_of_frame",
                                f"Focus Area가 화면 안에 {vis:.0%}만 보임 (< {self.min_visible:.0%})")
        obs = self.spec.observability
        if obs is not None:
            m = observability_metrics(ref_box, box, img.size)
            ev["observability"] = {**m, "config": {k: v for k, v in obs.items() if k != "visibility_question"}}
            edge = obs.get("reference_edge_margin")
            if edge is not None and m["reference_edge_margin_min"] is not None and m["reference_edge_margin_min"] <= edge:
                return self._finish(ev, lat, t0, UNKNOWN, "reference_not_fully_in_frame",
                                    f"기준 물체가 화면 경계에서 잘림 (여유 {m['reference_edge_margin_min']:.3f} <= {edge}) → 판단 영역 위치 불확실")
            rmin = obs.get("min_region_visible_fraction")
            if rmin is not None and m["required_region_visible_fraction"] < rmin:
                return self._finish(ev, lat, t0, UNKNOWN, "required_region_not_fully_in_frame",
                                    f"판단 영역이 화면 안에 {m['required_region_visible_fraction']:.0%}만 보임 (< {rmin:.0%})")
        crop = img.crop(tuple(round(v) for v in clipped))
        crop.thumbnail((self.model_max_edge, self.model_max_edge))
        self.last_crop = crop
        vq = (obs or {}).get("visibility_question")
        if vq:
            tv = time.perf_counter()
            vdec = self.choice_model.decide(crop, vq.get("state") or "", (self.spec.question or {}).get("instructions") or DEFAULT_INSTRUCTIONS,
                                            {c["id"]: c["description"] for c in vq["choices"]})
            lat["visibility_model"] = round((time.perf_counter() - tv) * 1000, 1)
            observable = {c["id"]: c["observable"] for c in vq["choices"]}
            p_obs = sum(p for cid, p in vdec["probabilities"].items() if observable[cid])
            top = max(vdec["probabilities"], key=vdec["probabilities"].get)
            ev["visibility_decision"] = {"top1": top, "p_top1": round(vdec["probabilities"][top], 6), "p_observable": round(p_obs, 6),
                                         "probabilities": vdec["probabilities"]}
            if not observable[top] or (vq.get("min_prob") is not None and p_obs < vq["min_prob"]):
                return self._finish(ev, lat, t0, UNKNOWN, "required_region_not_observable",
                                    f"판단 영역 관찰 불가로 판단 ({top}, p_observable={p_obs:.2f})")
        state, instructions, criteria = build_prompt(self.spec, step)
        tm = time.perf_counter()
        dec = self.choice_model.decide(crop, state, instructions, criteria)
        lat["model"] = round((time.perf_counter() - tm) * 1000, 1)
        label, rule, detail = apply_policy(dec["probabilities"], self.spec.choices, self.spec.confidence_policy)
        ev.update(crop_size=list(crop.size), state=state, instructions=instructions,
                  decision={**dec, **detail, "choice_matches_argmax": dec["choice"] == detail["top1"]})
        return self._finish(ev, lat, t0, label, rule, f"choice '{detail['top1']}' p={detail['p_top1']:.2f} "
                            f"margin={detail['margin']:.2f} → {rule}")

    def _finish(self, ev, lat, t0, label, rule, reason):
        lat["total_in_verifier"] = round((time.perf_counter() - t0) * 1000, 1)
        choice_ev = (ev.get("decision") or {}).get("choice_evidence")
        ev.update(base_result=choice_ev or label, final_result=label, rule=rule, reason=reason, latency_ms=lat)
        self.last = ev
        return EvidenceResult(label, evidence=json.dumps(ev, ensure_ascii=False))
