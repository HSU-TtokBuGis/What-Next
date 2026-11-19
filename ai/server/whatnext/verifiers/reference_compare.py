"""ReferenceCompareVerifier — 전수자 완료 장면(reference)과 현재 frame을 함께 보여주고 닫힌 선택지로 묻는 범용 verifier.

  [전수자 완료 장면, (선택) 전수자 시작 전 장면, 현재 frame] + Step 지시문·완료 기준 → choice model → evidence

왜 필요한가 (v2 검토 결론)
- v2의 spatial_relation / focus_area_choice spec은 장비별 dev 사진으로 좌표·임계값을 보정해야 했다 (Step 1개당 촬영·라벨·실험).
  "전수자가 영상 한 번 올리면 끝"이라는 제품 모델과 맞지 않는다.
- 이 verifier의 spec은 전수자 파이프라인이 **자동 생성**한다: reference 이미지 경로 + Procedure 문구 + 고정 정책.
  장비·Step별 숫자가 없다. 정확도가 부족한 Step은 데이터가 쌓이면 specialized spec으로 승격(Data Flywheel)한다.

안전 규칙 (v2와 동일)
- COMPLETE는 p(complete) ≥ complete_min_prob 일 때만. 정책은 COMPLETE를 UNKNOWN으로 낮출 뿐 만들지 않는다.
- 모델 답은 choice id만 허용. 모델 오류는 예외로 올라가 CHECK_ERROR가 된다 (COMPLETE fallback 없음).
- focus_area(선택)가 있으면 reference object 기준으로 현재 frame을 crop한다. 없으면 전체 frame.
"""

import json
import time
from pathlib import Path

from ..benchmark import EvidenceResult, EvidenceVerifier
from ..paths import AI_ROOT
from .focus_area_choice import apply_policy, clip_box, focus_box
from .safety import COMPLETE, UNKNOWN

PROMPT_VERSION = "reference-compare-ko/1"
DEFAULT_CHOICES = (
    {"id": "complete", "evidence": "COMPLETE_EVIDENCE",
     "description": "마지막 사진(현재 화면)에서 완료 기준이 충족되어 있다. 대상의 결과 상태가 전수자 완료 장면과 같다."},
    {"id": "incomplete", "evidence": "INCOMPLETE_EVIDENCE",
     "description": "마지막 사진에서 대상은 보이지만 결과 상태가 완료 기준과 다르다 (아직 안 했거나 잘못됨)."},
    {"id": "in_progress", "evidence": "INCOMPLETE_EVIDENCE",
     "description": "마지막 사진에서 손이 대상을 잡거나 조작하는 중이라 아직 끝나지 않았다."},
    {"id": "not_visible", "evidence": "UNKNOWN",
     "description": "마지막 사진에서 판단할 대상이 화면 밖이거나 가려지거나 흐려서 확인할 수 없다."},
)
DEFAULT_POLICY = {"complete_min_prob": 0.80, "complete_min_margin": None, "incomplete_min_prob": None}


def build_state(step, n_refs):
    roles = "첫 번째 사진은 전수자가 이 단계를 끝낸 기준 장면이다." if n_refs == 1 else \
        "첫 번째 사진은 전수자가 이 단계를 끝낸 기준 장면, 두 번째 사진은 이 단계를 하기 전 장면이다."
    return (f"작업 단계: {step.instruction}\n완료 기준: {' / '.join(step.criteria.complete)}\n"
            f"{roles} 마지막 사진은 지금 수행자 카메라 화면이다. 카메라 위치·각도·조명은 달라도 된다. "
            f"마지막 사진의 상태만 판단한다.")


def build_criteria_state(step):
    return (f"작업 단계: {step.instruction}\n완료 기준: {' / '.join(step.criteria.complete)}\n"
            f"사진은 지금 수행자 카메라 화면이다. 사진의 상태만 판단한다.")


class ReferenceCompareVerifier(EvidenceVerifier):
    verifier_type = "reference_compare"
    requires_choice_model = True

    def __init__(self, spec, detector, *, choice_model=None, gates=(), image_loader=None, name=None, use_gates=True,
                 actor_providers=None, root=AI_ROOT):
        if choice_model is None:
            raise ValueError("reference_compare는 choice_model이 필요하다")
        self.spec, self.detector, self.choice_model = spec, detector, choice_model
        from .spatial_relation import _load_image
        self.image_loader = image_loader or _load_image
        self.model_max_edge = int((spec.model or {}).get("max_edge", 768))
        self.ref_max_edge = int((spec.model or {}).get("reference_max_edge", 512))
        self.choices = tuple(spec.choices) or DEFAULT_CHOICES
        self.policy = {**DEFAULT_POLICY, **(spec.confidence_policy or {})}
        self.root = Path(root)
        self.name = name or f"{self.verifier_type}:{spec.spec_id or 'spec'}"
        self._refs = None
        self.last = None

    use_reference = True

    def references(self):
        """reference 이미지 (complete 필수, before 선택). 한 번 읽어 캐시한다. criteria_choice는 reference를 쓰지 않는다."""
        if not self.use_reference:
            return []
        if self._refs is None:
            refs = []
            for role in ("complete", "before"):
                p = (self.spec.reference_images or {}).get(role)
                if p:
                    path = Path(p) if Path(p).is_absolute() else self.root / p
                    img = self.image_loader(str(path), self.ref_max_edge)
                    refs.append((role, img))
            if not refs or refs[0][0] != "complete":
                raise ValueError(f"spec {self.spec.spec_id}: reference_images.complete 필요")
            self._refs = refs
        return self._refs

    def _crop(self, img, ev, lat):
        fa = self.spec.focus_area
        if not fa:
            return img, None
        label = (self.spec.reference_object or {}).get("label")
        small = img.copy()
        small.thumbnail((1024, 1024))
        t = time.perf_counter()
        dets, _ = self.detector.detect(small, [label])
        lat["detector"] = round((time.perf_counter() - t) * 1000, 1)
        refs = [d for d in dets if d.label == label]
        ref = max(refs, key=lambda d: d.score) if refs else None
        ev["reference_confidence"] = ref.score if ref else None
        if ref is None or ref.score < float((self.spec.reference_object or {}).get("min_score", 0.3)):
            return None, "reference_not_confident"
        s = img.size[0] / small.size[0]
        box = focus_box(self.spec, tuple(v * s for v in ref.box), img.size)
        c = clip_box(box, img.size)
        area = max((box[2] - box[0]) * (box[3] - box[1]), 1e-6)
        vis = max(0.0, (c[2] - c[0])) * max(0.0, (c[3] - c[1])) / area
        ev["focus_area_visible_fraction"] = round(vis, 3)
        if vis < float(fa.get("min_visible_fraction", 0.5)):
            return None, "focus_area_out_of_frame"
        return img.crop(tuple(round(v) for v in c)), None

    def assess(self, step, sample):
        if self.spec.step_id and step.step_id != self.spec.step_id:
            raise ValueError(f"spec {self.spec.spec_id}는 step {self.spec.step_id}용이다: {step.step_id}")
        t0 = time.perf_counter()
        lat = {"detector": 0.0, "model": 0.0}
        img = self.image_loader(sample.image, 2048 if self.spec.focus_area else self.model_max_edge)
        ev = {"verifier_type": self.verifier_type, "spec_id": self.spec.spec_id, "prompt_version": PROMPT_VERSION,
              "policy": dict(self.policy), "decision": None}
        cur, fail = self._crop(img, ev, lat)
        if fail:
            return self._finish(ev, lat, t0, UNKNOWN, fail, "기준 장비/판단 영역이 화면에 충분히 보이지 않음")
        cur = cur.copy()
        cur.thumbnail((self.model_max_edge, self.model_max_edge))
        refs = self.references()
        images = [r[1] for r in refs] + [cur]
        state = build_state(step, len(refs)) if refs else build_criteria_state(step)
        instructions = (self.spec.question or {}).get("instructions") or "마지막 사진의 현재 상태에 가장 잘 맞는 선택지 하나를 고른다."
        criteria = {c["id"]: c["description"] for c in self.choices}
        if not refs:   # 사진 1장: '마지막 사진' 표현을 '사진'으로
            criteria = {k: v.replace("마지막 사진(현재 화면)", "사진").replace("마지막 사진", "사진") for k, v in criteria.items()}
        tm = time.perf_counter()
        dec = self.choice_model.decide(images, state, instructions, criteria)
        lat["model"] = round((time.perf_counter() - tm) * 1000, 1)
        label, rule, detail = apply_policy(dec["probabilities"], self.choices, self.policy)
        so = getattr(self, "second_opinion", None)
        if so is not None and not refs and label != COMPLETE and detail.get("choice_evidence") == COMPLETE:
            # 두 모델 합의 (E15): d1이 확신은 못 했지만 1순위가 '완료'이고, 두 번째 VLM도 '완료'(conf ≥ 0.8)면 완료.
            # 네스프레소 iPhone 104장: d1 단독 20/48·FC 0 → 합의 39/48·FC 1 (FC 1은 기준에 '추출구 아래'가 없던 사진)
            ts = time.perf_counter()
            op = so.judge(cur, step)
            lat["second_opinion"] = round((time.perf_counter() - ts) * 1000, 1)
            ev["second_opinion"] = op
            if op.get("state") == "complete" and float(op.get("confidence") or 0) >= so.min_conf:
                label, rule = COMPLETE, "consensus_d1_top1_and_second_vlm"
        ev.update(n_reference_images=len(refs), reference_roles=[r[0] for r in refs], state=state,
                  decision={**dec, **detail})
        return self._finish(ev, lat, t0, label, rule, f"choice '{detail['top1']}' p={detail['p_top1']:.2f} → {rule}")

    def _finish(self, ev, lat, t0, label, rule, reason):
        lat["total_in_verifier"] = round((time.perf_counter() - t0) * 1000, 1)
        ev.update(final_result=label, rule=rule, reason=reason, latency_ms=lat)
        self.last = ev
        return EvidenceResult(label, evidence=json.dumps(ev, ensure_ascii=False))


class CriteriaChoiceVerifier(ReferenceCompareVerifier):
    """범용 기본형: 현재 frame 1장 + Step 지시문·완료 기준 → d1 닫힌 선택지 (E3에서 FC 최소, 장비별 보정 없음).
    전수자 파이프라인이 static/spatial Step에 자동 배정한다 (capability AI_ASSIST)."""
    verifier_type = "criteria_choice"
    use_reference = False
