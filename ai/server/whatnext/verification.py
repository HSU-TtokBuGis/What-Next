"""Verifier interface, registry, router.

모델 종속성 없는 최소 계약: verify(step, observation) -> Verdict
- confidence는 실제로 의미 있는 값(보정된 확률, 분류기 점수 등)이 있을 때만 채운다. LLM 자기 보고값을 넣지 않는다.
- latency_ms와 path는 runtime이 측정해 덮어쓴다 (verifier의 자기 보고를 믿지 않는다).
"""

from dataclasses import dataclass
from enum import Enum

from .procedure import VERIFICATION_TYPES, Step


class StepState(str, Enum):
    NOT_OBSERVED = "NOT_OBSERVED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETE = "COMPLETE"
    MISTAKE = "MISTAKE"
    UNCERTAIN = "UNCERTAIN"


# UNCERTAIN 사유 → Interaction Policy의 카메라 안내 문구 선택에 쓴다
GUIDANCE_REASONS = ("occluded", "out_of_frame", "too_dark", "blurry", "fast_failure")


@dataclass(frozen=True)
class Verdict:
    state: StepState
    verifier: str
    evidence: str = ""
    latency_ms: float | None = None
    confidence: float | None = None
    mistake_id: str | None = None
    guidance: str | None = None  # UNCERTAIN 사유 (GUIDANCE_REASONS)
    path: str = "fast"           # fast | deep | user
    error: str | None = None

    def __post_init__(self):
        if not isinstance(self.state, StepState):
            object.__setattr__(self, "state", StepState(self.state))
        if self.confidence is not None and not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence는 0~1 또는 None")
        if (self.state is StepState.MISTAKE) != (self.mistake_id is not None):
            raise ValueError("MISTAKE이면 mistake_id 필수, 아니면 None")

    def to_dict(self):
        return {"state": self.state.value, "verifier": self.verifier, "evidence": self.evidence,
                "latency_ms": self.latency_ms, "confidence": self.confidence, "mistake_id": self.mistake_id,
                "guidance": self.guidance, "path": self.path, "error": self.error}


class Verifier:
    name = "base"

    def verify(self, step: Step, observation) -> Verdict:
        raise NotImplementedError


class UnavailableVerifier(Verifier):
    """binding된 verifier가 없을 때. 즉시 UNCERTAIN (Gemini 등으로 대체하지 않는다)."""
    name = "unavailable"

    def verify(self, step, observation):
        return Verdict(StepState.UNCERTAIN, self.name, "이 Step 유형의 verifier가 등록되지 않음",
                       guidance="fast_failure", error="no_verifier")


class VerifierRegistry:
    def __init__(self):
        self._by_name, self._default = {}, {}

    def register(self, verifier: Verifier, *, default_for=()):
        self._by_name[verifier.name] = verifier
        for t in default_for:
            if t not in VERIFICATION_TYPES:
                raise ValueError(f"알 수 없는 verification type: {t}")
            self._default[t] = verifier.name
        return verifier

    def get(self, name):
        return self._by_name.get(name)

    def default_for(self, vtype):
        return self._by_name.get(self._default.get(vtype))


@dataclass(frozen=True)
class Route:
    vtype: str          # 실제 라우팅된 유형 (visually_verifiable=false면 non_visual)
    fast: Verifier
    deep: Verifier | None
    reason: str


class VerificationRouter:
    """해석 순서: Step의 fast_verifier(승격된 specialized) → 유형 기본 verifier → unavailable."""

    def __init__(self, registry: VerifierRegistry):
        self.registry = registry
        self._unavailable = UnavailableVerifier()

    def route(self, step: Step) -> Route:
        v = step.verification
        vtype = v.type if v.visually_verifiable else "non_visual"
        fast, reason = None, ""
        if v.fast_verifier and vtype != "non_visual":
            fast = self.registry.get(v.fast_verifier)
            reason = f"step binding '{v.fast_verifier}'" if fast else f"binding '{v.fast_verifier}' 미등록 → 유형 기본"
        if fast is None:
            fast = self.registry.default_for(vtype)
            reason = (reason + "; " if reason else "") + (f"default for {vtype}" if fast else "no verifier")
        deep = self.registry.get(v.deep_verifier) if v.deep_verifier and vtype != "non_visual" else None
        return Route(vtype, fast or self._unavailable, deep, reason)
