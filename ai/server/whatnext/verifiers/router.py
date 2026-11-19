"""Step Check router — Step마다 승인된 VerificationSpec을 찾아 해당 범용 verifier를 1회 실행한다.

  registry = SpecRegistry.from_dir(spec_dir)          # *.json spec → (procedure_id, step_id)
  service  = StepCheckService(registry, detector, actor_providers={...}, choice_models={"d1": ...})
  result   = service.request_check(procedure_id, step, image_sample)            # 사용자가 [상태 확인]을 눌렀을 때
  result   = service.request_check(procedure_id, step, image_sample, spec_id=...)  # Step이 spec id를 참조할 때

- trigger=user_check spec만 request_check로 실행한다 (continuous spec은 이 경로로 실행하지 않는다).
- 결과는 COMPLETE / INCOMPLETE / UNKNOWN + 안내 메시지 key. 자동 Step 전환은 하지 않는다 (다음 Step은 사용자가 누른다).
- 특정 장비·Step을 모른다. spec이 verifier_type과 object를 정한다.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from . import VERIFIERS, build_verifier
from .spec import VerificationSpec

MESSAGES = {  # UI 안내 key (문구는 UI가 결정). 다음 Step 이동은 항상 사용자 입력.
    "COMPLETE_EVIDENCE": "check_complete",        # 기준 상태와 일치해 보임
    "INCOMPLETE_EVIDENCE": "check_incomplete",    # 현재 상태가 기준과 다름
    "UNKNOWN": "check_unknown",                   # 확실히 판정할 수 없음 → 다시 촬영하거나 직접 확인
}


class UnknownSpecError(KeyError):
    pass


class SpecRegistry:
    def __init__(self, specs):
        self.specs, self.by_id = {}, {}
        for s in specs:
            key = (s.procedure_id, s.step_id)
            if key in self.specs:
                raise ValueError(f"같은 Step에 spec이 둘 이상: {key}")
            if s.spec_id and s.spec_id in self.by_id:
                raise ValueError(f"spec_id 중복: {s.spec_id}")
            self.specs[key] = s
            if s.spec_id:
                self.by_id[s.spec_id] = s

    @classmethod
    def from_dir(cls, path):
        return cls([VerificationSpec.load(p) for p in sorted(Path(path).glob("*.json"))])

    def get(self, procedure_id, step_id):
        return self.specs.get((procedure_id, step_id))

    def get_by_id(self, spec_id):
        """spec_id → spec. 없으면 UnknownSpecError (manual Step은 spec_id 자체가 null이어야 한다)."""
        if spec_id not in self.by_id:
            raise UnknownSpecError(f"등록되지 않은 verification spec id: {spec_id}")
        return self.by_id[spec_id]


@dataclass(frozen=True)
class CheckResult:
    procedure_id: str
    step_id: str
    verifier_type: str
    label: str
    message_key: str
    evidence: dict
    auto_advance: bool = False   # 항상 False


class StepCheckService:
    def __init__(self, registry, detector, *, actor_providers=None, use_gates=True, image_loader=None, choice_models=None,
                 second_opinion=None):
        self.registry, self.detector, self.choice_models = registry, detector, choice_models or {}
        self.second_opinion = second_opinion          # criteria_choice 두 모델 합의용 VLM (E15, 기본 None)
        self.actor_providers, self.use_gates, self.image_loader = actor_providers or {}, use_gates, image_loader
        self._verifiers = {}

    def verifier_for(self, procedure_id, step_id):
        spec = self.registry.get(procedure_id, step_id)
        if spec is None:
            return None
        key = (procedure_id, step_id)
        if key not in self._verifiers:
            kw = {"use_gates": self.use_gates, "actor_providers": self.actor_providers}
            if self.image_loader:
                kw["image_loader"] = self.image_loader
            if getattr(VERIFIERS.get(spec.verifier_type), "requires_choice_model", False):
                provider = spec.model["provider"]
                if provider not in self.choice_models:
                    raise ValueError(f"spec {spec.spec_id}의 choice model '{provider}'가 StepCheckService에 없다")
                kw["choice_model"] = self.choice_models[provider]
            v = build_verifier(spec, self.detector, **kw)
            if spec.verifier_type == "criteria_choice" and self.second_opinion is not None:
                v.second_opinion = self.second_opinion
            self._verifiers[key] = v
        return self._verifiers[key]

    def request_check(self, procedure_id, step, sample, *, spec_id=None):
        """사용자 [상태 확인] 1회. spec이 없거나 continuous면 None (이 경로에서 실행하지 않음).
        spec_id를 주면 그 spec을 쓰되, spec의 (procedure_id, step_id)가 요청과 다르면 오류."""
        if spec_id is not None:
            spec = self.registry.get_by_id(spec_id)
            if (spec.procedure_id, spec.step_id) != (procedure_id, step.step_id):
                raise ValueError(f"spec {spec_id}는 {spec.procedure_id}/{spec.step_id}용이다: {procedure_id}/{step.step_id}")
        else:
            spec = self.registry.get(procedure_id, step.step_id)
        if spec is None or spec.trigger != "user_check":
            return None
        v = self.verifier_for(procedure_id, step.step_id)
        r = v.assess(step, sample)
        return CheckResult(procedure_id, step.step_id, spec.verifier_type, r.label, MESSAGES[r.label],
                           json.loads(r.evidence) if r.evidence else {})
