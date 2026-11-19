"""Step Tracker — 단발 Verdict를 시간 축으로 누적해 Step 상태를 확정한다.

핵심 질문은 '이 사진이 맞나'가 아니라 '이 Step이 언제 완료됐나'다. 규칙: v2 실험 설계 문서(design_review) 부록 A.
"""

from dataclasses import dataclass

from .verification import StepState, Verdict

_CONFIRMED_STATES = (StepState.COMPLETE, StepState.MISTAKE)  # 개입을 일으키는 상태 → 연속 확인 필요


@dataclass(frozen=True)
class Transition:
    kind: str                   # state | uncertain_persistent
    previous: StepState
    state: StepState
    t: float
    verdict: Verdict


class StepTracker:
    def __init__(self, confirmations_required=2, uncertain_guidance_after=3):
        self.confirmations_required = confirmations_required
        self.uncertain_guidance_after = uncertain_guidance_after
        self.state = StepState.NOT_OBSERVED
        self.mistake_id = None
        self.completed_at = None
        self._candidate, self._count, self._uncertain_streak = None, 0, 0

    def update(self, verdict: Verdict, t: float) -> Transition | None:
        if verdict.state is StepState.UNCERTAIN:
            self._candidate, self._count = None, 0  # '연속' 확인이 끊긴다
            self._uncertain_streak += 1
            if self._uncertain_streak == self.uncertain_guidance_after:
                return Transition("uncertain_persistent", self.state, StepState.UNCERTAIN, t, verdict)
            return None
        self._uncertain_streak = 0
        if self.state is StepState.COMPLETE and verdict.state is not StepState.MISTAKE:
            return None  # 완료 확정 후에는 흔들리는 판정으로 되돌리지 않는다
        key = (verdict.state, verdict.mistake_id)
        self._count = self._count + 1 if key == self._candidate else 1
        self._candidate = key
        required = self.confirmations_required if verdict.state in _CONFIRMED_STATES else 1
        if self._count < required or key == (self.state, self.mistake_id):
            return None
        return self._set(verdict, t)

    def user_confirm(self, t: float) -> Transition:
        """non_visual Step: 사용자 확인은 즉시 COMPLETE."""
        return self._set(Verdict(StepState.COMPLETE, "user_confirmation", "사용자가 완료를 확인함", path="user"), t)

    def _set(self, verdict, t):
        previous = self.state
        self.state, self.mistake_id = verdict.state, verdict.mistake_id
        if verdict.state is StepState.COMPLETE and self.completed_at is None:
            self.completed_at = t
        return Transition("state", previous, verdict.state, t, verdict)
