"""server 시나리오 테스트 (네트워크·GPU 없음, fake 모델).

전수자: 영상 → (fake STT·관찰·구조화) → 초안 → 검토·수정 → 승인
수행자: Skill 목록 → 세션 → AI_ASSIST 확인(확신 못 함 → 직접 확인) → 시간 상태 window 확인(TemporalGate) → 질문
질문: 영상 근거로 답 / 근거 없음 → 전수자 요청 → 전수자 답변 → 같은 질문에 전수자 답변으로 즉시 답 (지식 누적)
"""

import base64
import io
import json
import time
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from whatnext.app import WhatNextApp  # noqa: E402
from whatnext.benchmark import EvidenceResult  # noqa: E402
from whatnext.expert import capability  # noqa: E402
from whatnext.expert.observe import LocalVLMObserver, speech_units  # noqa: E402
from whatnext.expert.pipeline import ExpertPipeline  # noqa: E402
from whatnext.expert.review import ReviewError, apply_edits, approve_skill, review_view  # noqa: E402
from whatnext.expert.structure import LLMStructurer, RuleStructurer, to_procedure  # noqa: E402
from whatnext.expert.stt import Segment, Transcript, Word  # noqa: E402
from whatnext.expert.validate import validate_draft  # noqa: E402
from whatnext.knowledge import KnowledgeIndex, build_chunks  # noqa: E402
from whatnext.llm import FakeClient, GeminiClient, LLMError, complete_json, extract_json  # noqa: E402
from whatnext.store import Store  # noqa: E402
from whatnext.temporal import estimate_shifts, phase_shift  # noqa: E402
from whatnext.verifiers.temporal_roi import TemporalGate  # noqa: E402

VIDEO = AI / "test/inputs/test1_nespressoMachine.mp4"


def jpeg(color=(200, 150, 160), size=(64, 96)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


def transcript():
    def seg(i, a, b, text):
        ws = text.split()
        step = (b - a) / len(ws)
        return Segment(i, a, b, text, [Word(" " + w, round(a + k * step, 2), round(a + (k + 1) * step, 2), 0.9) for k, w in enumerate(ws)])
    return Transcript("ko", "fake-stt", [
        seg(0, 4.6, 8.6, "먼저 컵을 받침대 위에 올려놔주고"),
        seg(1, 8.6, 14.6, "여기 보이는 이 레버를 오른쪽으로 돌려서 열어줍니다."),
        seg(2, 53.0, 55.3, "버튼을 눌러서 추출을 시작합니다."),
    ])


OBS = {  # 단위 순서대로 (speech 0, speech 1, wait 14.6~53.0, speech 2, wait 55.3~163.3)
    0: {"target": "컵", "target_en": "cup", "action": "컵을 받침대에 놓음", "before": "받침대가 비어 있음",
        "after": "컵이 받침대 위 추출구 아래에 있다", "visible": True, "temporal_change": ""},
    1: {"target": "레버", "target_en": "lever", "action": "레버를 돌려 헤드를 엶", "before": "헤드가 닫혀 있음",
        "after": "헤드가 위로 열려 있고 캡슐 홀더가 보인다", "visible": True, "temporal_change": ""},
    2: {"target": "버튼 불빛", "target_en": "button", "action": "", "before": "불빛이 깜빡임", "after": "불빛이 계속 켜져 있다",
        "visible": True, "temporal_change": "버튼 불빛이 깜빡이다 멈춤"},
    3: {"target": "버튼", "target_en": "button", "action": "버튼을 누름", "before": "", "after": "추출이 시작된다",
        "visible": True, "temporal_change": ""},
    4: {"target": "컵", "target_en": "cup", "action": "", "before": "커피가 흐름", "after": "커피가 더 이상 떨어지지 않는다",
        "visible": True, "temporal_change": "커피 줄기가 흐르다 멈춤"},
}

STEPS = {"title": "커피 추출", "equipment": "커피 머신", "equipment_en": "coffee machine", "steps": [
    {"instruction": "컵을 받침대 위, 추출구 아래에 올려놓는다.", "target": "컵", "target_en": "cup", "where": "추출구 아래",
     "complete": ["컵이 받침대 위 추출구 아래에 놓여 있다"], "in_progress": [], "mistakes": [
         {"description": "컵이 추출구에서 벗어남", "correction": "컵을 추출구 아래로 옮겨 주세요", "severity": "critical"}],
     "verification_type": "spatial_relation", "temporal_type": "instant", "observation_ids": [0],
     "source_speech": "먼저 컵을 받침대 위에 올려놔주고", "tip": ""},
    {"instruction": "레버를 오른쪽으로 돌려 헤드를 연다.", "target": "레버", "target_en": "lever", "where": "머신 위",
     "complete": ["헤드가 위로 열려 있고 캡슐 홀더가 보인다"], "in_progress": [], "mistakes": [],
     "verification_type": "static_state", "temporal_type": "instant", "observation_ids": [1],
     "source_speech": "여기 보이는 이 레버를 오른쪽으로 돌려서 열어줍니다.", "tip": ""},
    {"instruction": "버튼 불빛이 깜빡임을 멈출 때까지 기다린다.", "target": "버튼 불빛", "target_en": "button", "where": "",
     "complete": ["불빛이 깜빡이지 않고 2초 이상 켜져 있다"], "in_progress": ["불빛이 깜빡인다"], "mistakes": [],
     "verification_type": "temporal_state", "temporal_type": "wait", "observation_ids": [2], "source_speech": "", "tip": ""},
    {"instruction": "버튼을 눌러 추출을 시작한다.", "target": "버튼", "target_en": "button", "where": "",
     "complete": ["버튼을 손가락으로 누른다"], "in_progress": [], "mistakes": [],
     "verification_type": "procedural_action", "temporal_type": "instant", "observation_ids": [3],
     "source_speech": "버튼을 눌러서 추출을 시작합니다.", "tip": ""},
    {"instruction": "커피 추출이 끝날 때까지 기다린다.", "target": "컵", "target_en": "cup", "where": "추출구 아래",
     "complete": ["커피가 2초 이상 떨어지지 않는다"], "in_progress": ["커피가 흐른다"], "mistakes": [],
     "verification_type": "temporal_state", "temporal_type": "wait", "observation_ids": [4], "source_speech": "", "tip": ""},
]}


class FakeSTT:
    def transcribe(self, wav):
        return transcript()


class FakeVerifierService:
    """StepCheckService 대역: spec 유형별 고정 결과. temporal_roi는 window_state를 순서대로 돌려준다."""

    def __init__(self):
        from whatnext.verifiers.router import SpecRegistry
        self.registry, self._verifiers, self.detector = SpecRegistry([]), {}, None
        self.windows = ["STILL", "ACTIVE", "ACTIVE", "STILL", "STILL"]
        self.calls = []

    def request_check(self, procedure_id, step, sample, *, spec_id=None):
        from whatnext.verifiers.router import CheckResult
        spec = self.registry.get_by_id(spec_id)
        self.calls.append((step.step_id, spec.verifier_type, isinstance(sample.image, list)))
        if spec.verifier_type == "temporal_roi":
            ws = self.windows.pop(0)
            lab = {"STILL": "COMPLETE_EVIDENCE", "ACTIVE": "INCOMPLETE_EVIDENCE"}[ws]
            return CheckResult(procedure_id, step.step_id, "temporal_roi", lab, "x", {"rule": "w", "window_state": ws})
        return CheckResult(procedure_id, step.step_id, spec.verifier_type, "UNKNOWN", "check_unknown",
                           {"rule": "complete_low_probability", "verifier_type": spec.verifier_type})


def fake_temporal_calibration(proc):
    """시간 상태(흐름) Step에 temporal_roi spec이 붙도록 보정 결과를 흉내 낸다."""
    out = {}
    for s in proc["steps"]:
        if s["verification"]["type"] == "temporal_state" and capability.signal_kind(s) == "motion":
            out[s["step_id"]] = (True, {"still_max": 3.6, "active_min": 4.2}, {"auc": 0.95},
                                 {"label": "cup", "box": {"x": [0.3, 0.7], "y": [-1.25, -0.6]}})
    return out


@unittest.skipUnless(VIDEO.is_file(), "전수자 원본 영상·평가 사진(ai/test, 평가 이미지)은 git에 없음 — AI 담당 PC에서만 실행")
class ExpertToPerformerScenario(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="whatnext_test_", dir=str(AI / "server")))
        cls.store = Store(cls.tmp / "store")
        obs_client = FakeClient(lambda msgs, images, schema: json.dumps(OBS[len(obs_client.calls) - 1], ensure_ascii=False))
        st_client = FakeClient([json.dumps(STEPS, ensure_ascii=False)])
        cls.pipe = ExpertPipeline(cls.store, stt=FakeSTT(), observer_factory=lambda v: LocalVLMObserver(obs_client, v, frame_fn=lambda t: jpeg()),
                                  structurer=LLMStructurer(st_client), detector=None,
                                  frame_fn_factory=lambda v: (lambda t: jpeg((int(t) % 255, 100, 100))), calibrate_temporal=False)
        orig = capability.assign
        capability.assign = lambda proc, **kw: orig(proc, temporal_calibrations=fake_temporal_calibration(proc))
        try:
            cls.report = cls.pipe.run(VIDEO, "coffee_test", title_hint="커피 추출")
        finally:
            capability.assign = orig

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_1_draft_structure(self):
        rep, proc = self.report, self.store.read_json("coffee_test", "procedure.json")
        self.assertEqual(len(proc["steps"]), 5)
        self.assertEqual(rep["n_observations"], 5)                       # 발화 3 + 무발화 대기 2
        caps = rep["capabilities"]
        self.assertEqual(caps["s01"], "AI_ASSIST")                         # 정지/공간 → 범용 AI 확인
        self.assertEqual(caps["s03"], "ASSISTED_MANUAL")                   # 깜빡임 → 수동 (E4)
        self.assertEqual(caps["s04"], "ASSISTED_MANUAL")                   # 순간 행동
        self.assertEqual(caps["s05"], "AI_ASSIST")                         # 흐름 멈춤 → temporal_roi
        self.assertTrue((self.store.skill_dir("coffee_test") / "reference_frames/s01.jpg").is_file())
        self.assertTrue((self.store.skill_dir("coffee_test") / "specs/s05.temporal_roi.json").is_file())
        # 행동을 완료 기준으로 쓴 s04는 검토 경고
        self.assertTrue(any("s04" in w and "행동" in w for w in rep["validation"]["warnings"]))
        self.assertEqual(self.store.read_json("coffee_test", "skill.json")["status"], "draft")

    def test_2_review_edit_approve_then_performer(self):
        store = self.store
        v = review_view(store, "coffee_test")
        self.assertEqual(v["status"], "draft")
        apply_edits(store, "coffee_test", {"steps": {"s04": {"complete": ["추출구에서 커피가 나오기 시작한다"]}}})
        with self.assertRaises(ReviewError):
            approve_skill(store, "coffee_test")                            # 자동 확인 Step 기준 확인 없이 승인 불가 (E7)
        self.assertEqual(store.read_json("coffee_test", "procedure.json")["steps"][3]["review"]["status"], "expert_edited")
        self.assertIsNotNone(store.read_json("coffee_test", "procedure.draft_ai.json"))     # AI 원본 보존
        check = FakeVerifierService()
        app = WhatNextApp(store, check_service=check)
        self.assertNotIn("coffee_test", app.performer.skills)              # 승인 전에는 수행자에게 안 보인다
        approve_skill(store, "coffee_test", criteria_confirmed=True)
        app.reload_skills()
        self.assertIn("coffee_test", app.performer.skills)
        with self.assertRaises(ReviewError):
            apply_edits(store, "coffee_test", {"title": "x"})              # 승인 후 수정 불가 (새 버전)

        sess = app.performer.start_session("coffee_test")
        r = sess.request_check(jpeg())                                    # s01 AI_ASSIST: UNKNOWN → '다르다'고 단정하지 않음
        self.assertEqual(r["status"], "UNKNOWN")
        self.assertEqual(r["ui"]["state"], "NOT_CONFIRMED")
        sess.manual_confirm()                                             # AI_ASSIST는 직접 확인 가능
        nxt = sess.next()
        self.assertIsNone(nxt["notice"])                                  # 직접 확인했으므로 경고 없이 이동
        for _ in range(3):
            sess.next()
        self.assertEqual(sess.current_step.step_id, "s05")
        self.assertEqual(sess.current_step.check_input, "window")
        with self.assertRaises(ValueError):
            sess.request_check(jpeg())                                    # window Step에 사진 1장 → 거절
        frames = [jpeg()] * 8
        states = [sess.request_check(frames)["status"] for _ in range(5)]
        # STILL(시작 전) → 아직 아님, ACTIVE ×2 → 진행 중, STILL → 확인 중, STILL → COMPLETE
        self.assertEqual(states, ["INCOMPLETE", "INCOMPLETE", "INCOMPLETE", "UNKNOWN", "COMPLETE"])
        self.assertTrue(all(c[2] for c in check.calls if c[1] == "temporal_roi"))

    def test_3_qa_escalation_loop(self):
        store = self.store
        if store.read_json("coffee_test", "skill.json")["status"] != "approved":
            approve_skill(store, "coffee_test", criteria_confirmed=True)
        app = WhatNextApp(store, check_service=FakeVerifierService())
        sess = app.performer.start_session("coffee_test")
        r = app.ask(sess.session_id, {"question": "다음 단계는 뭐예요?"})
        self.assertEqual((r["status"], r["source"]), ("ANSWERED", "fast_path"))
        r = app.ask(sess.session_id, {"question": "레버는 어느 쪽으로 돌려요?"})
        self.assertEqual(r["status"], "ANSWERED")                          # 전수자 발화·Step 근거 (LLM 없음 → 추출형)
        self.assertIn("오른쪽", r["answer"])
        q = "캡슐 수거함은 얼마나 자주 비워야 하나요?"
        r = app.ask(sess.session_id, {"question": q})
        self.assertEqual(r["status"], "NEEDS_EXPERT")                      # 영상에 없는 질문 → 전수자에게
        rid = r["request_id"]
        r2 = app.ask(sess.session_id, {"question": "캡슐 수거함은 얼마나 자주 비워야 해요?"})
        self.assertEqual(r2["request_id"], rid)                            # 같은 질문은 하나로 묶임
        self.assertEqual(store.requests("coffee_test", status="open")[0]["asked_count"], 2)
        app.answer_request(rid, {"skill_id": "coffee_test", "answer": "캡슐 10개 정도 쌓이면 비워 주세요."})
        self.assertEqual(app.answers(sess.session_id)["answers"][0]["answer"], "캡슐 10개 정도 쌓이면 비워 주세요.")
        sess2 = app.performer.start_session("coffee_test")
        r3 = app.ask(sess2.session_id, {"question": "수거함 언제 비워요?"})
        self.assertEqual((r3["status"], r3["source"]), ("ANSWERED", "expert_qna"))   # 지식 누적
        self.assertIn("10개", r3["answer"])
        r4 = app.ask(sess2.session_id, {"question": "머신에서 연기가 나요"})
        self.assertEqual(r4["status"], "NEEDS_EXPERT")
        self.assertTrue(r4["safety"])

    def test_4_http_api(self):
        store = self.store
        if store.read_json("coffee_test", "skill.json")["status"] != "approved":
            approve_skill(store, "coffee_test", criteria_confirmed=True)
        app = WhatNextApp(store, check_service=FakeVerifierService())
        httpd = app.serve("127.0.0.1", 0)
        port = httpd.server_address[1]
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()

        def call(method, path, body=None):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())
        try:
            st, skills = call("GET", "/api/skills")
            self.assertIn("coffee_test", [s["skill_id"] for s in skills])
            st, view = call("POST", "/api/sessions", {"skill_id": "coffee_test"})
            sid = view["session_id"]
            st, ans = call("POST", f"/api/sessions/{sid}/ask", {"question": "프린터 잉크는 어디 있어요?"})
            self.assertEqual(ans["status"], "NEEDS_EXPERT")
            st, reqs = call("GET", "/api/expert/requests")
            rid = next(r["request_id"] for r in reqs if r["question"].startswith("프린터"))
            st, _ = call("POST", f"/api/expert/requests/{rid}/answer", {"skill_id": "coffee_test", "answer": "이 장비에는 잉크가 없습니다."})
            self.assertEqual(st, 200)
            st, upd = call("GET", f"/api/sessions/{sid}/answers")
            self.assertTrue(any(a["request_id"] == rid for a in upd["answers"]))
            st, bd = call("GET", "/api/skills/coffee_test/bundle")
            self.assertEqual((st, bd["contract"], len(bd["steps"])), (200, "skill_bundle/1", 5))
            self.assertTrue(any(q["answer"].startswith("이 장비에는") for q in bd["qna"]))
            st, rv = call("GET", "/api/expert/skills/coffee_test/review")
            self.assertEqual(rv["status"], "approved")
            fr = "data:image/jpeg;base64," + base64.b64encode(jpeg()).decode()
            call("POST", f"/api/sessions/{sid}/next")
            call("POST", f"/api/sessions/{sid}/next")
            call("POST", f"/api/sessions/{sid}/next")
            call("POST", f"/api/sessions/{sid}/next")
            st, res = call("POST", f"/api/sessions/{sid}/check", {"frames": [fr] * 8})
            self.assertEqual(st, 200)
            self.assertEqual(res["verifier_type"], "temporal_roi")
            st, err = call("POST", "/api/expert/jobs", {"video_path": "../../etc/passwd", "skill_id": "x1"})
            self.assertEqual(st, 400)                                     # 허용 폴더 밖 경로 거절
            st, page = urllib.request.urlopen(f"http://127.0.0.1:{port}/expert").status, None
            self.assertEqual(st, 200)
        finally:
            httpd.shutdown()
            httpd.server_close()


class UnitPieces(unittest.TestCase):
    def test_speech_units_wait_gaps(self):
        u = speech_units(transcript(), 163.3)
        self.assertEqual([x["kind"] for x in u], ["speech", "speech", "wait", "speech", "wait"])
        self.assertEqual(u[2]["t_start"], 14.6)
        self.assertLessEqual(u[0]["obs_end"], u[1]["t_start"])          # 관찰 끝은 다음 발화 시작을 넘지 않는다

    def test_rule_structurer_without_llm(self):
        obs = [{"id": i, "kind": k, "t_start": a, "t_end": b, "speech": sp, "target": "x", "target_en": "", "action": "",
                "before": "", "after": "결과", "visible": True, "temporal_change": tc, "action_t": a}
               for i, (k, a, b, sp, tc) in enumerate([("speech", 0, 5, "컵을 놓아주고 레버를 돌려줍니다.", ""),
                                                      ("wait", 5, 20, "", "흐름"), ("wait", 20, 30, "", "흐름")])]
        d = RuleStructurer().structure(obs)
        self.assertEqual(len(d["steps"]), 3)                              # 절 2개 + 연속 wait 1개로 합침
        proc, problems = to_procedure(d, obs, {"skill_id": "t", "duration": 30})
        self.assertEqual(proc["steps"][2]["evidence"]["observation_ids"], [1, 2])

    def test_to_procedure_no_criteria_becomes_non_visual(self):
        d = {"steps": [{"instruction": "a", "complete": [], "verification_type": "static_state", "observation_ids": [0]}]}
        obs = [{"id": 0, "t_start": 0, "t_end": 1, "action_t": 0.5, "after": ""}]
        proc, problems = to_procedure(d, obs, {"skill_id": "t"})
        self.assertEqual(proc["steps"][0]["verification"]["type"], "non_visual")
        self.assertTrue(problems)

    def test_validate_flags_invented_speech(self):
        d = json.loads(json.dumps(STEPS))
        d["steps"][0]["source_speech"] = "전혀 다른 말을 지어냈다"
        obs = [{"id": i, "t_start": 0, "t_end": 1, "action_t": 0.5, "after": "x", "speech": "", "kind": "speech"} for i in range(5)]
        proc, _ = to_procedure(d, obs, {"skill_id": "t", "duration": 10})
        v = validate_draft(proc, obs, transcript(), 10)
        self.assertTrue(any("STT와 맞지 않음" in w for w in v["warnings"]))

    def test_phase_correlation_recovers_shift(self):
        rng = np.random.default_rng(1)
        base = rng.uniform(0, 255, (120, 160)).astype(np.float32)
        base = (base + np.roll(base, 1, 0) + np.roll(base, 1, 1)) / 3
        moved = np.roll(np.roll(base, 5, 0), -7, 1)
        dx, dy, _ = phase_shift(base, moved)
        self.assertAlmostEqual(dx, -7, delta=0.6)
        self.assertAlmostEqual(dy, 5, delta=0.6)
        sh = estimate_shifts([base, moved, np.roll(moved, 3, 1)])
        self.assertAlmostEqual(sh[2][0], -4, delta=0.8)

    def test_temporal_verifier_stabilized_motion(self):
        """손떨림(전역 이동)만 있는 정지 장면 = STILL, ROI 안에서 무늬가 움직이면 ACTIVE."""
        from whatnext.gdino_detector import Detection
        from whatnext.verifiers.spec import VerificationSpec
        from whatnext.verifiers.temporal_roi import TemporalROIVerifier

        class Det:
            def detect(self, img, labels):
                return [Detection(labels[0], 0.9, (100.0, 120.0, 200.0, 240.0))], 1.0
        spec = VerificationSpec.from_dict({"spec_version": "verification_spec/1", "spec_id": "t", "step_id": "s1", "procedure_id": "p",
                                           "verifier_type": "temporal_roi", "target_object": {"label": "cup"},
                                           "reference_object": {"label": "cup"}, "focus_area": {"frame": "reference", "box": {"x": [0.3, 0.7], "y": [-0.8, -0.2]}},
                                           "temporal": {"signal": "motion_stop", "still_max": 3.0, "active_min": 6.0}})
        v = TemporalROIVerifier(spec, Det(), work_edge=320)
        rng = np.random.default_rng(0)
        scene = rng.uniform(40, 220, (320, 240)).astype(np.float32)
        scene = (scene + np.roll(scene, 1, 0) + np.roll(scene, 1, 1)) / 3

        def frames(active):
            out = []
            for k in range(8):
                f = scene.copy()
                if active:     # ROI(x 130–170, y 160–220) 안에서 아래로 흐르는 줄무늬
                    f[150:230, 140:162] = 128 + 100 * np.sin(np.arange(80)[:, None] / 3.0 + k * 1.3)
                f = np.roll(np.roll(f, int(rng.integers(-6, 7)), 0), int(rng.integers(-6, 7)), 1)   # 손떨림
                buf = io.BytesIO()
                Image.fromarray(np.clip(f, 0, 255).astype(np.uint8)).convert("RGB").save(buf, format="JPEG", quality=95)
                out.append(buf.getvalue())
            return out
        from whatnext.benchmark import ImageSample
        from whatnext.procedure import Criteria, Sampling, Step, Verification
        step = Step("s1", 1, "기다린다", {}, Criteria(("멈춤",)), Verification("temporal_state", "wait", True, Sampling("window", 1, 3, 4)))
        still = json.loads(v.assess(step, ImageSample("a", "s1", frames(False), "")).evidence)
        act = json.loads(v.assess(step, ImageSample("b", "s1", frames(True), "")).evidence)
        self.assertEqual(still["window_state"], "STILL", still)
        self.assertEqual(act["window_state"], "ACTIVE", act)

    def test_temporal_gate(self):
        g = TemporalGate(True, 2)
        self.assertEqual(g.update("STILL")[1], "temporal_not_started")
        self.assertEqual(g.update("ACTIVE")[0], "INCOMPLETE_EVIDENCE")
        self.assertEqual(g.update("STILL")[0], "UNKNOWN")
        self.assertEqual(g.update("BETWEEN")[0], "UNKNOWN")           # 애매하면 연속 카운트 초기화
        self.assertEqual(g.update("STILL")[0], "UNKNOWN")
        self.assertEqual(g.update("STILL")[0], "COMPLETE_EVIDENCE")

    def test_knowledge_ranks_expert_qna_first(self):
        proc = to_procedure(STEPS, [{"id": i, "t_start": i, "t_end": i + 1, "action_t": i, "after": ""} for i in range(5)],
                            {"skill_id": "t"})[0]
        chunks = build_chunks(proc, transcript=transcript().to_dict(),
                              qna_entries=[{"qna_id": "1", "step_id": "s02", "question": "레버가 뻑뻑해요", "answer": "헤드를 살짝 누르며 돌리세요"}])
        hits = KnowledgeIndex(chunks).search("레버가 너무 뻑뻑해서 안 돌아가요")
        self.assertEqual(hits[0]["kind"], "qna")

    def test_llm_json_helpers(self):
        self.assertEqual(extract_json('설명\n```json\n{"a": 1}\n```'), {"a": 1})
        c = FakeClient(["not json", '{"ok": true}'])
        self.assertEqual(complete_json(c, "p", {"type": "object"}), {"ok": True})
        with self.assertRaises(LLMError):
            complete_json(FakeClient(["x", "y"]), "p", {"type": "object"})

    def test_gemini_request_shape_without_key_leak(self):
        sent = []

        def transport(url, payload, timeout, headers=None, raw=None, method="POST"):
            sent.append((url, payload, headers))
            return 200, {}, json.dumps({"candidates": [{"content": {"parts": [{"text": '{"x": 1}'}]}}]}).encode()
        g = GeminiClient("gemini-test", api_key="SECRET", transport=transport)
        self.assertEqual(json.loads(g.complete([{"role": "user", "content": "hi"}], json_schema={"type": "object"})), {"x": 1})
        url, payload, headers = sent[0]
        self.assertNotIn("SECRET", url)                                   # 키는 header로만
        self.assertEqual(headers["x-goog-api-key"], "SECRET")
        self.assertEqual(payload["generationConfig"]["responseMimeType"], "application/json")

    def test_recognizer_color_instance(self):
        from whatnext.gdino_detector import Detection
        from whatnext.recognition import SkillRecognizer

        class Det:
            def detect(self, img, labels):
                return [Detection(labels[0], 0.6, (10.0, 10.0, 50.0, 80.0))], 1.0
        tmp = Path(tempfile.mkdtemp())
        try:
            for name, col in (("pink.jpg", (230, 160, 180)), ("black.jpg", (30, 30, 30))):
                Image.new("RGB", (64, 96), col).save(tmp / name)
            rec = SkillRecognizer(Det())
            rec.add_skill("pink_machine", "분홍 머신", "coffee machine", [tmp / "pink.jpg"])
            rec.add_skill("black_machine", "검정 머신", "coffee machine", [tmp / "black.jpg"])
            r = rec.recognize(jpeg((228, 162, 178)))
            self.assertTrue(r["recognized"])
            self.assertEqual(r["skill_id"], "pink_machine")
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()


class CalibrationPieces(unittest.TestCase):
    def test_change_point_flow_then_stop(self):
        from whatnext.expert.pipeline import change_point
        self.assertEqual(change_point([6, 7, 5.5, 6.2, 5.8, 3.1, 3.0, 2.9]), 5)
        self.assertIsNone(change_point([3, 3.1, 2.9, 3.0, 3.2]))          # 흐름이 없으면 보정하지 않는다
        self.assertIsNone(change_point([6, 6, 6, 3, 6]))                   # 멈춘 뒤 다시 움직이면 변화점 아님

    def test_hand_counter_counts_hands_not_tuple(self):
        from whatnext.expert import references

        class Prov:
            def __init__(self, *a, **k):
                pass

            def observe(self, img, labels):
                return ([], 3.2)
        import whatnext.mediapipe_hands as mh
        orig = mh.HandLandmarkActorProvider
        mh.HandLandmarkActorProvider = Prov
        try:
            tmp = Path(tempfile.mkdtemp())
            (tmp / "m.task").write_bytes(b"x")
            self.assertEqual(references.mediapipe_hand_counter(tmp / "m.task")(jpeg()), 0)
        finally:
            mh.HandLandmarkActorProvider = orig
            shutil.rmtree(tmp, ignore_errors=True)


class QAGate(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = Store(self.tmp)
        proc = to_procedure(STEPS, [{"id": i, "t_start": i, "t_end": i + 1, "action_t": i, "after": ""} for i in range(5)],
                            {"skill_id": "g"})[0]
        self.load = lambda sid: (proc, transcript().to_dict(), None)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_low_answerability_escalates_even_if_llm_would_answer(self):
        from whatnext.qa import QAService
        llm = FakeClient(lambda *a: json.dumps({"answerable": True, "answer": "지어낸 답", "source_ids": ["step:s02"]}))
        qa = QAService(self.store, self.load, llm=llm, verifier=lambda q, ch: 0.1)
        r = qa.ask("g", "s02", "레버는 어느 쪽으로 돌려요?")
        self.assertEqual(r["status"], "NEEDS_EXPERT")
        self.assertEqual(llm.calls, [])                     # gate에서 막혀 LLM을 부르지 않음

    def test_high_answerability_uses_llm_answer_and_strips_leak(self):
        from whatnext.qa import QAService
        llm = FakeClient(lambda *a: json.dumps({"answerable": True, "answer": "오른쪽으로 돌립니다. (source_ids: [step:s02])",
                                                "source_ids": ["step:s02"]}, ensure_ascii=False))
        r = QAService(self.store, self.load, llm=llm, verifier=lambda q, ch: 0.9).ask("g", "s02", "레버는 어느 쪽으로 돌려요?")
        self.assertEqual((r["status"], r["mode"], r["answer"]), ("ANSWERED", "llm", "오른쪽으로 돌립니다."))

    def test_verifier_down_answers_only_from_expert_qna(self):
        from whatnext.qa import QAService

        def down(q, ch):
            raise ConnectionError("d1 down")
        qa = QAService(self.store, self.load, verifier=down)
        self.assertEqual(qa.ask("g", "s02", "레버는 어느 쪽으로 돌려요?")["status"], "NEEDS_EXPERT")
        self.store.add_entry("g", "s02", "레버는 어느 쪽으로 돌려요?", "오른쪽으로 돌리세요.")
        r = qa.ask("g", "s02", "레버는 어느 쪽으로 돌려요?")
        self.assertEqual((r["status"], r["source"]), ("ANSWERED", "expert_qna"))


class AnchoredSkeleton(unittest.TestCase):
    def test_korean_clause_split(self):
        from whatnext.expert.structure import clauses
        self.assertEqual(clauses("먼저 컵을 받침대 위에 올려놔주고 레버를 돌려서 열어줍니다."),
                         ["먼저 컵을 받침대 위에 올려놔주고", "레버를 돌려서 열어줍니다."])
        self.assertEqual(clauses("추출이 잘 이어지고 있고"), ["추출이 잘 이어지고 있고"])        # 진행형은 한 절
        self.assertEqual(clauses("그리고 불빛이 멈출 때까지 기다려주고"), ["그리고 불빛이 멈출 때까지 기다려주고"])

    def test_skeleton_merges_split_sentence_and_keeps_every_clause(self):
        from whatnext.expert.structure import AnchoredStructurer, skeleton
        obs = [{"id": 0, "kind": "speech", "t_start": 0, "t_end": 2, "speech": "여기 보이시는 불빛이"},
               {"id": 1, "kind": "speech", "t_start": 2, "t_end": 4, "speech": "깜빡거림이 멈출 때까지 기다려주고"},
               {"id": 2, "kind": "wait", "t_start": 4, "t_end": 20, "speech": ""},
               {"id": 3, "kind": "speech", "t_start": 20, "t_end": 24, "speech": "캡슐을 버려주고 뚜껑을 닫아주면 완성입니다."}]
        sk = skeleton(obs)
        self.assertEqual([x["text"] for x in sk], ["여기 보이시는 불빛이 깜빡거림이 멈출 때까지 기다려주고", "",
                                                   "캡슐을 버려주고", "뚜껑을 닫아주면 완성입니다."])
        # 계획: [대기(기다려 절 + 뒤 무발화 구간), 캡슐 버리기, 뚜껑 닫기]. LLM이 k=1(캡슐 버리기)을 빠뜨려도 Step은 남는다.
        roles = json.dumps({"roles": [{"k": 0, "role": "action"}, {"k": 1, "role": "action"}, {"k": 2, "role": "action"}]})
        llm = FakeClient([roles, json.dumps({"title": "t", "equipment": "e", "equipment_en": "e", "items": [
            {"k": 0, "skip": False, "skip_reason": "", "instruction": "불빛이 멈출 때까지 기다린다.", "target": "불빛", "target_en": "button",
             "where": "", "complete": ["불빛이 2초 이상 계속 켜져 있다"], "in_progress": [], "mistakes": [],
             "verification_type": "static_state", "temporal_type": "instant", "tip": ""},
            {"k": 2, "skip": True, "skip_reason": "LLM이 skip해도 무시", "instruction": "뚜껑을 닫는다.", "target": "뚜껑", "target_en": "lid", "where": "",
             "complete": ["뚜껑이 닫혀 있다"], "in_progress": [], "mistakes": [], "verification_type": "static_state",
             "temporal_type": "instant", "tip": ""}]}, ensure_ascii=False)])
        d = AnchoredStructurer(llm).structure(obs)
        self.assertEqual([s["source_speech"] for s in d["steps"]],
                         ["여기 보이시는 불빛이 깜빡거림이 멈출 때까지 기다려주고", "캡슐을 버려주고", "뚜껑을 닫아주면 완성입니다."])
        self.assertEqual(d["steps"][0]["verification_type"], "temporal_state")          # 대기 여부는 코드가 정한다
        self.assertEqual(d["steps"][0]["observation_ids"], [0, 1, 2])                     # 합친 절 + 뒤 무발화 구간
        self.assertEqual(d["llm_missing"], [1])
        self.assertEqual(d["role_source"], "llm")

    def test_roles_result_attaches_and_busy_silence_is_not_wait(self):
        """E11: 결과 절 → 앞 Step의 완료 기준 근거, 설명 절 → Step 아님, 화면 활동 큰 무발화 → 앞 행동에 합침 (대기 Step 아님)."""
        from whatnext.expert.structure import plan_steps, skeleton
        obs = [{"id": 0, "kind": "speech", "t_start": 0, "t_end": 3, "speech": "삼성 프린트 조립 방법입니다."},
               {"id": 1, "kind": "speech", "t_start": 3, "t_end": 8, "speech": "이 받침대를 양쪽 구멍에 맞춰서 꽂아줍니다."},
               {"id": 2, "kind": "wait", "t_start": 8, "t_end": 20, "speech": "", "activity_rel": 0.77},
               {"id": 3, "kind": "speech", "t_start": 20, "t_end": 25, "speech": "잘 꽂아주면 받침대가 부착된 것을 확인하실 수 있습니다."},
               {"id": 4, "kind": "speech", "t_start": 25, "t_end": 30, "speech": "뒷편에 구멍 2개가 있습니다."},
               {"id": 5, "kind": "speech", "t_start": 30, "t_end": 33, "speech": "전원 코드를 아래쪽 구멍에 꽂아줍니다."},
               {"id": 6, "kind": "wait", "t_start": 33, "t_end": 60, "speech": "", "activity_rel": 0.4}]
        plan, skipped = plan_steps(skeleton(obs))
        self.assertEqual([(p["role"], p["observation_ids"]) for p in plan], [("action", [1, 2, 3]), ("action", [5]), ("wait", [6])])
        self.assertEqual(plan[0]["spoken_results"], ["잘 꽂아주면 받침대가 부착된 것을 확인하실 수 있습니다."])
        reasons = " ".join(x["reason"] for x in skipped)
        self.assertIn("소개", reasons)
        self.assertIn("화면 활동 큼", reasons)

    def test_role_labeler_falls_back_to_rules(self):
        from whatnext.expert.structure import ClauseRoleLabeler
        lab = ClauseRoleLabeler(FakeClient([json.dumps({"roles": [{"k": 0, "role": "info"}]})]))
        self.assertEqual(lab.label(["뒤쪽에 구멍이 있습니다.", "손잡이를 내려줍니다."]), ["info", "action"])   # k1 누락 → 규칙

    def test_commentary_clause_is_not_a_step(self):
        from whatnext.expert.structure import plan_steps, skeleton
        obs = [{"id": 0, "kind": "speech", "t_start": 0, "t_end": 2, "speech": "버튼을 눌러서 추출을 시작합니다."},
               {"id": 1, "kind": "wait", "t_start": 2, "t_end": 30, "speech": ""},
               {"id": 2, "kind": "speech", "t_start": 30, "t_end": 32, "speech": "추출이 잘 이어지고 있고"},
               {"id": 3, "kind": "wait", "t_start": 32, "t_end": 90, "speech": ""}]
        plan, skipped = plan_steps(skeleton(obs))
        self.assertEqual([(p["role"], p["observation_ids"]) for p in plan], [("action", [0]), ("wait", [1, 3])])
        self.assertEqual(skipped[0]["text"], "추출이 잘 이어지고 있고")


class AnswerSupport(unittest.TestCase):
    def test_support_detects_added_content(self):
        from whatnext.qa import support
        src = [{"text": "[157초 전수자] 캡슐을 버려주고 다시 뚜껑을 닫아주면 완성입니다."}]
        self.assertGreaterEqual(support("캡슐을 버려주고 뚜껑을 닫아주세요.", src), 0.6)
        self.assertLess(support("캡슐 홀더를 열어 캡슐을 제거한 후 다시 닫아주면 됩니다.", src), 0.6)


class ViewAlign(unittest.TestCase):
    """전수자 시점 맞추기 안내 (view_align/1): 판정이 아니라 안내."""

    def test_compare_hints(self):
        from whatnext.alignment import compare
        ref = {"cx": 0.5, "cy": 0.5, "area": 0.30}
        self.assertEqual(compare(ref, {"cx": 0.52, "cy": 0.48, "area": 0.28})[1], [])                     # 비슷함
        self.assertIn("조금 더 가까이 비춰 주세요", compare(ref, {"cx": 0.5, "cy": 0.5, "area": 0.08})[1])  # 멀다
        self.assertIn("카메라를 오른쪽으로 조금 옮겨 주세요", compare(ref, {"cx": 0.8, "cy": 0.5, "area": 0.3})[1])
        s_good, _ = compare(ref, {"cx": 0.5, "cy": 0.5, "area": 0.3})
        s_bad, _ = compare(ref, {"cx": 0.9, "cy": 0.1, "area": 0.05})
        self.assertGreater(s_good, s_bad)

    def test_aligner_with_fake_detector(self):
        import io as _io
        from PIL import Image as _Image
        from whatnext.alignment import ViewAligner
        from whatnext.gdino_detector import Detection

        class Det:
            def __init__(self):
                self.box = (100.0, 100.0, 300.0, 300.0)

            def detect(self, img, labels):
                return [Detection(labels[0], 0.9, self.box)], 1.0
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        _Image.new("RGB", (400, 400), (200, 200, 200)).save(tmp / "ref.jpg")
        b = _io.BytesIO()
        _Image.new("RGB", (400, 400), (190, 190, 190)).save(b, "JPEG")
        det = Det()
        al = ViewAligner(det)
        r = al.align(b.getvalue(), key="k", ref_path=tmp / "ref.jpg", label="printer")
        self.assertTrue(r["available"] and r["aligned"])
        det.box = (300.0, 150.0, 360.0, 210.0)                     # 작고 오른쪽 → 가까이 + 카메라 오른쪽
        r = al.align(b.getvalue(), key="k", ref_path=tmp / "ref.jpg", label="printer")
        self.assertFalse(r["aligned"])
        self.assertIn("조금 더 가까이 비춰 주세요", r["hints"])
        self.assertEqual(al.align(b.getvalue(), key="x", ref_path=None, label="printer")["available"], False)


class SelfTestVeto(unittest.TestCase):
    """승인 전 자체 검사: 전수자 영상의 '시작 전' 장면을 완료로 판정하는 AI 확인 Step은 직접 확인으로 내린다 (E11)."""

    @unittest.skipUnless((AI / "server/data/store/skills/nespresso_auto").is_dir(), "로컬 자동 생성 Skill 필요 (data/store는 git 제외)")
    def test_veto_downgrades_only_false_complete_steps(self):
        from whatnext.expert.selftest import selftest_skill
        from whatnext.verifiers.router import CheckResult
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        store = Store(tmp)
        store.import_skill_dir(AI / "server/data/store/skills/nespresso_auto")
        skill = store.read_json("nespresso_auto", "skill.json")
        ai = [k for k, b in skill["steps"].items() if b.get("capability") == "AI_ASSIST" and "temporal" not in (b.get("verification_spec_id") or "")]
        self.assertGreaterEqual(len(ai), 2)
        bad = ai[0]
        proc = store.read_json("nespresso_auto", "procedure.json")
        r0 = {s["step_id"]: s["evidence"]["observation_range"][0] for s in proc["steps"]}

        class Check:
            def request_check(self, procedure_id, step, sample, *, spec_id=None):
                t = float(sample.sample_id.split(":")[-1])
                label = "COMPLETE_EVIDENCE" if step.step_id == bad and t < r0[bad] else "UNKNOWN"
                return CheckResult(procedure_id, step.step_id, "criteria_choice", label, "", {})
        rep = selftest_skill(store, "nespresso_auto", Check(), frame_fn=lambda t: b"jpeg")
        self.assertEqual(rep["vetoed"], [bad])
        after = store.read_json("nespresso_auto", "skill.json")
        self.assertEqual(after["steps"][bad]["capability"], "ASSISTED_MANUAL")
        self.assertNotIn("verification_spec_id", after["steps"][bad])
        self.assertEqual(after["steps"][ai[1]]["capability"], "AI_ASSIST")          # 다른 Step은 그대로
        self.assertIn("selftest", after["review"])


def image_bytes():
    b = io.BytesIO()
    Image.new("RGB", (64, 48), (120, 120, 120)).save(b, "JPEG")
    return b.getvalue()


class HitlExamples(unittest.TestCase):
    """HITL 플라이휠: 수행자 확인 → 양성, Step 진입 직후 → 음성 (opt-in). 승격은 LOO + Clopper–Pearson 상한."""

    def test_fc_upper_bound(self):
        from whatnext.examples import fc_upper
        self.assertAlmostEqual(fc_upper(0, 29), 0.098, places=2)      # 0/29 → 95% 상한 ≈ 10%
        self.assertGreater(fc_upper(1, 29), fc_upper(0, 29))
        self.assertEqual(fc_upper(0, 0), 1.0)

    def test_promotion_report_separable_vs_not(self):
        from whatnext.examples import promotion_report
        rng = np.random.default_rng(0)
        a, b = rng.normal(size=16), rng.normal(size=16)
        norm = lambda m: m / np.linalg.norm(m, axis=1, keepdims=True)  # noqa: E731
        P = norm(a + 0.05 * rng.normal(size=(12, 16)))
        N = norm(b + 0.05 * rng.normal(size=(30, 16)))
        r = promotion_report(P, N)
        self.assertEqual(r["status"], "candidate")
        self.assertLessEqual(r["fc_bound"], 0.034)
        r2 = promotion_report(P, N[:10])
        self.assertEqual(r2["status"], "collecting")                        # 음성이 적으면 상한이 커서 승격 안 함
        mixed = norm(rng.normal(size=(30, 16)))
        self.assertEqual(promotion_report(mixed[:12], mixed[12:])["status"], "collecting")

    def test_session_collects_pos_on_confirm_and_neg_on_entry(self):
        from whatnext.examples import ExampleStore
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        app = WhatNextApp(Store(tmp / "st"), check_service=None, collect_examples=True,
                          legacy_skill_files=sorted((AI / "server/data/skills").glob("*.json")))
        self.assertIsInstance(app.examples, ExampleStore)
        sess = app.performer.start_session("nespresso_coffee")
        sess.next()                                                     # s02 (직접 확인 Step)
        self.assertTrue(sess.view()["collect_examples"])
        self.assertTrue(sess.observe(image_bytes())["saved_as_before_example"])
        self.assertFalse(sess.observe(image_bytes())["saved_as_before_example"])   # Step당 1장
        sess.manual_confirm(image_bytes())
        self.assertEqual(app.examples.counts("nespresso_coffee")["s02"], {"pos": 1, "neg": 1})
        off = WhatNextApp(Store(tmp / "st2"), check_service=None, legacy_skill_files=sorted((AI / "server/data/skills").glob("*.json")))
        s2 = off.performer.start_session("nespresso_coffee")
        s2.next()
        self.assertFalse(s2.view()["collect_examples"])
        self.assertFalse(s2.observe(image_bytes())["saved_as_before_example"] and off.examples)   # 꺼져 있으면 저장 안 함

    def test_qa_clip_from_speech_source(self):
        from whatnext.qa import _clip
        steps = [{"step_id": "s01", "evidence": {"observation_range": [10.0, 14.0]}}]
        c = _clip("k", steps, [{"kind": "speech", "t": 38.4, "id": "speech:38.4"}])
        self.assertEqual((c["start"], c["end"], c["url"]), (37.4, 45.4, "/api/skills/k/clip/37.4-45.4.mp4"))
        self.assertEqual(_clip("k", steps, [{"kind": "step", "step_id": "s01", "id": "step:s01"}])["start"], 9.5)
        self.assertIsNone(_clip("k", steps, [{"kind": "qna", "id": "qna:1"}]))


class ServerExpertSwap(unittest.TestCase):
    """서버 전수자 분석 경로가 파이프라인 build에 필요한 인자를 모두 넘기는가 (E15 중 발견: vlm·skill_id 누락 → 분석 실패)."""

    def test_swap_passes_required_args_and_gpu_policy(self):
        import argparse
        sys.path.insert(0, str(AI / "server/scripts"))
        import expert_pipeline
        import whatnext_server
        seen = {}

        class Pipe:
            def run(self, *args, **kw):
                return {"ok": True}

        def fake_build(ns, store):
            for k in ("vlm", "skill_id", "observer", "structurer", "gemini_model", "whisper", "no_detector", "refine"):
                getattr(ns, k)
            seen["ns"] = ns
            return Pipe(), None

        class Gpu:
            def __init__(self):
                self.calls = []

            def down(self, *n):
                self.calls.append(("down",) + n)

            def up(self, *n):
                self.calls.append(("up",) + n)
        orig = expert_pipeline.build
        expert_pipeline.build = fake_build
        try:
            for vlm, swaps in (("qwen8b", True), ("gemini", False)):
                gpu = Gpu()
                a = argparse.Namespace(expert_observer="local", expert_vlm=vlm, gemini_model="gemini-3.5-flash-lite", qa_llm="local")
                whatnext_server._Swap(gpu, a, lambda: None).run("v.mp4", "sk1", title_hint="t")
                self.assertEqual(seen["ns"].skill_id, "sk1")
                self.assertEqual(seen["ns"].vlm, vlm)
                self.assertEqual(bool(gpu.calls), swaps)          # Gemini 분석이면 수행자 모델을 내리지 않는다
        finally:
            expert_pipeline.build = orig


class SecondOpinionConsensus(unittest.TestCase):
    """두 모델 합의 (E15): d1 1순위 '완료'(확신 부족) + 두 번째 VLM '완료' → 완료. 그 외에는 d1 판정 그대로."""

    def _verifier(self, probs, op_state, calls):
        from whatnext.benchmark import ImageSample
        from whatnext.expert.capability import criteria_spec
        from whatnext.procedure import _step
        from whatnext.verifiers.reference_compare import CriteriaChoiceVerifier
        from whatnext.verifiers.spec import VerificationSpec
        step_d = {"step_id": "s01", "order": 1, "instruction": "컵을 놓는다.", "visual_target": {"name": "컵"},
                  "criteria": {"complete": ["컵이 추출구 아래 받침대 위에 놓여 있다"], "in_progress": [], "mistakes": []},
                  "verification": {"type": "static_state", "temporal_type": "instant", "visually_verifiable": True,
                                   "sampling": {"mode": "frame", "fps": None, "window_sec": None}, "confirmations_required": 2,
                                   "timeout_ms": 1000, "fast_verifier": None, "deep_verifier": None},
                  "references": [], "evidence": {"timestamps": [1.0], "observation_range": [0.0, 2.0]}, "review": {"status": "ai_draft"}}
        spec = VerificationSpec.from_dict(criteria_spec("k", step_d))

        class Choice:
            def decide(self, images, state, instructions, criteria):
                return {"probabilities": probs}

        class Op:
            min_conf = 0.8

            def judge(self, image, step):
                calls.append(1)
                return {"state": op_state, "confidence": 0.95}
        v = CriteriaChoiceVerifier(spec, None, choice_model=Choice(), image_loader=lambda src, m: Image.new("RGB", (64, 48)))
        v.second_opinion = Op()
        return v, _step(step_d), ImageSample("x", "s01", b"jpg", "")

    def test_consensus_rules(self):
        cases = [({"complete": 0.6, "incomplete": 0.2, "in_progress": 0.1, "not_visible": 0.1}, "complete", "COMPLETE_EVIDENCE", 1),
                 ({"complete": 0.6, "incomplete": 0.2, "in_progress": 0.1, "not_visible": 0.1}, "not_complete", "UNKNOWN", 1),
                 ({"complete": 0.2, "incomplete": 0.6, "in_progress": 0.1, "not_visible": 0.1}, "complete", None, 0),
                 ({"complete": 0.9, "incomplete": 0.05, "in_progress": 0.03, "not_visible": 0.02}, "not_complete", "COMPLETE_EVIDENCE", 0)]
        for probs, op, want, n_calls in cases:
            calls = []
            v, step, sample = self._verifier(probs, op, calls)
            r = v.assess(step, sample)
            if want:
                self.assertEqual(r.label, want, (probs, op))
            else:
                self.assertNotEqual(r.label, "COMPLETE_EVIDENCE")
            self.assertEqual(len(calls), n_calls, (probs, op))     # d1이 이미 확신하거나 1순위가 완료가 아니면 묻지 않는다


class Round6Knowledge(unittest.TestCase):
    """6라운드: 용어 사전(질문 속 alias → 전수자 용어), FAQ 답 정리, 승인 FAQ는 질문이 거의 같을 때만, 형태소 원형."""

    def test_glossary_replaces_alias_with_expert_term(self):
        from whatnext.expert.knowledge_extras import expand_query_terms
        g = {"terms": [{"term": "냉풍", "aliases": ["차가운 바람", "찬바람"]}, {"term": "링", "aliases": ["노즐"]}]}
        self.assertEqual(expand_query_terms("차가운 바람 나오게 하려면요?", g), ("냉풍 나오게 하려면요?", ["냉풍"]))
        self.assertEqual(expand_query_terms("냉풍 버튼은요?", g), ("냉풍 버튼은요?", []))          # 이미 전수자 용어
        self.assertEqual(expand_query_terms("아무 관계 없음", None), ("아무 관계 없음", []))

    def test_clean_answer(self):
        from whatnext.expert.knowledge_extras import clean_answer
        self.assertEqual(clean_answer("케이스의 뒷부분에 꽂아주세요. [67초]에서 설명합니다."), "케이스의 뒷부분에 꽂아주세요.")
        self.assertEqual(clean_answer("아래쪽 구멍에 꽂아야 합니다. (발화: [80초] 이후 두 번째)"), "아래쪽 구멍에 꽂아야 합니다.")

    def test_qna_used_only_on_close_question_match(self):
        from whatnext.qa import qna_match
        h = {"text": "Q. 전원 콘센트는 어디에 꽂아야 하나요?\nA. (전수자) 아래쪽 구멍입니다."}
        self.assertGreaterEqual(qna_match("전원 콘센트는 어디에 꽂아요?", h), 0.6)
        self.assertLess(qna_match("선 두 개 중에 뭘 먼저 꽂아요?", h), 0.6)

    def test_lemma_tokens_link_conjugations(self):
        from whatnext import knowledge
        a, b = knowledge.tokens("드라이기 끄는 법"), knowledge.tokens("전원이 꺼진 상태")
        if not any(t.startswith("@") for t in a):
            self.skipTest("kiwipiepy 없음 (선택 의존성)")
        self.assertIn("@끄", set(a) & set(b))                                   # 끄다 ↔ 꺼지다



class ExternalKnowledge(unittest.TestCase):
    """7라운드: 설명서 모델 확인, 전수자 근거 없을 때만 '참고', 안전 질문 제외, 충돌 문장 제외."""

    def test_model_variants_and_check(self):
        from whatnext.expert.manual import check_model, model_variants
        self.assertEqual(model_variants("SL-M2030"), {"SL-M2030", "M2030", "M203"})
        self.assertTrue(check_model(["Samsung Xpress SL-M203x series 사용 설명서"], "SL-M2030")[0])
        ok, found, title = check_model(["기본편 사용 설명서 SL-C306x series"], "SL-M2030")
        self.assertFalse(ok)                                   # E22: HP 서버의 다른 모델 설명서를 거절
        self.assertIn("C306", title)

    def test_reference_tier_only_when_escalated_and_not_safety(self):
        from whatnext.qa import QAService
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        proc = {"procedure_id": "k", "title": "t", "steps": [{"step_id": "s01", "order": 1, "instruction": "케이스를 연다",
                "visual_target": {}, "criteria": {"complete": ["케이스가 열려 있다"], "mistakes": []}, "evidence": {}}]}
        ext = {"source": "manual", "model": "SM-R510", "chunks": [
            {"page": 12, "text": "무선 충전 패드 위에 케이스를 올려 무선 충전할 수 있습니다", "conflict": False},
            {"page": 13, "text": "케이스를 닫으면 충전되지 않습니다", "conflict": True}]}
        off = QAService(Store(tmp / "off"), lambda sid: (proc, None, None, None, ext))
        self.assertNotIn("reference_info", off.ask("k", "s01", "무선 충전도 되나요?"))      # 기본 끔 (E23)
        qa = QAService(Store(tmp), lambda sid: (proc, None, None, None, ext), manual_reference=True)
        r = qa.ask("k", "s01", "무선 충전도 되나요?")
        self.assertEqual(r["status"], "NEEDS_EXPERT")              # 설명서는 답이 아니라 참고
        self.assertIn("SM-R510", r["reference_info"]["label"])
        self.assertIn("전수자 확인 전", r["reference_info"]["label"])
        self.assertNotIn("reference_info", qa.ask("k", "s01", "케이스에서 연기가 나요"))   # 안전 질문
        r3 = qa.ask("k", "s01", "케이스를 닫으면 충전 안 되나요?")
        self.assertTrue(r3.get("reference_info") is None or "닫으면" not in r3["reference_info"]["text"])   # 충돌 문장 제외


    def test_approved_manual_fact_becomes_answer_evidence(self):
        from whatnext.qa import QAService
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        proc = {"procedure_id": "k", "title": "t", "steps": [{"step_id": "s01", "order": 1, "instruction": "케이스를 연다",
                "visual_target": {}, "criteria": {"complete": ["케이스가 열려 있다"], "mistakes": []}, "evidence": {}}]}
        ext = {"source": "manual", "model": "SM-R510", "chunks": [],
               "approved": [{"text": "충전 케이스 표시등이 빨간색이면 충전 중, 녹색이면 충전 완료입니다", "kind": "fact"}]}
        qa = QAService(Store(tmp), lambda sid: (proc, None, None, None, ext))
        r = qa.ask("k", "s01", "표시등이 녹색이면 충전 완료인가요?")
        self.assertEqual(r["status"], "ANSWERED")                      # 전수자가 승인한 설명서 사실은 답의 근거 (추출형)
        self.assertTrue(any(s["id"].startswith("manual:") for s in r["sources"]))


class ServerScriptCompiles(unittest.TestCase):
    """서버 main()이 지역 import 때문에 이름을 가리지 않는가 (E24에서 서버가 아예 안 뜸: UnboundLocalError)."""

    def test_no_shadowing_imports_in_main(self):
        import ast
        src = (AI / "server/scripts/whatnext_server.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        top = {a.asname or a.name for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
        local = {a.asname or a.name for n in ast.walk(main) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        self.assertEqual(top & local, set())


class E24Regressions(unittest.TestCase):
    """실서버 E2E(E24)에서 찾은 버그."""

    def test_manual_caution_mistake_passes_validation(self):
        from whatnext.procedure import load_procedure
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        d = json.loads((AI / "server/data/store/skills/buds_auto/procedure.json").read_text(encoding="utf-8"))
        st = d["steps"][0]
        st["criteria"]["mistakes"].append({"id": f"{st['step_id']}.manual0", "description": "충전 단자를 닦는다", "correction": "",
                                           "severity": "minor", "origin": "manual"})
        (tmp / "p.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        load_procedure(tmp / "p.json")                   # 설명서 주의사항 승인 후에도 Skill 승인이 막히지 않는다

    def test_expert_answer_reused_even_if_verifier_doubts(self):
        from whatnext.qa import QAService
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        proc = {"procedure_id": "k", "title": "t", "steps": [{"step_id": "s01", "order": 1, "instruction": "케이스를 연다",
                "visual_target": {}, "criteria": {"complete": ["케이스가 열려 있다"], "mistakes": []}, "evidence": {}}]}
        store = Store(tmp)
        qa = QAService(store, lambda sid: (proc, None, None, None, None), verifier=lambda q, ev: 0.1)
        self.assertEqual(qa.ask("k", "s01", "필터 청소는 어떻게 해요?")["status"], "NEEDS_EXPERT")
        store.add_entry("k", "s01", "필터 청소는 어떻게 해요?", "뒤쪽 필터 덮개를 돌려 빼고 솔로 털어 주세요.")
        qa._index = {}
        r = qa.ask("k", "s01", "필터 청소는 어떻게 해요?")
        self.assertEqual((r["status"], r["source"], r["mode"]), ("ANSWERED", "expert_qna", "qna_exact"))
        self.assertTrue(r["answer"].startswith("뒤쪽 필터"))


class E25Realtime(unittest.TestCase):
    """실시간 스트림 보강 (E25): 세션 자기 보정 판정, 버튼 누르기 분류, Step 화면의 설명서 사실."""

    class _Emb:                       # 이미지 색 → 단위 벡터 (빨강=시작 전, 초록=완료)
        def encode(self, images):
            out = []
            for im in images:
                r, g, b = [float(c) for c in im.convert("RGB").resize((1, 1)).getpixel((0, 0))]
                v = np.array([r + 1, g + 1, b + 1], np.float32)
                out.append(v / np.linalg.norm(v))
            return np.stack(out)

    @staticmethod
    def _jpg(color):
        b = io.BytesIO()
        Image.new("RGB", (32, 32), color).save(b, "JPEG", quality=95)
        return b.getvalue()

    def _step(self, tmp):
        from types import SimpleNamespace
        (tmp / "c.jpg").write_bytes(self._jpg((10, 220, 10)))
        (tmp / "b.jpg").write_bytes(self._jpg((220, 10, 10)))
        return SimpleNamespace(reference_image=str(tmp / "c.jpg"), reference_before=str(tmp / "b.jpg"))

    def test_selfcal_needs_start_frames_change_stability(self):
        from whatnext.verifiers.selfcal import SelfCalibratedReference
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        sc, st, state = SelfCalibratedReference(self._Emb()), self._step(tmp), {}
        red, green = self._jpg((200, 40, 40)), self._jpg((30, 210, 30))
        self.assertEqual(sc.update(state, st, red)[1]["rule"], "selfcal_collecting")
        self.assertEqual(sc.update(state, st, red)[1]["rule"], "selfcal_collecting")
        self.assertFalse(sc.update(state, st, red)[0])                    # 시작 화면 그대로 → 완료 아님
        self.assertEqual(sc.update(state, st, green)[1]["rule"], "selfcal_unstable")   # 막 바뀐 화면 (움직이는 중)
        ok, d = sc.update(state, st, green)                               # 바뀐 채로 안정 → 완료
        self.assertTrue(ok, d)
        state3 = {}
        self.assertEqual(sc.update(state3, st, self._jpg((20, 20, 220)))[1]["rule"], "selfcal_target_not_in_view")  # 장비 안 보임
        self.assertEqual(state3["negs"], [])
        state2 = {}
        for _ in range(4):                                                # 처음부터 완료 상태로 들어옴 → 진행하지 않음 (안전)
            ok2, _ = sc.update(state2, st, green)
        self.assertFalse(ok2)

    def test_session_selfcal_adds_complete_only_for_ai_assist(self):
        from types import SimpleNamespace
        from whatnext.performer import PerformerSession
        from whatnext.verifiers.selfcal import SelfCalibratedReference
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        st = self._step(tmp)
        st.capability = "AI_ASSIST"
        sess = PerformerSession.__new__(PerformerSession)
        sess.service = SimpleNamespace(selfcal=SelfCalibratedReference(self._Emb()))
        state = {}
        for color in [(200, 40, 40)] * 3 + [(30, 210, 30)] * 2:
            res = {"status": "INCOMPLETE", "evidence": {"rule": "criteria_choice"}}
            sess._apply_selfcal(res, st, self._jpg(color), state)
        self.assertEqual((res["status"], res["evidence"]["rule"]), ("COMPLETE", "selfcal_reference"))
        st.capability = "AUTO_VERIFY"
        res = {"status": "INCOMPLETE", "evidence": {}}
        sess._apply_selfcal(res, st, self._jpg((30, 210, 30)), {})
        self.assertEqual(res["status"], "INCOMPLETE")

    def test_button_press_and_completion_mark_are_manual(self):
        from whatnext.expert.capability import INDICATOR_RE, PRESS_RE
        self.assertTrue(PRESS_RE.search("전원 레버 아래에 있는 스위치를 누릅니다."))
        self.assertFalse(PRESS_RE.search("레버를 왼쪽으로 누르며 돌립니다."))      # 레버 위치는 결과가 남는다
        self.assertTrue(INDICATOR_RE.search("충전이 완료되었다는 표시가 보입니다."))
        self.assertFalse(INDICATOR_RE.search("표시된 위치에 컵을 놓는다"))

    def test_approved_manual_fact_shown_on_step(self):
        from whatnext.performer import ApprovedSkill
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        store = Store(tmp / "store")
        sd = store.import_skill_dir(AI / "server/data/store/skills/buds_auto")
        ext = store.read_json("buds_auto", "knowledge/external.json")
        ext["suggestions"] = [{"kind": "fact", "text": "녹색이면 충전 완료입니다", "step_order": 5, "status": "suggested"}]
        store.write_json("buds_auto", "knowledge/external.json", ext)
        app = WhatNextApp(store, check_service=None)
        app.approve_external("buds_auto", {"indices": [0]})
        skill = ApprovedSkill.load(Path(sd) / "skill.json")
        notes = skill.steps[4].to_dict()["manual_notes"]
        self.assertEqual(notes[0]["text"], "녹색이면 충전 완료입니다")
        self.assertIn("전수자 확인", notes[0]["label"])
        self.assertEqual(skill.steps[0].to_dict()["manual_notes"], [])


class RecognizerIncremental(unittest.TestCase):
    """승인할 때마다 인식기를 처음부터 다시 만들지 않는다 (E24: 승인 직후 첫 인식 10~19 s)."""

    def test_only_changed_skills_are_reenrolled(self):
        from types import SimpleNamespace
        calls = []

        class Rec:
            def __init__(self):
                self.skills = {}

            def add_skill(self, sid, title, label, paths, crop_paths=()):
                calls.append(sid)
                self.skills[sid] = 1

        app = WhatNextApp.__new__(WhatNextApp)
        app._rec_lock, app._rec_dirty, app.recognizer, app.recognizer_factory = threading.Lock(), set(), None, Rec
        sk = lambda sid: SimpleNamespace(skill_id=sid, title=sid, meta={"equipment_en": "x"}, reference_dir=Path("."),
                                         procedure=SimpleNamespace(source={}), source={})
        app.performer = SimpleNamespace(skills={"a": sk("a"), "b": sk("b")})
        app._get_recognizer()
        self.assertEqual(sorted(calls), ["a", "b"])
        calls.clear()
        app.performer.skills["c"] = sk("c")
        app._get_recognizer()
        self.assertEqual(calls, ["c"])                         # 새 skill만
        calls.clear()
        app._rec_dirty.add("a")
        del app.performer.skills["b"]
        rec = app._get_recognizer()
        self.assertEqual(calls, ["a"])                         # 다시 승인된 skill만 재등록
        self.assertNotIn("b", rec.skills)                      # 승인 취소된 skill은 제거


class E26VisualTarget(unittest.TestCase):
    """작업 위치 영역: 전수자 확인 영역만 · SIFT로 옮김 · 확신 없으면 안 그림."""

    @staticmethod
    def _textured(seed=0, size=(480, 360)):
        rng = np.random.default_rng(seed)
        im = Image.new("RGB", size, (200, 200, 200))
        from PIL import ImageDraw
        d = ImageDraw.Draw(im)
        for _ in range(160):
            x, y = rng.integers(0, size[0]), rng.integers(0, size[1])
            r = int(rng.integers(4, 22))
            d.rectangle([x, y, x + r, y + r], fill=tuple(int(v) for v in rng.integers(0, 255, 3)))
        return im

    def test_sift_moves_region_and_abstains_on_blank(self):
        from whatnext.target_match import ReferenceRegionMatcher
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        ref = self._textured()
        ref.save(tmp / "ref.jpg", quality=95)
        box = [0.4, 0.4, 0.6, 0.6]
        live = Image.new("RGB", (480, 360), (200, 200, 200))
        live.paste(ref.crop((40, 30, 480, 360)), (0, 0))              # 왼쪽 위로 40·30 px 이동
        b = io.BytesIO()
        live.save(b, "JPEG", quality=95)
        m = ReferenceRegionMatcher(None)
        got, d = m.locate(tmp / "ref.jpg", box, b.getvalue())
        self.assertEqual(d["method"], "sift_homography")
        self.assertAlmostEqual((got[0] + got[2]) / 2, 0.5 - 40 / 480, delta=0.02)
        self.assertAlmostEqual((got[1] + got[3]) / 2, 0.5 - 30 / 360, delta=0.02)
        blank = io.BytesIO()
        Image.new("RGB", (480, 360), (90, 90, 90)).save(blank, "JPEG")
        self.assertIsNone(m.locate(tmp / "ref.jpg", box, blank.getvalue())[0])   # 대응 없음 → 그리지 않음

    def test_only_confirmed_region_is_locatable_and_review_ops(self):
        from whatnext.expert.targets import apply_proposals, set_target
        skill = {"steps": {"s01": {"capability": "AI_ASSIST"}, "s02": {}}, "targets": {}}
        proc = {"steps": [{"step_id": "s01", "visual_target": {"name": "컵"}}, {"step_id": "s02", "visual_target": {"name": "레버"}}]}
        apply_proposals(skill, proc, {"s01": {"box": [0.1, 0.1, 0.3, 0.3], "proposed_by": "vlm"}, "s02": {"box": None}},
                        lambda s: f"x/{s}.jpg")
        self.assertEqual(skill["targets"]["t_s01"]["status"], "proposed")
        self.assertNotIn("t_s02", skill["targets"])
        set_target(skill, "s01", "confirm")
        self.assertEqual(skill["targets"]["t_s01"]["status"], "confirmed")
        set_target(skill, "s02", "set", box=[0.2, 0.2, 0.5, 0.6], image_rel="x/s02.jpg")
        self.assertEqual(skill["steps"]["s02"]["target"]["region"], "t_s02")
        with self.assertRaises(ValueError):
            set_target(skill, "s02", "set", box=[0.5, 0.2, 0.4, 0.6])
        set_target(skill, "s01", "remove")
        self.assertNotIn("t_s01", skill["targets"])
        self.assertNotIn("region", skill["steps"]["s01"]["target"])

    @unittest.skipUnless((Path(__file__).resolve().parents[1] / "data/store/skills/nespresso_auto/reference_frames/s01.jpg").is_file(), "시연 레슨의 실제 사진(reference_frames)은 git에 없음 — AI 담당 PC에서만 실행")
    def test_locate_api_uses_confirmed_reference_match(self):
        from whatnext.target_match import ReferenceRegionMatcher
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        store = Store(tmp / "store")
        sd = Path(store.import_skill_dir(AI / "server/data/store/skills/nespresso_auto"))
        sk = json.loads((sd / "skill.json").read_text(encoding="utf-8"))
        sk["status"] = "approved"
        (sd / "skill.json").write_text(json.dumps(sk, ensure_ascii=False), encoding="utf-8")
        app = WhatNextApp(store, check_service=None, target_matcher=ReferenceRegionMatcher(None))
        app.reload_skills()
        sess = app.performer.start_session("nespresso_auto")
        st = sess.current_step
        self.assertTrue(st.target_locatable)
        r = sess.locate((sd / "reference_frames" / f"{st.step_id}.jpg").read_bytes())   # 같은 장면 → 영역 그대로
        tr = r["guidance"]["target_region"]
        self.assertEqual(tr["basis"]["source"], "REFERENCE_MATCH")
        box = sk["targets"][f"t_{st.step_id}"]["box"]
        self.assertAlmostEqual(tr["x"], box[0], delta=0.03)
        app.set_target("nespresso_auto", {"step_id": st.step_id, "action": "remove"})       # 전수자가 영역 없음으로
        sess2 = app.performer.start_session("nespresso_auto")
        self.assertFalse(sess2.current_step.target_locatable)


class E27Lesson(unittest.TestCase):
    """튜토리얼(레슨) 모드 (E27): 작업 전 화면 등록, '다 했어요' 판정, Step 클립·Range, 완료 기준 점검, 페이지 경로."""

    _Emb, _jpg, _step = E25Realtime._Emb, staticmethod(E25Realtime._jpg), E25Realtime._step

    def test_baseline_replaces_auto_collection_and_claim_skips_stability(self):
        from whatnext.verifiers.selfcal import SelfCalibratedReference
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        sc, st = SelfCalibratedReference(self._Emb()), self._step(tmp)
        red, green = self._jpg((200, 40, 40)), self._jpg((30, 210, 30))
        state = {}
        self.assertTrue(sc.set_baseline(state, st, red))
        ok, d = sc.update(state, st, green, claim=True)               # [다 했어요] 1장: 모으기·안정성 없이 바로 판정
        self.assertTrue(ok, d)
        self.assertTrue(d["baseline"] and d["claim"])
        state2 = {}
        sc.set_baseline(state2, st, red)
        self.assertFalse(sc.update(state2, st, red, claim=True)[0])   # 그대로면 완료 아님 (안 하고 누름)
        state3 = {}
        sc.set_baseline(state3, st, red)
        self.assertEqual(sc.update(state3, st, green)[1]["rule"], "selfcal_unstable")   # 연속 스트림은 안정성 유지

    def test_session_baseline_only_for_ai_assist(self):
        from types import SimpleNamespace
        from whatnext.performer import PerformerSession
        from whatnext.verifiers.selfcal import SelfCalibratedReference
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        st = self._step(tmp)
        st.capability, st.step_id = "AI_ASSIST", "s01"
        logs = []

        class _Sess(PerformerSession):          # 클래스 속성은 건드리지 않는다 (하위 클래스에서만 current_step 고정)
            current_step = property(lambda self: st)
        sess = _Sess.__new__(_Sess)
        sess.lock, sess.session_id, sess._selfcal = threading.Lock(), "x1", {}
        sess.service = SimpleNamespace(selfcal=SelfCalibratedReference(self._Emb()), log=lambda rec, **kw: logs.append(rec))
        self.assertTrue(sess.set_baseline(self._jpg((200, 40, 40)))["baseline"])
        self.assertTrue(sess._selfcal.get("baseline"))
        st.capability = "ASSISTED_MANUAL"                                  # E32: 직접 확인 Step도 AI 참고 의견용으로 등록
        self.assertTrue(sess.set_baseline(self._jpg((200, 40, 40)))["baseline"])
        st.capability = "MANUAL_ONLY"
        self.assertEqual(sess.set_baseline(self._jpg((200, 40, 40)))["reason"], "not_ai_assist_step")
        self.assertEqual([r["type"] for r in logs], ["baseline", "baseline", "baseline"])

    def test_criteria_lint(self):
        from whatnext.expert.validate import criteria_lint
        self.assertEqual(len(criteria_lint(["케이스가 열려 있으며 이어폰이 내부에 보입니다."])), 1)
        self.assertEqual(len(criteria_lint(["레버가 위쪽으로 올라가며 화면 기준으로 왼쪽을 향하고 있습니다."])), 2)
        self.assertEqual(criteria_lint(["케이스 뚜껑이 열려 있다.", "전원 케이블이 프린터 뒷면 아래쪽 단자에 꽂혀 있다."]), [])

    def test_range_requests_for_video(self):
        from whatnext.performer_api import serve
        from types import SimpleNamespace
        body = bytes(range(200)) * 10
        httpd = serve(SimpleNamespace(), "127.0.0.1", 0, raw_routes=[("GET", r"/v\.mp4", lambda m, h: (body, "video/mp4"))])
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        url = f"http://127.0.0.1:{httpd.server_address[1]}/v.mp4"
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Range": "bytes=0-1"}), timeout=10) as r:
            self.assertEqual((r.status, r.read(), r.headers["Content-Range"]), (206, body[:2], f"bytes 0-1/{len(body)}"))
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Range": "bytes=100-"}), timeout=10) as r:
            self.assertEqual(r.read(), body[100:])
        with urllib.request.urlopen(url, timeout=10) as r:
            self.assertEqual((r.status, len(r.read()), r.headers["Accept-Ranges"]), (200, len(body), "bytes"))

    def test_lesson_clip_from_references(self):
        from types import SimpleNamespace
        from whatnext.performer import ApprovedSkill
        sk = ApprovedSkill.__new__(ApprovedSkill)
        sk.skill_id = "k"
        R = lambda t, shows, t_end=None: SimpleNamespace(t=t, t_end=t_end, shows=shows)  # noqa: E731
        s = SimpleNamespace(references=(R(11.5, "before"), R(20.8, "complete")), evidence={"observation_range": [13.0, 21.3]})
        c = sk._lesson_clip(s, None)
        self.assertEqual((c["start"], c["end"]), (11.0, 22.1))
        self.assertTrue(c["url"].startswith("/api/skills/k/clip/11.0-22.1"))
        s2 = SimpleNamespace(references=(R(10.0, "before"), R(60.0, "complete")), evidence={})
        c2 = sk._lesson_clip(s2, None)
        self.assertAlmostEqual(c2["end"] - c2["start"], 20.0, places=1)      # 최대 20초, 끝(결과) 쪽을 남긴다
        self.assertIsNone(sk._lesson_clip(SimpleNamespace(references=(), evidence={}), None))

    def test_learn_page_is_default(self):
        page = (AI / "server/whatnext/static/learn.html").read_text(encoding="utf-8")
        for needle in ("/baseline", "user_claim", "lesson_clip", "playsinline", "manual_confirm", "safe-area-inset-bottom"):
            self.assertIn(needle, page)
        src = (AI / "server/whatnext/app.py").read_text(encoding="utf-8")
        self.assertIn('"/": "learn.html"', src)
        self.assertIn('"/demo": "performer_demo.html"', src)


class E28E29Accuracy(unittest.TestCase):
    """11라운드: '여기' 상자 3단계(작업 위치 주변 SIFT), [다 했어요] 전용 자기 보정 기준."""

    def test_local_sift_stage_moves_box_with_object(self):
        from whatnext.target_match import ReferenceRegionMatcher
        rng = np.random.default_rng(0)
        tex = (rng.random((240, 320)) * 255).astype(np.uint8)
        tex = np.kron(tex[:60, :80], np.ones((4, 4), np.uint8))           # 큰 무늬 (특징점이 잘 잡히게)
        ref = Image.fromarray(np.stack([tex] * 3, -1))
        live = Image.new("RGB", ref.size, (128, 128, 128))
        live.paste(ref.crop((80, 60, 240, 180)), (120, 40))                 # 물체(상자 주변)가 오른쪽 위로 옮겨짐
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        ref.save(tmp / "r.jpg", quality=95)
        box = [0.375, 0.375, 0.625, 0.625]                                 # (120,90)-(200,150)
        m = ReferenceRegionMatcher(None, min_inliers=10 ** 6)              # 1단계(전체 SIFT)를 끈다
        b, d = m.locate(str(tmp / "r.jpg"), box, live)
        self.assertEqual(d["method"], "sift_local", d)
        self.assertAlmostEqual((b[0] + b[2]) / 2, (160 + 40) / 320, delta=0.03)
        self.assertAlmostEqual((b[1] + b[3]) / 2, (120 - 20) / 240, delta=0.03)
        off = ReferenceRegionMatcher(None, min_inliers=10 ** 6, local_sift=False)
        self.assertIsNone(off.locate(str(tmp / "r.jpg"), box, live)[0])

    def test_claim_margin_only_after_baseline(self):
        from whatnext.verifiers.selfcal import SelfCalibratedReference
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        st = E25Realtime._step(E25Realtime(), tmp)
        sc = SelfCalibratedReference(E25Realtime._Emb(), margin=0.9, claim_margin=0.0)   # 연속 기준은 사실상 불가능하게
        red, green = E25Realtime._jpg((200, 40, 40)), E25Realtime._jpg((30, 210, 30))
        s1 = {}
        sc.set_baseline(s1, st, red)
        self.assertTrue(sc.update(s1, st, green, claim=True)[0])            # 등록 + [다 했어요] → claim_margin
        s2 = {"negs": [], "prev": None}
        for _ in range(2):
            sc.update(s2, st, red)
        sc.update(s2, st, green)
        self.assertFalse(sc.update(s2, st, green, claim=True)[0])           # 등록 없이 누름 → 기존 margin


class E33BackgroundAnchor(unittest.TestCase):
    """2026-11-18 휴대폰 시연: 같은 무늬 바닥에서 물체만 옮기면 SIFT 변환이 바닥에 맞아 '여기'가 물체 옆에 그려졌다."""

    @staticmethod
    def _scene(obj_xy, size=(480, 360)):
        """무늬 배경(고정) + 무늬 없는 물체(회색 사각형)를 obj_xy에 둔 장면."""
        im = E26VisualTarget._textured(seed=1, size=size)
        from PIL import ImageDraw
        x, y = obj_xy
        ImageDraw.Draw(im).rectangle([x, y, x + 80, y + 60], fill=(120, 110, 200))
        return im

    def test_background_only_transform_is_rejected(self):
        from whatnext.target_match import ReferenceRegionMatcher
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self._scene((200, 150)).save(tmp / "ref.jpg", quality=95)
        box = [200 / 480, 150 / 360, 280 / 480, 210 / 360]                 # 전수자 상자 = 물체
        live = io.BytesIO()
        self._scene((60, 40)).save(live, "JPEG", quality=95)                # 배경은 그대로, 물체만 왼쪽 위로
        old = ReferenceRegionMatcher(None, min_on_target=0, min_distinct=0)
        b0, d0 = old.locate(tmp / "ref.jpg", box, live.getvalue())
        self.assertEqual(d0["method"], "sift_homography")                   # 예전: 바닥에 맞춰 원래 자리(물체 없음)에 그림
        self.assertAlmostEqual((b0[0] + b0[2]) / 2, 240 / 480, delta=0.03)
        b1, d1 = ReferenceRegionMatcher(None).locate(tmp / "ref.jpg", box, live.getvalue())
        self.assertNotEqual(d1.get("method"), "sift_homography", d1)       # 지금: 상자 안 대응점이 없어 쓰지 않는다
        self.assertEqual(d1["sift"]["reject"], "background")
        # 전수자 영상 안(같은 장소, 물체 고정)의 상자 옮기기는 배경 기준 변환을 그대로 쓴다
        same = io.BytesIO()
        self._scene((200, 150)).crop((30, 20, 480, 360)).resize((480, 360)).save(same, "JPEG", quality=95)
        self.assertIsNotNone(ReferenceRegionMatcher(None).locate(tmp / "ref.jpg", box, same.getvalue(), same_scene=True)[0])

    def test_degenerate_and_offscreen_helpers(self):
        from whatnext.target_match import _distinct, _visible_frac
        pts = np.float32([[10, 10]] * 6 + [[100, 50]] * 6 + [[200, 80]] * 3).reshape(-1, 1, 2)
        self.assertEqual(_distinct(pts, np.ones((15, 1), np.uint8)), 3)     # 15개가 3곳에 몰림 → 퇴화
        self.assertAlmostEqual(_visible_frac([0.5, 0.5, 1.5, 1.5]), 0.25)
        self.assertAlmostEqual(_visible_frac([0.1, 0.1, 0.3, 0.3]), 1.0)


class E31E32Realtime(unittest.TestCase):
    """실기기 피드백 반영: 서버가 정하는 통과 확정, 잘못된 행동 안내, 직접 확인 Step의 AI 참고 의견, 물체 단위 '여기'."""

    def _sess(self, clock):
        from whatnext.performer import PerformerSession
        sess = PerformerSession.__new__(PerformerSession)
        sess.clock = clock
        return sess

    def test_stream_confirm_two_of_three_with_top_complete(self):
        t = [0.0]
        sess, state = self._sess(lambda: t[0]), {}
        seq = [("COMPLETE", "complete_choice"), ("UNKNOWN", "complete_low_probability"), ("COMPLETE", "complete_choice")]
        out = []
        for st, rule in seq:                     # 실기기 버즈 s03: 완료·확신부족(1순위 완료)·완료 → 확정
            t[0] += 0.7
            r = {"status": st, "evidence": {"rule": rule}}
            sess._confirm(r, state, claim=False)
            out.append(r["confirmed"])
        self.assertEqual(out, [False, False, True])
        state2 = {}
        for st, rule in [("COMPLETE", "complete_choice"), ("INCOMPLETE", "incomplete_choice"), ("COMPLETE", "complete_choice")]:
            t[0] += 0.7
            r = {"status": st, "evidence": {"rule": rule}}
            sess._confirm(r, state2, claim=False)
        self.assertFalse(r["confirmed"])          # 사이에 '미완료'가 있으면 확정하지 않는다

    def test_claim_upgraded_only_with_recent_stream_complete(self):
        t = [0.0]
        sess, state = self._sess(lambda: t[0]), {}
        sess._confirm({"status": "COMPLETE", "evidence": {"rule": "complete_choice"}}, state, claim=False)
        t[0] += 2.0
        r = {"status": "UNKNOWN", "evidence": {"rule": "complete_low_probability"}}
        sess._confirm(r, state, claim=True)
        self.assertEqual((r["status"], r["confirmed"], r["evidence"]["rule"]), ("COMPLETE", True, "claim_with_recent_complete"))
        t[0] += 10.0                              # 오래된 자동 확인은 쓰지 않는다
        r2 = {"status": "UNKNOWN", "evidence": {"rule": "complete_low_probability"}}
        sess._confirm(r2, state, claim=True)
        self.assertFalse(r2["confirmed"])
        r3 = {"status": "INCOMPLETE", "evidence": {"rule": "incomplete_choice"}}
        sess._confirm(r3, {"hist": [{"t": t[0], "status": "COMPLETE", "top_complete": True, "claim": False}]}, claim=True)
        self.assertFalse(r3["confirmed"])         # 1순위가 미완료면 올리지 않는다

    def test_no_change_hint_only_when_baseline_and_not_complete(self):
        from whatnext.performer import PerformerSession
        r = {"status": "UNKNOWN"}
        PerformerSession._hint(r, {"change_from_start": 0.01, "baseline": True})
        self.assertEqual(r["hint"]["code"], "NO_CHANGE")
        for res, det in [({"status": "COMPLETE"}, {"change_from_start": 0.01, "baseline": True}),
                         ({"status": "UNKNOWN"}, {"change_from_start": 0.2, "baseline": True}),
                         ({"status": "UNKNOWN"}, {"change_from_start": 0.01, "baseline": False})]:
            PerformerSession._hint(res, det)
            self.assertNotIn("hint", res)

    def test_assisted_step_gets_ai_opinion_but_stays_manual(self):
        from types import SimpleNamespace
        from whatnext.verifiers.selfcal import SelfCalibratedReference
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        st = E25Realtime._step(E25Realtime(), tmp)
        st.capability = "ASSISTED_MANUAL"
        sess = self._sess(lambda: 0.0)
        sess.service = SimpleNamespace(selfcal=SelfCalibratedReference(E25Realtime._Emb()))
        state = {}
        sess.service.selfcal.set_baseline(state, st, E25Realtime._jpg((200, 40, 40)))
        res = {"status": "MANUAL"}
        sess._assist(res, st, E25Realtime._jpg((30, 210, 30)), state, claim=True)
        self.assertEqual((res["status"], res["assist"]["similar"]), ("MANUAL", True))     # 의견만, 통과는 사람이
        res2 = {"status": "MANUAL"}
        sess._assist(res2, st, E25Realtime._jpg((200, 40, 40)), state, claim=True)
        self.assertEqual((res2["assist"]["similar"], res2["hint"]["code"]), (False, "NO_CHANGE"))

    def test_object_stage_merges_overlapping_parts_and_rejects_weak(self):
        from types import SimpleNamespace
        from whatnext.target_match import ObjectStage
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        Image.new("RGB", (100, 100), (30, 210, 30)).save(tmp / "ref.jpg")
        D = lambda b, s=0.9: SimpleNamespace(box=b, score=s)  # noqa: E731

        class Det:
            def __init__(self, dets):
                self.dets = dets

            def detect(self, im, labels):
                return (self.dets if im.size != (100, 100) else [D((0, 0, 100, 100))]), 0

        class Emb:                                # 초록 = 대상, 빨강 = 다른 물체
            def encode(self, ims):
                out = []
                for im in ims:
                    r, g, b = [float(c) for c in im.convert("RGB").resize((1, 1)).getpixel((0, 0))]
                    v = np.array([r + 1, g + 1, b + 1], np.float32)
                    out.append(v / np.linalg.norm(v))
                return np.stack(out)
        live = Image.new("RGB", (200, 200), (200, 40, 40))
        live.paste(Image.new("RGB", (60, 60), (30, 210, 30)), (20, 20))
        obj = {"name": "case", "bank": [(str(tmp / "ref.jpg"), [0, 0, 1, 1])]}
        st = ObjectStage(Det([D((20, 20, 80, 80)), D((25, 25, 80, 60))]), Emb())       # 같은 물체의 두 부분 → 합쳐서 통과
        b, d = st.locate(str(tmp / "ref.jpg"), [0, 0, 1, 1], obj, live)
        self.assertIsNotNone(b, d)
        self.assertTrue(0.09 <= b[0] <= 0.13 and b[2] <= 0.41, b)                     # 같은 물체(초록) 범위 안
        st2 = ObjectStage(Det([D((120, 120, 180, 180))]), Emb())                     # 빨간 다른 물체만 → 그리지 않는다
        self.assertIsNone(st2.locate(str(tmp / "ref.jpg"), [0, 0, 1, 1], obj, live)[0])


class MobileAppSupport(unittest.TestCase):
    """모바일 앱 화면이 쓰는 AI 서버 기능: [도움 요청] 직접 전달, 초안 검토 경고 코드."""

    def test_criteria_lint_codes(self):
        from whatnext.expert.validate import criteria_lint_codes
        codes = [x["code"] for x in criteria_lint_codes(["레버가 위쪽으로 올라가며 화면 기준으로 왼쪽을 향하고 있습니다."])]
        self.assertEqual(sorted(codes), ["MULTI", "VIEWPOINT"])
        self.assertEqual(criteria_lint_codes(["케이스 뚜껑이 열려 있다."]), [])

    def test_escalate_and_review_lint_over_http(self):
        from whatnext.app import WhatNextApp
        from whatnext.expert.review import approve_skill
        from whatnext.store import Store
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        store = Store(tmp / "st")
        store.import_skill_dir(AI / "server/data/store/skills/buds_auto")
        app = WhatNextApp(store, check_service=None)
        httpd = app.serve("127.0.0.1", 0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        base = f"http://127.0.0.1:{httpd.server_address[1]}"

        def call(method, path, body=None):
            req = urllib.request.Request(base + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())
        rv = call("GET", "/api/expert/skills/buds_auto/review")
        self.assertTrue(all("lint" in s for s in rv["steps"]))
        sid = rv["steps"][0]["step_id"]
        call("POST", "/api/expert/skills/buds_auto/edits", {"steps": {sid: {"complete": ["케이스가 열려 있으며 이어폰이 보인다."]}}})
        rv = call("GET", "/api/expert/skills/buds_auto/review")
        self.assertEqual([x["code"] for x in rv["steps"][0]["lint"]], ["MULTI"])       # 수정하면 다시 점검
        call("POST", "/api/expert/skills/buds_auto/edits", {"steps": {sid: {"complete": ["케이스 뚜껑이 열려 있다."]}}})
        approve_skill(store, "buds_auto", criteria_confirmed=True)
        app.reload_skills()
        sess = call("POST", "/api/sessions", {"skill_id": "buds_auto"})
        r1 = call("POST", f"/api/sessions/{sess['session_id']}/escalate", {"question": "케이스가 안 닫혀요"})
        self.assertEqual((r1["status"], r1["source"]), ("NEEDS_EXPERT", "escalated"))
        r2 = call("POST", f"/api/sessions/{sess['session_id']}/escalate", {"question": "케이스가 안 닫혀요"})
        self.assertEqual(r1["request_id"], r2["request_id"])                              # 같은 질문은 하나로 묶는다
        opened = call("GET", "/api/expert/requests")
        self.assertEqual([r["request_id"] for r in opened], [r1["request_id"]])

    def test_suggested_questions_answer_from_step_and_group_per_step(self):
        """15라운드 실서버 점검: 앱 추천 질문이 모두 전수자에게 넘어갔고, 다른 Step의 '이거 어떻게 해요?'가 한 요청으로 묶였다."""
        from whatnext.qa import QAService
        from whatnext.store import Store
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        steps = [{"step_id": "s01", "order": 1, "instruction": "케이스를 열어주세요.", "visual_target": {"name": "케이스"},
                  "criteria": {"complete": ["케이스 뚜껑이 열려 있다."], "mistakes": []}},
                 {"step_id": "s02", "order": 2, "instruction": "이어폰을 케이스에 꽂아주세요.", "visual_target": {"name": "이어폰"},
                  "criteria": {"complete": ["이어폰 두 개가 케이스 안에 있다."],
                               "mistakes": [{"description": "좌우를 바꿔 꽂음", "correction": "L·R 표시에 맞춰 다시 꽂기"}]}}]
        proc = {"steps": steps}
        qa = QAService(Store(tmp), lambda sid: (proc, None, None))
        r = qa.ask("k", "s01", "이거 어떻게 해요?")
        self.assertEqual((r["status"], r["intent"]), ("ANSWERED", "how"))
        self.assertIn("케이스를 열어주세요", r["answer"])
        self.assertIn("케이스 뚜껑이 열려 있다", r["answer"])
        r = qa.ask("k", "s02", "다 됐는지 어떻게 알아요?")
        self.assertEqual((r["status"], r["intent"]), ("ANSWERED", "done"))
        self.assertIn("이어폰 두 개가 케이스 안에 있다", r["answer"])
        r = qa.ask("k", "s02", "잘못하면 어떻게 돼요?")
        self.assertEqual((r["intent"], "좌우를 바꿔 꽂음" in r["answer"]), ("mistake", True))
        self.assertEqual(qa.ask("k", "s01", "잘못하면 어떻게 돼요?")["status"], "NEEDS_EXPERT")   # 등록된 경우 없음 → 근거 검색 → 전수자
        self.assertNotEqual(qa.ask("k", "s01", "충전기는 어떻게 해요?").get("intent"), "how")  # 구체적인 대상 → Step 안내로 답하지 않음
        a = qa._escalate("k", "s01", "이 부분이 헷갈려요", "x", [])
        b = qa._escalate("k", "s02", "이 부분이 헷갈려요", "x", [])
        c = qa._escalate("k", "s02", "이 부분이 헷갈려요", "y", [])
        self.assertNotEqual(a["request_id"], b["request_id"])                     # 다른 Step = 다른 요청
        self.assertEqual(b["request_id"], c["request_id"])                        # 같은 Step의 같은 질문은 묶는다

    def test_access_key_for_shared_server(self):
        """팀 공용 AI 서버(15라운드): 접속 키를 켜면 헤더 X-Access-Key 또는 ?key= 가 맞는 요청만 받는다."""
        from whatnext.app import WhatNextApp
        from whatnext.store import Store
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        app = WhatNextApp(Store(tmp / "st"), check_service=None)
        httpd = app.serve("127.0.0.1", 0, access_key="team-key")
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        base = f"http://127.0.0.1:{httpd.server_address[1]}"

        def status(path, headers=None, method="GET"):
            req = urllib.request.Request(base + path, method=method, headers=headers or {}, data=b"{}" if method == "POST" else None)
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, json.loads(r.read() or b"null")
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read() or b"null")
        self.assertEqual(status("/api/skills")[0], 401)
        st, body = status("/api/skills", {"X-Access-Key": "wrong"})
        self.assertEqual((st, body["code"]), (401, "ACCESS_KEY"))
        self.assertEqual(status("/api/skills", {"X-Access-Key": "team-key"})[0], 200)
        self.assertEqual(status("/api/skills?key=team-key")[0], 200)                        # 브라우저 미디어용
        self.assertEqual(status("/api/sessions", {"X-Access-Key": "x"}, "POST")[0], 401)      # POST도 막는다
        plain = app.serve("127.0.0.1", 0)                                                   # 키를 안 켜면 예전처럼
        threading.Thread(target=plain.serve_forever, daemon=True).start()
        self.addCleanup(plain.server_close)
        self.addCleanup(plain.shutdown)
        with urllib.request.urlopen(f"http://127.0.0.1:{plain.server_address[1]}/api/skills", timeout=10) as r:
            self.assertEqual(r.status, 200)

    def test_retry_failed_job(self):
        from whatnext.app import WhatNextApp
        from whatnext.performer_api import ApiError
        from whatnext.store import Store
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        store = Store(tmp / "st")

        class Boom:
            def run(self, *a, **k):
                raise RuntimeError("영상 없음")
        app = WhatNextApp(store, check_service=None, pipeline_factory=Boom)
        job = app.start_job(tmp / "v.mp4", "newjob_01", "새 작업")
        for _ in range(50):
            if store.job(job["job_id"])["status"] == "failed":
                break
            time.sleep(0.05)
        self.assertEqual(store.job(job["job_id"])["status"], "failed")
        store.skill_path("newjob_01").mkdir(parents=True, exist_ok=True)          # 실패가 남긴 반쯤 만든 폴더도 다시 하기 허용
        again = app.retry_job(job["job_id"])
        self.assertEqual(again["payload"]["skill_id"], "newjob_01")
        self.assertNotEqual(again["job_id"], job["job_id"])
        with self.assertRaises(ApiError):
            app.retry_job(store.new_job("expert_video", {"skill_id": "x"})["job_id"])     # 실패가 아닌 job은 거절
