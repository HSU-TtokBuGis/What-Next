"""Mock verifiers — 실제 모델 없이 router / runtime / benchmark를 검증한다. 네트워크·SDK를 쓰지 않는다."""

import time

from .benchmark import EvidenceResult, EvidenceVerifier
from .verification import StepState, Verdict, Verifier, VerifierRegistry


class FixedVerifier(Verifier):
    """항상 같은 상태를 돌려준다."""

    def __init__(self, name, state=StepState.NOT_OBSERVED, mistake_id=None, guidance=None, delay_s=0.0):
        self.name, self.state, self.mistake_id, self.guidance, self.delay_s = name, state, mistake_id, guidance, delay_s
        self.calls = []

    def verify(self, step, observation):
        self.calls.append((step.step_id, observation.kind, len(observation.frames)))
        if self.delay_s:
            time.sleep(self.delay_s)
        return Verdict(self.state, self.name, f"mock: {self.state.value}",
                       mistake_id=self.mistake_id, guidance=self.guidance)


class TimelineVerifier(Verifier):
    """관찰 시각에 따라 상태를 돌려준다. timeline = [(t_start, state, mistake_id|None), ...] (t_start 오름차순).

    benchmark episode replay에서 '어느 정도 맞는 verifier'를 흉내 낼 때 쓴다.
    """

    def __init__(self, name, timeline):
        self.name, self.timeline = name, timeline

    def verify(self, step, observation):
        state, mistake_id = StepState.NOT_OBSERVED, None
        for t_start, s, mid in self.timeline:
            if observation.t >= t_start:
                state, mistake_id = StepState(s), mid
        return Verdict(state, self.name, f"timeline@{observation.t:.1f}s", mistake_id=mistake_id,
                       guidance="occluded" if state is StepState.UNCERTAIN else None)


class FailingVerifier(Verifier):
    def __init__(self, name="mock_failing", exc=RuntimeError("mock verifier failure")):
        self.name, self.exc = name, exc

    def verify(self, step, observation):
        raise self.exc


class ScriptedEvidenceVerifier(EvidenceVerifier):
    """evidence benchmark runner 검증용. answers[sample_id] = label | EvidenceResult | Exception.

    답이 없는 샘플은 default(기본: GT 그대로 — oracle)를 쓴다. cost_ms[sample_id]만큼 clock을 진행시켜
    latency를 결정적으로 만든다 (clock은 FakeClock)."""

    def __init__(self, name, answers=None, default="oracle", clock=None, cost_ms=None):
        self.name, self.answers, self.default = name, answers or {}, default
        self.clock, self.cost_ms = clock, cost_ms or {}

    def assess(self, step, sample):
        if self.clock is not None:
            self.clock.advance(self.cost_ms.get(sample.sample_id, 0) / 1000)
        a = self.answers.get(sample.sample_id, sample.ground_truth if self.default == "oracle" else self.default)
        if isinstance(a, BaseException):
            raise a
        if isinstance(a, EvidenceResult):
            return a
        return EvidenceResult(a, f"mock: {a}",
                              mistake_id=sample.mistake_id if a == "MISTAKE_EVIDENCE" else None)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def build_mock_registry():
    """유형별 기본 mock verifier. 실제 verifier가 생기면 같은 이름 규칙으로 교체한다."""
    reg = VerifierRegistry()
    for name, vtype in (("mock_static", "static_state"), ("mock_spatial", "spatial_relation"),
                        ("mock_temporal", "temporal_state"), ("mock_action", "procedural_action"),
                        ("mock_iterative", "iterative_action")):
        reg.register(FixedVerifier(name), default_for=(vtype,))
    # non_visual은 카메라 verifier가 아니라 사용자 확인 경로 (runtime이 프레임으로 호출하지 않는다)
    reg.register(FixedVerifier("user_confirmation"), default_for=("non_visual",))
    return reg
