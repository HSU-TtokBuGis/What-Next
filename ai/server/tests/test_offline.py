"""V2 offline validation — 실제 모델/API 없이 구조를 검증한다.

실행 (ai/에서): .venv/Scripts/python -m unittest discover -s server/tests -v
"""

import json
import socket
import sys
import time
import unittest
from pathlib import Path

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))

from whatnext import paths  # noqa: E402
from whatnext.benchmark import (AblationConfig, REPORT_KEYS, build_report, load_dataset,  # noqa: E402
                                   run_episode, run_samples, sample_metrics, temporal_metrics)
from whatnext.mock_verifiers import (FailingVerifier, FixedVerifier, TimelineVerifier,  # noqa: E402
                                        build_mock_registry)
from whatnext.observation import Frame  # noqa: E402
from whatnext.policy import ASK_USER_CONFIRM, CAMERA_GUIDANCE, CORRECTION, SUGGEST_NEXT  # noqa: E402
from whatnext.procedure import ProcedureError, load_procedure  # noqa: E402
from whatnext.runtime import PerformerSession  # noqa: E402
from whatnext.verification import StepState, VerificationRouter  # noqa: E402

NESPRESSO = V2 / "data/procedures/nespresso_coffee.v2.json"
FIXTURE = V2 / "tests/fixtures/route_coverage.v2.json"
DATASET = V2 / "data/benchmark/nespresso_timeline.example.json"

# ---- 외부 호출 0회 보장: 모든 socket 연결 시도를 막고 센다 ----
NETWORK_ATTEMPTS = []
_orig_connect, _orig_create = socket.socket.connect, socket.create_connection


def _blocked(*args, **kwargs):
    NETWORK_ATTEMPTS.append(args[1:] if args else kwargs)
    raise ConnectionRefusedError("offline test: network blocked")


def setUpModule():
    socket.socket.connect = _blocked
    socket.create_connection = _blocked


def tearDownModule():
    socket.socket.connect, socket.create_connection = _orig_connect, _orig_create
    assert NETWORK_ATTEMPTS == [], f"외부 네트워크 호출 시도: {NETWORK_ATTEMPTS}"  # 전체 테스트 종료 후 재확인


def frames(t0, t1, fps, event_at=()):
    n = int(round((t1 - t0) * fps))
    return [Frame(round(t0 + i / fps, 3), event="motion_settled" if round(t0 + i / fps, 3) in event_at else None)
            for i in range(n + 1)]


def session_with(proc, step_id, verifier=None, *, deep=None, **kw):
    reg = build_mock_registry()
    step = proc.step(step_id)
    if verifier is not None:  # 이 Step 유형의 기본 verifier를 교체
        verifier.name = verifier.name or "test"
        reg.register(verifier, default_for=(step.verification.type,))
    if deep is not None:
        reg.register(deep)
    return PerformerSession(proc, VerificationRouter(reg), start_step=step_id, **kw)


class ProcedureTests(unittest.TestCase):
    def test_load_nespresso(self):
        proc = load_procedure(NESPRESSO)
        self.assertEqual(len(proc.steps), 12)
        types = {s.verification.type for s in proc.steps}
        self.assertEqual(types, {"static_state", "spatial_relation", "temporal_state", "procedural_action"})
        self.assertEqual(proc.step("s07").verification.sampling.mode, "window")
        if paths.resolve_asset("test/inputs/test1_nespressoMachine.mp4").is_file():      # 원본 영상은 AI 담당 PC에만
            for s in proc.steps:
                for r in s.references:
                    self.assertTrue(paths.resolve_asset(r.video).is_file(), r.video)

    def test_load_fixture_all_types(self):
        proc = load_procedure(FIXTURE)
        self.assertEqual([s.verification.type for s in proc.steps],
                         ["static_state", "spatial_relation", "temporal_state", "procedural_action",
                          "iterative_action", "non_visual"])

    def test_validation_rejects_bad_steps(self):
        d = json.loads(FIXTURE.read_text(encoding="utf-8"))
        d["steps"][0]["criteria"]["complete"] = ["레버가 반시계로 돌아가 있다"]
        d["steps"][2]["verification"]["sampling"] = {"mode": "periodic", "hz": 1.0}
        d["steps"][3]["verification"]["timeout_ms"] = 5000
        d["steps"][5]["verification"]["visually_verifiable"] = True
        bad = Path(self._tmp()) / "bad.json"
        bad.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(ProcedureError) as cm:
            load_procedure(bad)
        joined = "\n".join(cm.exception.problems)
        for needle in ("반시계", "recent window", "timeout_ms", "non_visual"):
            self.assertIn(needle, joined)

    def _tmp(self):
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        return d


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.proc = load_procedure(FIXTURE)
        self.reg = build_mock_registry()
        self.router = VerificationRouter(self.reg)

    def test_routes_each_type(self):
        expected = {"static": "mock_static", "spatial": "mock_spatial", "temporal": "mock_temporal",
                    "action": "mock_action", "iterative": "mock_iterative", "nonvisual": "user_confirmation"}
        for step_id, name in expected.items():
            self.assertEqual(self.router.route(self.proc.step(step_id)).fast.name, name, step_id)
        self.assertEqual(self.router.route(self.proc.step("nonvisual")).vtype, "non_visual")

    def test_specialized_binding_and_fallback(self):
        r = self.router.route(self.proc.step("spatial"))
        self.assertEqual(r.fast.name, "mock_spatial")  # 승격 checker 미등록 → 유형 기본
        self.assertIn("미등록", r.reason)
        self.reg.register(FixedVerifier("specialized_spatial_v1"))
        self.assertEqual(self.router.route(self.proc.step("spatial")).fast.name, "specialized_spatial_v1")

    def test_unregistered_type_is_unavailable(self):
        from whatnext.verification import VerifierRegistry
        r = VerificationRouter(VerifierRegistry()).route(self.proc.step("static"))
        self.assertEqual(r.fast.name, "unavailable")


class SamplingTests(unittest.TestCase):
    def setUp(self):
        self.proc = load_procedure(FIXTURE)

    def test_static_single_frame_1hz(self):
        v = FixedVerifier("t_static")
        s = session_with(self.proc, "static", v)
        for f in frames(0, 3, 30):  # 30fps 입력 → 1Hz 판정
            s.on_frame(f)
        s.close()
        self.assertEqual(len(v.calls), 4)  # t=0,1,2,3
        self.assertTrue(all(kind == "frame" and n == 1 for _, kind, n in v.calls))

    def test_temporal_waits_for_full_window(self):
        v = FixedVerifier("t_temporal")
        s = session_with(self.proc, "temporal", v)
        for f in frames(0, 2.9, 30):
            s.on_frame(f)
        self.assertEqual(v.calls, [])  # 3초 window가 차기 전에는 판정하지 않음
        for f in frames(2.9 + 1 / 30, 5, 30):
            s.on_frame(f)
        s.close()
        self.assertEqual([k for _, k, _ in v.calls], ["window"] * len(v.calls))
        self.assertGreaterEqual(len(v.calls), 2)
        self.assertEqual(v.calls[0][2], 13)  # 3초 @ 4fps = 13 프레임

    def test_iterative_event_triggered(self):
        v = FixedVerifier("t_iter")
        s = session_with(self.proc, "iterative", v)
        for f in frames(0, 5, 10, event_at=(1.0, 3.5)):
            s.on_frame(f)
        s.close()
        self.assertEqual(len(v.calls), 2)

    def test_nonvisual_never_calls_camera_verifier(self):
        s = session_with(self.proc, "nonvisual")
        user = s.router.registry.get("user_confirmation")
        for f in frames(0, 3, 30):
            self.assertIsNone(s.on_frame(f))
        s.close()
        self.assertEqual(user.calls, [])


class StateAndPolicyTests(unittest.TestCase):
    def setUp(self):
        self.proc = load_procedure(FIXTURE)

    def run_frames(self, s, ts):
        return [s.on_frame(Frame(t)) for t in ts]

    def test_fake_complete_needs_two_confirmations_and_no_auto_advance(self):
        s = session_with(self.proc, "static", FixedVerifier("c", StepState.COMPLETE))
        fbs = self.run_frames(s, [0, 1, 2, 3])
        s.close()
        self.assertIsNone(fbs[0])
        self.assertEqual(fbs[1].kind, SUGGEST_NEXT)
        self.assertTrue(fbs[1].speak)
        self.assertEqual(fbs[2:], [None, None])  # 반복 안내 없음
        self.assertEqual(s.state, StepState.COMPLETE)
        self.assertEqual(s.step.step_id, "static")  # 자동 Step 이동 없음

    def test_confirmation_ablation_one(self):
        s = session_with(self.proc, "static", FixedVerifier("c", StepState.COMPLETE), confirmations_override=1)
        fb = s.on_frame(Frame(0))
        s.close()
        self.assertEqual(fb.kind, SUGGEST_NEXT)

    def test_fake_in_progress_is_silent(self):
        s = session_with(self.proc, "static", FixedVerifier("p", StepState.IN_PROGRESS))
        fbs = self.run_frames(s, [0, 1, 2])
        s.close()
        self.assertEqual(fbs, [None, None, None])
        self.assertEqual(s.state, StepState.IN_PROGRESS)

    def test_fake_mistake_critical_minor_unknown(self):
        cases = [("lid_tilted", True), ("minor_smudge", False)]
        for mid, speak in cases:
            s = session_with(self.proc, "static", FixedVerifier("m", StepState.MISTAKE, mistake_id=mid))
            fbs = self.run_frames(s, [0, 1])
            s.close()
            self.assertEqual(fbs[1].kind, CORRECTION)
            self.assertEqual(fbs[1].mistake_id, mid)
            self.assertEqual(fbs[1].speak, speak)
        s = session_with(self.proc, "static", FixedVerifier("m", StepState.MISTAKE, mistake_id="imagined"))
        fbs = self.run_frames(s, [0, 1])
        s.close()
        self.assertEqual(fbs, [None, None])  # 승인되지 않은 실수로는 개입하지 않음

    def test_fake_uncertain_guidance_only_when_persistent(self):
        s = session_with(self.proc, "static", FixedVerifier("u", StepState.UNCERTAIN, guidance="occluded"))
        fbs = self.run_frames(s, [0, 1, 2, 3])
        s.close()
        self.assertEqual(fbs[:2], [None, None])
        self.assertEqual(fbs[2].kind, CAMERA_GUIDANCE)
        self.assertIn("가리고", fbs[2].message)
        self.assertIsNone(fbs[3])
        self.assertEqual(s.state, StepState.NOT_OBSERVED)  # UNCERTAIN은 확정 상태를 바꾸지 않음

    def test_complete_is_sticky_but_mistake_can_recover(self):
        seq = iter([StepState.MISTAKE] * 2 + [StepState.COMPLETE] * 2 + [StepState.NOT_OBSERVED] * 2)

        class Seq(FixedVerifier):
            def verify(self, step, obs):
                self.state = next(seq)
                self.mistake_id = "lid_tilted" if self.state is StepState.MISTAKE else None
                return super().verify(step, obs)

        s = session_with(self.proc, "static", Seq("seq"))
        kinds = [fb.kind if fb else None for fb in self.run_frames(s, range(6))]
        s.close()
        self.assertEqual(kinds, [None, CORRECTION, None, SUGGEST_NEXT, None, None])
        self.assertEqual(s.state, StepState.COMPLETE)

    def test_user_confirm_path(self):
        s = session_with(self.proc, "nonvisual")
        self.assertEqual(s.view().prompt.kind, ASK_USER_CONFIRM)
        fb = s.confirm_current_step(t=10.0)
        self.assertEqual(fb.kind, SUGGEST_NEXT)
        self.assertEqual(s.state, StepState.COMPLETE)
        self.assertIsNone(s.view().prompt)
        self.assertEqual(s.step.step_id, "nonvisual")
        s.close()

    def test_manual_navigation_is_instant(self):
        s = session_with(self.proc, "static", FixedVerifier("c", StepState.COMPLETE))
        self.run_frames(s, [0, 1])
        v = s.next()
        self.assertEqual(v.step_id, "spatial")
        self.assertLess(v.nav_latency_ms, 1000)
        self.assertEqual(s.state, StepState.NOT_OBSERVED)  # 새 Step은 초기화
        self.assertEqual(s.previous().step_id, "static")
        self.assertEqual(s.previous().step_id, "static")  # 처음에서 더 뒤로 가지 않음
        s.close()


class LatencyAndFailureTests(unittest.TestCase):
    def setUp(self):
        self.proc = load_procedure(FIXTURE)

    def test_latency_metadata(self):
        s = session_with(self.proc, "static", FixedVerifier("c", StepState.COMPLETE))
        s.on_frame(Frame(0))
        s.close()
        rec = next(e for e in s.events if e["event"] == "verdict")
        self.assertIsInstance(rec["verdict"]["latency_ms"], float)
        self.assertEqual(rec["verdict"]["path"], "fast")
        self.assertEqual(rec["observation"], "frame")

    def test_fast_verifier_exception(self):
        s = session_with(self.proc, "static", FailingVerifier("boom"))
        start = time.perf_counter()
        self.assertIsNone(s.on_frame(Frame(0)))
        s.close()
        self.assertLess(time.perf_counter() - start, 0.5)
        v = next(e for e in s.events if e["event"] == "verdict")["verdict"]
        self.assertEqual(v["state"], "UNCERTAIN")
        self.assertTrue(v["error"].startswith("fast_error"))

    def test_fast_verifier_timeout_returns_within_budget(self):
        # action Step의 timeout_ms=200, verifier는 1.5초 걸림
        s = session_with(self.proc, "action", FixedVerifier("slow", StepState.COMPLETE, delay_s=1.5))
        start = time.perf_counter()
        for f in frames(0, 2, 4):
            s.on_frame(f)
        elapsed = time.perf_counter() - start
        s.close()
        v = next(e for e in s.events if e["event"] == "verdict")["verdict"]
        self.assertEqual(v["state"], "UNCERTAIN")
        self.assertTrue(v["error"].startswith("fast_timeout"))
        self.assertLess(v["latency_ms"], 400)
        self.assertLess(elapsed, 0.6)
        self.assertEqual(s.state, StepState.NOT_OBSERVED)  # 늦은 COMPLETE는 버려짐

    def test_deep_path_does_not_block(self):
        deep = FixedVerifier("mock_deep", StepState.MISTAKE, mistake_id="whatever", delay_s=1.0)
        s = session_with(self.proc, "spatial", FixedVerifier("fast", StepState.COMPLETE), deep=deep, enable_deep=True)
        start = time.perf_counter()
        s.on_frame(Frame(0))
        fb = s.on_frame(Frame(1))
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 0.5)  # deep 1초를 기다리지 않음
        self.assertEqual(fb.kind, SUGGEST_NEXT)
        self.assertEqual(s.deep_results, [])
        deadline = time.time() + 5
        while len(s.deep_results) < 2 and time.time() < deadline:
            time.sleep(0.05)
        s.close()
        self.assertEqual(len(s.deep_results), 2)
        self.assertEqual(s.deep_results[0]["verdict"]["path"], "deep")
        self.assertEqual(s.state, StepState.COMPLETE)  # deep 결과는 상태에 반영되지 않음 (MVP)


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.proc = load_procedure(NESPRESSO)
        self.samples, self.episodes = load_dataset(json.loads(DATASET.read_text(encoding="utf-8")))

    def test_dataset_loads(self):
        self.assertEqual(len(self.samples), 7)
        self.assertEqual(len(self.episodes), 3)
        self.assertEqual(len(self.samples[5].frames), 13)  # 39~42s @ 4fps

    def test_sample_metrics_and_report_schema(self):
        v = FixedVerifier("always_complete", StepState.COMPLETE)
        recs = run_samples(v, self.proc, self.samples)
        rep = build_report(AblationConfig("criteria_only"), v.name, "nespresso_timeline_v0", recs)
        for k in REPORT_KEYS:
            self.assertIn(k, rep)
        m = rep["metrics"]
        self.assertAlmostEqual(m["accuracy"]["state_accuracy"], 4 / 7, places=3)
        self.assertEqual(m["accuracy"]["completion"]["recall"], 1.0)
        self.assertEqual(m["reliability"]["availability"], 1.0)
        for k in ("mean", "p50", "p90", "max", "within_1s", "within_2s"):
            self.assertIn(k, m["latency_ms"])
        json.dumps(rep, ensure_ascii=False)  # 직렬화 가능

    def test_failures_and_timeouts_counted(self):
        recs = run_samples(FailingVerifier("f", TimeoutError("net")), self.proc, self.samples)
        m = sample_metrics(recs)
        self.assertEqual(m["reliability"]["availability"], 0.0)
        self.assertEqual(m["reliability"]["timeouts"], 7)
        self.assertIsNone(m["accuracy"]["state_accuracy"])

    def _session_factory(self, verifier, confirmations):
        def make(step_id):
            reg = build_mock_registry()
            reg.register(verifier, default_for=(self.proc.step(step_id).verification.type,))
            return PerformerSession(self.proc, VerificationRouter(reg), start_step=step_id,
                                    confirmations_override=confirmations)
        return make

    def test_temporal_metrics_and_confirmation_ablation(self):
        ep = next(e for e in self.episodes if e.episode_id == "ep_s07_blink_stop")
        v = TimelineVerifier("timeline", [(28.0, "IN_PROGRESS", None), (52.5, "COMPLETE", None)])
        one = run_episode(self._session_factory(v, 1), ep)
        two = run_episode(self._session_factory(v, 2), ep)
        self.assertEqual(one.detected_complete_t, 53.0)  # 1Hz window 판정 → 첫 COMPLETE 53.0s
        self.assertIsNone(two.detected_complete_t)       # 53.4s에 영상이 끝나 2회 확인 전 종료
        tm = temporal_metrics([one, two])
        self.assertEqual(tm["completion_delay_s"]["mean"], 1.0)
        self.assertEqual(tm["missed_completion"], 1)

    def test_false_completion_and_false_intervention(self):
        ep = next(e for e in self.episodes if e.episode_id == "ep_s01_cup")
        v = TimelineVerifier("early", [(4.0, "COMPLETE", None), (6.0, "MISTAKE", "cup_off_spout"),
                                       (8.0, "COMPLETE", None)])
        out = run_episode(self._session_factory(v, 1), ep)
        tm = temporal_metrics([out])
        self.assertEqual(tm["false_completion"], 1)  # 4.0s < 7.5s
        self.assertEqual(tm["false_mistake_intervention"], 1)


class IsolationTests(unittest.TestCase):
    @unittest.skipUnless(paths.resolve_asset("test/inputs/test1_nespressoMachine.mp4").is_file(), "전수자 원본 영상·평가 사진(ai/test, 평가 이미지)은 git에 없음 — AI 담당 PC에서만 실행")
    def test_shared_asset_paths(self):
        self.assertTrue(paths.resolve_asset("test/inputs/test1_nespressoMachine.mp4").is_file())
        self.assertTrue(paths.SHARED["test_pictures"].is_dir())
        self.assertTrue(paths.SHARED["models"].is_dir())
        self.assertTrue(paths.SHARED["runtime"].is_dir())
        for bad in ("v1/prototype/data/skills/nespresso_skill.json", "../secret", "C:/x", "/etc/passwd"):
            with self.assertRaises(paths.AssetPathError, msg=bad):
                paths.resolve_asset(bad)

    def test_v2_does_not_import_v1(self):
        v1_root = str((V2.parent / "v1").resolve()).lower()
        for name, mod in list(sys.modules.items()):
            f = getattr(mod, "__file__", None) or ""
            self.assertFalse(f.lower().startswith(v1_root), name)
        for py in (V2 / "whatnext").glob("*.py"):
            src = py.read_text(encoding="utf-8")
            self.assertNotIn("sys.path", src, py.name)
            self.assertNotRegex(src, r"(?m)^\s*(from|import)\s+(v1|prototype|src)\b", py.name)

    def test_zero_external_ai_calls(self):
        self.assertEqual(NETWORK_ATTEMPTS, [])
        for sdk in ("google.genai", "openai", "anthropic", "requests", "httpx"):
            self.assertNotIn(sdk, sys.modules, sdk)


if __name__ == "__main__":
    unittest.main()
