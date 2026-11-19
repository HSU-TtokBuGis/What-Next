"""Frame buffer와 Step 유형별 sampling policy.

화면은 카메라 원래 fps로 표시하고, AI에는 SamplingPolicy가 고른 관찰만 보낸다 (30fps → 30fps VLM 금지).
이번 skeleton은 실제 카메라를 연결하지 않는다. Frame.image는 상위 계층이 채우는 불투명 payload다.
"""

from collections import deque
from dataclasses import dataclass

from .procedure import Step


@dataclass(frozen=True)
class Frame:
    t: float                  # 카메라 timestamp (초)
    image: object = None      # bytes / ndarray 등. mock에서는 None
    ref: str | None = None    # 저장된 프레임 참조 (benchmark / flywheel)
    event: str | None = None  # 상위 경량 감지기가 붙인 이벤트 (예: "motion_settled", "roi_changed")


@dataclass(frozen=True)
class Observation:
    step_id: str
    kind: str                 # frame | window
    frames: tuple[Frame, ...]

    @property
    def t(self):
        return self.frames[-1].t


class FrameBuffer:
    """최근 max_seconds 동안의 프레임 ring buffer."""

    def __init__(self, max_seconds=10.0):
        self.max_seconds = max_seconds
        self._frames = deque()

    def push(self, frame: Frame):
        if self._frames and frame.t < self._frames[-1].t:
            raise ValueError("frame timestamp는 증가해야 한다")
        self._frames.append(frame)
        while self._frames and frame.t - self._frames[0].t > self.max_seconds:
            self._frames.popleft()

    def latest(self):
        return self._frames[-1] if self._frames else None

    def span(self):
        return self._frames[-1].t - self._frames[0].t if self._frames else 0.0

    def window(self, seconds, fps=None):
        """최근 seconds 구간. fps를 주면 목표 시각(end - k/fps)마다 가장 가까운 프레임 하나를 고른다."""
        if not self._frames:
            return ()
        end = self._frames[-1].t
        frames = [f for f in self._frames if end - f.t <= seconds + 1e-9]
        if fps is None:
            return tuple(frames)
        picked = []
        for k in range(int(seconds * fps + 1e-9), -1, -1):
            target = end - k / fps
            best = min(frames, key=lambda f: abs(f.t - target))
            if abs(best.t - target) <= 0.5 / fps and (not picked or picked[-1] is not best):
                picked.append(best)
        return tuple(picked)

    def clear(self):
        self._frames.clear()


class SamplingPolicy:
    """Step의 verification.sampling에 따라 '지금 verifier를 부를지'와 '무엇을 줄지'를 정한다."""

    def __init__(self):
        self._last_dispatch_t = None

    def reset(self):
        self._last_dispatch_t = None

    def next_observation(self, step: Step, buffer: FrameBuffer):
        s, latest = step.verification.sampling, buffer.latest()
        if latest is None or s.mode == "none":
            return None
        if s.mode == "event":
            due = latest.event is not None
        else:
            due = self._last_dispatch_t is None or latest.t - self._last_dispatch_t >= 1.0 / s.hz - 1e-9
        if not due:
            return None
        if s.mode == "window":
            if buffer.span() < s.window_sec - 1e-9:
                return None  # window가 다 차기 전에는 판정하지 않는다
            obs = Observation(step.step_id, "window", buffer.window(s.window_sec, s.fps))
        else:
            obs = Observation(step.step_id, "frame", (latest,))
        self._last_dispatch_t = latest.t
        return obs
