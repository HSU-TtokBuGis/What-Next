"""Interaction Policy — 언제 말하고 언제 침묵할지 (HoloAssist식 선택적 개입).

COMPLETE → 다음 단계 제안 (자동 이동 없음) / MISTAKE → 짧고 구체적인 교정 /
UNCERTAIN 지속 → 카메라 안내 / IN_PROGRESS → 대기 / NOT_OBSERVED → 침묵
"""

from dataclasses import dataclass

from .procedure import Step
from .tracker import Transition
from .verification import StepState

SUGGEST_NEXT, CORRECTION, CAMERA_GUIDANCE, ASK_USER_CONFIRM = (
    "SUGGEST_NEXT", "CORRECTION", "CAMERA_GUIDANCE", "ASK_USER_CONFIRM")

_GUIDANCE = {
    "occluded": "손이나 물체가 {target}을(를) 가리고 있어요. 잠깐 손을 비켜 주세요.",
    "out_of_frame": "{target}이(가) 화면에 보이도록 카메라를 옮겨 주세요.",
    "too_dark": "화면이 어두워요. {target}이(가) 밝게 보이도록 해 주세요.",
    "blurry": "화면이 흔들려요. 카메라를 잠시 고정해 주세요.",
}
_GUIDANCE_DEFAULT = "{target}이(가) 잘 보이도록 카메라를 맞춰 주세요."


@dataclass(frozen=True)
class Feedback:
    kind: str
    step_id: str
    message: str
    speak: bool       # 음성 개입 여부. False면 화면 표시만
    t: float
    mistake_id: str | None = None


class InteractionPolicy:
    def __init__(self, cooldown_sec=8.0):
        self.cooldown_sec = cooldown_sec
        self._last = {}  # (kind, step_id, message) -> t

    def on_transition(self, step: Step, tr: Transition) -> Feedback | None:
        target = step.visual_target.get("name") or "작업 대상"
        if tr.kind == "uncertain_persistent":
            text = _GUIDANCE.get(tr.verdict.guidance, _GUIDANCE_DEFAULT).format(target=target)
            return self._emit(Feedback(CAMERA_GUIDANCE, step.step_id, text, False, tr.t))
        if tr.state is StepState.COMPLETE:
            return self._emit(Feedback(SUGGEST_NEXT, step.step_id,
                                       "완료됐어요. 준비되면 '다음'을 눌러 주세요.", True, tr.t))
        if tr.state is StepState.MISTAKE:
            m = step.criteria.mistake(tr.verdict.mistake_id)
            if m is None:  # 승인된 mistake가 아니면 개입하지 않는다 (상상한 실수로 끼어들지 않음)
                return None
            return self._emit(Feedback(CORRECTION, step.step_id, m.correction,
                                       m.severity == "critical", tr.t, m.id))
        return None  # IN_PROGRESS: 기다림 / NOT_OBSERVED: 침묵

    def ask_user_confirm(self, step: Step, t: float) -> Feedback:
        return Feedback(ASK_USER_CONFIRM, step.step_id,
                        "카메라로 확인할 수 없는 단계예요. 완료했으면 '확인'을 눌러 주세요.", False, t)

    def _emit(self, fb):
        key = (fb.kind, fb.step_id, fb.message)
        last = self._last.get(key)
        if last is not None and fb.t - last < self.cooldown_sec:
            return None
        self._last[key] = fb.t
        return fb
