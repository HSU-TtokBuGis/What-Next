"""범용 Step verifier 계열. spec(VerificationSpec)만 바꿔 다른 장비·Step에 재사용한다.

  build_verifier(spec, detector) → spec.verifier_type에 등록된 verifier + spec.safety_gates의 gate들

등록된 verifier_type: spatial_relation, object_presence, focus_area_choice·criteria_choice·reference_compare (choice_model 주입 필요),
                    temporal_roi (frame window 입력)
등록된 gate type   : object_interaction
계획(미구현)        : object_state — 등록 전에는 build_verifier가 NotImplementedError를 낸다.
"""

from .focus_area_choice import FocusAreaChoiceVerifier
from .interaction import ObjectInteractionGate
from .object_presence import ObjectPresenceVerifier
from .reference_compare import CriteriaChoiceVerifier, ReferenceCompareVerifier
from .temporal_roi import TemporalROIVerifier
from .spatial_relation import SpatialRelationVerifier
from .spec import SpecError, VerificationSpec

VERIFIERS = {"spatial_relation": SpatialRelationVerifier, "object_presence": ObjectPresenceVerifier,
             "focus_area_choice": FocusAreaChoiceVerifier,
             # ai/server: 전수자 파이프라인이 자동 생성하는 범용 spec (장비별 보정 없음)
             "criteria_choice": CriteriaChoiceVerifier, "reference_compare": ReferenceCompareVerifier,
             "temporal_roi": TemporalROIVerifier}
GATES = {"object_interaction": ObjectInteractionGate}
PLANNED = ("object_state",)


def build_gates(spec):
    out = []
    for g in spec.safety_gates:
        if g["type"] not in GATES:
            raise SpecError(f"알 수 없는 safety gate type: {g['type']}")
        out.append(GATES[g["type"]](g))
    return out


def build_verifier(spec, detector, *, use_gates=True, **kw):
    if spec.verifier_type in PLANNED:
        raise NotImplementedError(f"verifier_type '{spec.verifier_type}'는 아직 구현되지 않았다 (spec schema는 지원)")
    if spec.verifier_type not in VERIFIERS:
        raise SpecError(f"알 수 없는 verifier_type: {spec.verifier_type}")
    return VERIFIERS[spec.verifier_type](spec, detector, gates=build_gates(spec), use_gates=use_gates, **kw)


__all__ = ["VerificationSpec", "SpecError", "SpatialRelationVerifier", "ObjectInteractionGate", "build_verifier",
           "build_gates", "VERIFIERS", "GATES", "ObjectPresenceVerifier",
           "FocusAreaChoiceVerifier"]
