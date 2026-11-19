"""Performer realtime loop.

Live Camera frame → FrameBuffer → SamplingPolicy → Router → FAST verifier (deadline 강제) → StepTracker → InteractionPolicy
                                                         └→ DEEP verifier (비동기, 기다리지 않음, MVP에선 상태 미반영)
Step 이동(previous/next)은 AI와 무관하게 즉시 처리하며, 자동 Step 이동은 하지 않는다.
"""

import concurrent.futures as cf
import time
from dataclasses import dataclass, replace

from .observation import Frame, FrameBuffer, SamplingPolicy
from .policy import Feedback, InteractionPolicy
from .procedure import Procedure
from .tracker import StepTracker
from .verification import StepState, Verdict, VerificationRouter


@dataclass(frozen=True)
class StepView:
    index: int
    step_id: str
    instruction: str
    nav_latency_ms: float
    prompt: Feedback | None = None  # non_visual Step이면 사용자 확인 요청


class PerformerSession:
    def __init__(self, procedure: Procedure, router: VerificationRouter, *, policy=None,
                 enable_deep=False, confirmations_override=None, buffer_seconds=10.0, start_step=None,
                 clock=time.perf_counter):
        self.procedure, self.router = procedure, router
        self.policy = policy or InteractionPolicy()
        self.enable_deep = enable_deep
        self.confirmations_override = confirmations_override  # ablation: 1 vs 2 연속 확인
        self.buffer = FrameBuffer(buffer_seconds)
        self.sampling = SamplingPolicy()
        self.clock = clock
        self.events = []        # 세션 로그 (benchmark / data flywheel 원천)
        self.deep_results = []  # deep path 결과 (state에 반영하지 않음)
        self._fast_pool = cf.ThreadPoolExecutor(max_workers=4, thread_name_prefix="fast")
        self._deep_pool = cf.ThreadPoolExecutor(max_workers=2, thread_name_prefix="deep")
        self.index = 0 if start_step is None else [s.step_id for s in procedure.steps].index(start_step)
        self._enter_step(self.clock())

    # ---- Step Guide (AI 없음, 즉시) ----
    @property
    def step(self):
        return self.procedure.steps[self.index]

    @property
    def state(self):
        return self.tracker.state

    def view(self):
        return self._view(self.clock(), 0.0)

    def next(self):
        return self._move(+1)

    def previous(self):
        return self._move(-1)

    def confirm_current_step(self, t=None):
        """사용자 확인 (non_visual Step, 또는 사용자가 직접 완료를 확인할 때)."""
        t = self._now_t() if t is None else t
        tr = self.tracker.user_confirm(t)
        self._log("user_confirm", t, verdict=tr.verdict)
        return self.policy.on_transition(self.step, tr)

    # ---- Live Camera ----
    def on_frame(self, frame: Frame) -> Feedback | None:
        self.buffer.push(frame)
        obs = self.sampling.next_observation(self.step, self.buffer)
        if obs is None:
            return None
        route = self.router.route(self.step)
        if self.enable_deep and route.deep is not None:
            self._submit_deep(route.deep, obs)
        verdict = self._run_fast(route.fast, obs)
        self._log("verdict", obs.t, verdict=verdict, route=route.reason, observation=obs.kind,
                  frames=len(obs.frames))
        tr = self.tracker.update(verdict, obs.t)
        if tr is None:
            return None
        fb = self.policy.on_transition(self.step, tr)
        self._log("transition", obs.t, previous=tr.previous.value, state=tr.state.value, kind=tr.kind,
                  feedback=fb.kind if fb else None)
        return fb

    def close(self):
        self._fast_pool.shutdown(wait=False, cancel_futures=True)
        self._deep_pool.shutdown(wait=False, cancel_futures=True)

    # ---- internals ----
    def _run_fast(self, verifier, obs):
        """재시도 0회. deadline 초과·예외 → 즉시 UNCERTAIN(fast_failure). 늦은 결과는 버린다."""
        budget_s = self.step.verification.timeout_ms / 1000.0
        start = time.perf_counter()
        future = self._fast_pool.submit(verifier.verify, self.step, obs)
        try:
            v = future.result(timeout=budget_s)
            error = None
        except cf.TimeoutError:
            v, error = None, f"fast_timeout>{self.step.verification.timeout_ms}ms"
        except Exception as exc:  # verifier 장애가 performer를 막지 않는다
            v, error = None, f"fast_error: {type(exc).__name__}: {exc}"
        latency_ms = round((time.perf_counter() - start) * 1000, 1)
        if v is None:
            return Verdict(StepState.UNCERTAIN, verifier.name, "fast verifier 실패", latency_ms=latency_ms,
                           guidance="fast_failure", error=error)
        return replace(v, latency_ms=latency_ms, path="fast")

    def _submit_deep(self, verifier, obs):
        step, start = self.step, time.perf_counter()

        def done(fut):
            latency_ms = round((time.perf_counter() - start) * 1000, 1)
            try:
                v = replace(fut.result(), latency_ms=latency_ms, path="deep")
                rec = {"step_id": step.step_id, "t": obs.t, "verdict": v.to_dict()}
            except Exception as exc:
                rec = {"step_id": step.step_id, "t": obs.t, "error": f"{type(exc).__name__}: {exc}",
                       "latency_ms": latency_ms}
            rec["stale"] = self.step.step_id != step.step_id  # 그 사이 사용자가 Step을 옮겼는가
            self.deep_results.append(rec)

        try:
            self._deep_pool.submit(verifier.verify, step, obs).add_done_callback(done)
        except RuntimeError:  # 세션 종료 후
            pass

    def _move(self, delta):
        start = self.clock()
        new = min(max(self.index + delta, 0), len(self.procedure.steps) - 1)
        if new != self.index:
            self.index = new
            self._enter_step(start)
        return self._view(start, (self.clock() - start) * 1000)

    def _enter_step(self, t):
        v = self.step.verification
        self.tracker = StepTracker(self.confirmations_override or v.confirmations_required)
        self.sampling.reset()
        self.buffer.clear()  # 이전 Step의 window가 새 Step 판정에 섞이지 않게
        self._log("step_enter", t)

    def _view(self, t, nav_ms):
        route = self.router.route(self.step)
        prompt = (self.policy.ask_user_confirm(self.step, t)
                  if route.vtype == "non_visual" and self.tracker.state is not StepState.COMPLETE else None)
        return StepView(self.index, self.step.step_id, self.step.instruction, round(nav_ms, 3), prompt)

    def _now_t(self):
        latest = self.buffer.latest()
        return latest.t if latest else 0.0

    def _log(self, event, t, verdict=None, **extra):
        rec = {"event": event, "t": t, "step_id": self.step.step_id, **extra}
        if verdict is not None:
            rec["verdict"] = verdict.to_dict()
        self.events.append(rec)
