"""Performer E2E 통합 (Approved Skill → Step → Visual Check → Router → verifier → UI 결과) — detector·choice model만 fake.

verifier(SpatialRelation, FocusAreaChoice), registry, router, spec, Approved Skill 파일은 실제 prototype 그대로 쓴다.
"""

import base64
import io
import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

V2 = Path(__file__).resolve().parents[1]
AI = V2.parent
sys.path.insert(0, str(V2))

from whatnext.benchmark import VerifierUnavailable  # noqa: E402
from whatnext.gdino_detector import Detection  # noqa: E402
from whatnext.performer import (CHECK_AVAILABLE, MANUAL_ONLY, ApprovedSkill, PerformerService, SkillError,  # noqa: E402
                                   _frame_loader)
from whatnext.performer_api import serve  # noqa: E402
from whatnext.verifiers.router import SpecRegistry, StepCheckService, UnknownSpecError  # noqa: E402

SKILL_FILE = V2 / "data/skills/nespresso_coffee.prototype.json"
REF = (100, 100, 500, 900)                       # 600x1000 이미지 안의 reference box
CUP_IN = (192, 860, 432, 1060)                   # s01 zone 안 (dx 0.03, dtop −0.1, wr 0.6)


def image_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (600, 1000), "gray").save(buf, format="JPEG")
    return buf.getvalue()


class FakeDetector:
    def __init__(self):
        self.scene, self.calls = [], []

    def detect(self, image, labels):
        self.calls.append(tuple(labels))
        if isinstance(self.scene, Exception):
            raise self.scene
        return [d for d in self.scene if d.label in labels], 1.0


class FakeChoice:
    def __init__(self):
        self.pick, self.calls, self.raise_exc = "complete", 0, None

    def decide(self, image, state, instructions, criteria):
        self.calls += 1
        if self.raise_exc:
            raise self.raise_exc
        probs = {c: (0.95 if c == self.pick else 0.05 / (len(criteria) - 1)) for c in criteria}
        return {"choice": self.pick, "probabilities": probs, "confidence": probs[self.pick]}


def make(choice=True):
    skill = ApprovedSkill.load(SKILL_FILE)
    det, model = FakeDetector(), FakeChoice()
    def open_rgb(src, max_edge):
        with Image.open(src) as im:
            return im.convert("RGB")
    loader = _frame_loader(open_rgb)
    svc = StepCheckService(skill.registry, det, image_loader=loader, choice_models={"d1": model} if choice else {})
    return PerformerService({skill.skill_id: skill}, svc), det, model


def goto(sess, step_id):
    while sess.current_step.step_id != step_id:
        sess.next()


class SkillTests(unittest.TestCase):
    def test_approved_skill_loading_and_availability(self):
        skill = ApprovedSkill.load(SKILL_FILE)
        self.assertEqual((skill.skill_id, len(skill.steps)), ("nespresso_coffee", 12))
        avail = {s.step_id: s.check_availability for s in skill.steps}
        self.assertEqual({k for k, v in avail.items() if v == CHECK_AVAILABLE}, {"s01", "s04"})
        self.assertEqual(avail["s06"], MANUAL_ONLY)
        s04 = skill.steps[3].to_dict()
        for k in ("step_id", "order", "title", "instruction", "cautions", "expert_tip", "visual_target",
                  "completion_criteria", "visual_check"):
            self.assertIn(k, s04)
        self.assertEqual(s04["visual_check"]["verification_spec_id"], "nespresso_coffee.s04.focus_area_choice.v1")

    def test_visual_target_independent_of_check(self):
        s06 = ApprovedSkill.load(SKILL_FILE).steps[5]
        self.assertEqual(s06.step_id, "s06")
        self.assertFalse(s06.check_available)
        self.assertTrue(s06.visual_target and s06.visual_target["name"])     # Target 있음 ≠ Check 있음
        self.assertTrue(s06.cautions)

    def test_wrong_spec_ids_rejected(self):
        d = json.loads(SKILL_FILE.read_text(encoding="utf-8"))
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        for steps, exc in (({"s01": {"verification_spec_id": "nope.v1"}}, UnknownSpecError),
                           ({"s02": {"verification_spec_id": "nespresso_coffee.s01.prototype.v1"}}, SkillError),
                           ({"s99": {"verification_spec_id": None}}, SkillError)):
            (tmp / "k.json").write_text(json.dumps({**d, "steps": steps}), encoding="utf-8")
            with self.assertRaises(exc):
                ApprovedSkill.load(tmp / "k.json")


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.service, self.det, self.model = make()
        self.sess = self.service.start_session("nespresso_coffee")

    def test_s01_routing_complete_incomplete_unknown(self):
        self.assertEqual(self.sess.current_step.step_id, "s01")
        for scene, want in (([Detection("coffee machine", 0.5, REF), Detection("cup", 0.8, CUP_IN)], "COMPLETE"),
                            ([Detection("coffee machine", 0.5, REF)], "INCOMPLETE"),
                            ([Detection("cup", 0.8, CUP_IN)], "UNKNOWN")):
            self.det.scene = scene
            r = self.sess.request_check(image_bytes())
            self.assertEqual((r["status"], r["result"], r["verifier_type"], r["auto_advance"], r["check_available"]),
                             (want, want, "spatial_relation", False, True))
            self.assertEqual(r["ui"]["state"], want)
            self.assertEqual(self.sess.current_step_index, 0)
        self.assertEqual(self.det.calls[-1], ("coffee machine", "cup"))
        self.assertNotIn("box", json.dumps(r["evidence"]))        # bbox 등 내부 정보는 UI로 보내지 않는다

    def test_s04_routing_focus_choice(self):
        goto(self.sess, "s04")
        self.det.scene = [Detection("coffee machine", 0.5, REF)]
        for pick, want in (("complete", "COMPLETE"), ("in_progress", "INCOMPLETE"), ("not_visible", "UNKNOWN")):
            self.model.pick = pick
            r = self.sess.request_check(image_bytes())
            self.assertEqual((r["status"], r["verifier_type"], r["auto_advance"]), (want, "focus_area_choice", False))
            self.assertEqual(r["evidence"]["choice"], pick)
            self.assertTrue(r["reason"])
        self.assertEqual(self.det.calls[-1], ("coffee machine",))
        self.assertEqual(self.sess.current_step.step_id, "s04")

    def test_s06_manual_path_does_not_call_verifier(self):
        goto(self.sess, "s06")
        n_det, n_model = len(self.det.calls), self.model.calls
        r = self.sess.request_check(image_bytes())
        self.assertEqual((r["status"], r["result"], r["check_available"], r["auto_advance"]), ("MANUAL", None, False, False))
        self.assertEqual((len(self.det.calls), self.model.calls), (n_det, n_model))
        self.assertTrue(self.sess.view()["manual_notice"])
        v = self.sess.next()                                                  # 사용자가 직접 다음
        self.assertEqual((v["step"]["step_id"], v["moved"]), ("s07", True))

    def test_navigation_only_by_user(self):
        self.det.scene = [Detection("coffee machine", 0.5, REF), Detection("cup", 0.8, CUP_IN)]
        r = self.sess.request_check(image_bytes())
        self.assertEqual((r["status"], self.sess.current_step_index), ("COMPLETE", 0))   # COMPLETE여도 이동 없음
        self.assertIsNone(self.sess.next()["notice"])
        self.assertIsNone(self.sess.last_check_result)                                    # Step 이동 시 결과 초기화
        self.assertEqual(self.sess.previous()["step"]["step_id"], "s01")
        self.det.scene = [Detection("coffee machine", 0.5, REF)]
        self.sess.request_check(image_bytes())
        v = self.sess.next()                                                              # INCOMPLETE여도 사용자는 이동 가능
        self.assertEqual((v["step"]["step_id"], bool(v["notice"])), ("s02", True))
        self.assertFalse(self.sess.previous()["notice"])
        self.assertFalse(self.sess.previous()["moved"])                                   # 첫 Step에서 더 뒤로 없음

    def test_errors_become_check_error_never_complete(self):
        self.det.scene = RuntimeError("detector crashed")
        r = self.sess.request_check(image_bytes())
        self.assertEqual((r["status"], r["result"], r["auto_advance"]), ("CHECK_ERROR", None, False))
        self.assertIn("RuntimeError", r["error"])
        goto(self.sess, "s04")
        self.det.scene = [Detection("coffee machine", 0.5, REF)]
        for exc, reason in ((VerifierUnavailable("down"), "연결"), (TimeoutError("slow"), "시간"),
                            (ValueError("malformed"), "오류")):
            self.model.raise_exc = exc
            r = self.sess.request_check(image_bytes())
            self.assertEqual(r["status"], "CHECK_ERROR")
            self.assertIn(reason, r["reason"])
        self.assertEqual(self.sess.current_step.step_id, "s04")

    def test_missing_choice_model_is_check_error(self):
        service, det, _ = make(choice=False)
        sess = service.start_session("nespresso_coffee")
        goto(sess, "s04")
        det.scene = [Detection("coffee machine", 0.5, REF)]
        r = sess.request_check(image_bytes())
        self.assertEqual(r["status"], "CHECK_ERROR")
        self.assertIn("choice model", r["error"])

    def test_unexpected_label_is_check_error(self):
        class Weird:
            def request_check(self, *a, **k):
                from whatnext.verifiers.router import CheckResult
                return CheckResult("nespresso_coffee", "s01", "spatial_relation", "MISTAKE_EVIDENCE", "x", {})
        skill = ApprovedSkill.load(SKILL_FILE)
        sess = PerformerService({skill.skill_id: skill}, Weird()).start_session(skill.skill_id)
        self.assertEqual(sess.request_check(b"").get("status"), "CHECK_ERROR")


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service, cls.det, cls.model = make()
        cls.httpd = serve(cls.service, "127.0.0.1", 0)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def call(self, method, path, body=None):
        req = urllib.request.Request(self.base + path, method=method, headers={"Content-Type": "application/json"},
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    @unittest.skipUnless((AI / "server/data/benchmark/static_spatial_v1/images/s01_complete_01.jpg").is_file(), "전수자 원본 영상·평가 사진(ai/test, 평가 이미지)은 git에 없음 — AI 담당 PC에서만 실행")
    def test_flow_over_http(self):
        st, skills = self.call("GET", "/api/skills")
        self.assertEqual((st, skills[0]["skill_id"]), (200, "nespresso_coffee"))
        st, step = self.call("GET", "/api/skills/nespresso_coffee/steps/s06")
        self.assertEqual((st, step["visual_check"]["availability"]), (200, MANUAL_ONLY))
        st, v = self.call("POST", "/api/sessions", {"skill_id": "nespresso_coffee"})
        sid = v["session_id"]
        self.det.scene = [Detection("coffee machine", 0.5, REF), Detection("cup", 0.8, CUP_IN)]
        st, r = self.call("POST", f"/api/sessions/{sid}/check", {"image_base64": base64.b64encode(image_bytes()).decode()})
        self.assertEqual((st, r["status"], r["auto_advance"], r["contract"]), (200, "COMPLETE", False, "step_check_result/1"))
        st, r = self.call("POST", f"/api/sessions/{sid}/check",
                          {"demo_image": "server/data/benchmark/static_spatial_v1/images/s01_complete_01.jpg"})
        self.assertEqual((st, r["status"]), (200, "COMPLETE"))
        self.assertEqual(self.call("GET", f"/api/sessions/{sid}")[1]["step_index"], 0)
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/next")[1]["step"]["step_id"], "s02")
        st, r = self.call("POST", f"/api/sessions/{sid}/check", {"image_base64": base64.b64encode(image_bytes()).decode()})
        self.assertEqual(r["status"], "MANUAL")

    def test_bad_requests(self):
        _, v = self.call("POST", "/api/sessions", {"skill_id": "nespresso_coffee"})
        sid = v["session_id"]
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/check", {"demo_image": "v1/README.md"})[0], 400)
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/check", {"demo_image": "../../secret.jpg"})[0], 400)
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/check", {})[0], 400)
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/check", {"image_base64": "@@@"})[0], 400)
        self.assertEqual(self.call("GET", "/api/sessions/zzz")[0], 404)
        self.assertEqual(self.call("POST", "/api/sessions", {"skill_id": "nope"})[0], 404)
        self.assertEqual(self.call("GET", "/api/nothing")[0], 404)
        with urllib.request.urlopen(self.base + "/", timeout=10) as r:
            self.assertIn("text/html", r.headers["Content-Type"])


class LiveCameraUxTests(unittest.TestCase):
    """Live Camera UI 개편에 필요한 서버 state contract (manual 확인, reset, 정적 자원)."""

    def setUp(self):
        self.service, self.det, self.model = make()
        self.sess = self.service.start_session("nespresso_coffee")

    def test_manual_confirm_is_not_ai_complete(self):
        goto(self.sess, "s06")
        n_det, n_model = len(self.det.calls), self.model.calls
        v = self.sess.manual_confirm()
        self.assertEqual((v["step_mode"], v["manual_confirmed"]), ("MANUAL", True))
        self.assertIsNone(v["last_check_result"])                              # check result 위조 없음
        self.assertEqual((len(self.det.calls), self.model.calls), (n_det, n_model))
        left = self.sess.next()
        self.assertIsNone(left["notice"])                                       # manual Step 이동은 경고 없음
        self.assertEqual((left["left_step"]["step_mode"], left["left_step"]["manual_confirmed"]), ("MANUAL", True))
        self.assertFalse(left["manual_confirmed"])                              # 새 Step에서 reset
        self.sess.previous()
        self.assertFalse(self.sess.view()["manual_confirmed"])

    def test_manual_confirm_rejected_on_auto_step_and_reset_on_move(self):
        self.assertEqual(self.sess.view()["step_mode"], "AUTO_CHECK")
        with self.assertRaises(ValueError):
            self.sess.manual_confirm()
        self.det.scene = [Detection("coffee machine", 0.5, REF), Detection("cup", 0.8, CUP_IN)]
        self.sess.request_check(image_bytes())
        self.sess.next()
        self.sess.previous()
        self.assertIsNone(self.sess.view()["last_check_result"])               # Step 이동 시 결과 reset
        v = self.sess.next()
        self.assertIsNotNone(v["notice"])                                       # 자동 확인 Step 미확인 이동 안내(기존 contract)

    def test_manual_unconfirmed_next_has_no_server_warning(self):
        goto(self.sess, "s02")
        self.assertIsNone(self.sess.next()["notice"])

    @unittest.skipUnless((Path(__file__).resolve().parents[1] / "data/skills/reference_frames/nespresso_coffee/s01.jpg").is_file(), "시연 레슨의 실제 사진(reference_frames)은 git에 없음 — AI 담당 PC에서만 실행")
    def test_reference_image_hook(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "s04.jpg").write_bytes(image_bytes())
        d = json.loads(SKILL_FILE.read_text(encoding="utf-8"))
        (tmp / "k.json").write_text(json.dumps({**d, "reference_dir": str(tmp)}), encoding="utf-8")
        skill = ApprovedSkill.load(tmp / "k.json")
        urls = {s.step_id: s.to_dict()["reference_image_url"] for s in skill.steps}
        self.assertEqual(urls["s04"], "/api/skills/nespresso_coffee/steps/s04/reference.jpg")
        self.assertIsNone(urls["s01"])                                          # 없으면 영역 숨김
        # 전수자 시점 '시작 전' 장면 (PiP 각도 맞추기): sNN_before.jpg가 있을 때만
        (tmp / "s04_before.jpg").write_bytes(image_bytes())
        skill = ApprovedSkill.load(tmp / "k.json")
        before = {s.step_id: s.to_dict()["reference_before_url"] for s in skill.steps}
        self.assertEqual(before["s04"], "/api/skills/nespresso_coffee/steps/s04/before.jpg")
        self.assertIsNone(before["s01"])
        # 실제 skill: 12 Step 모두 전수자 완료 장면(ffmpeg 추출)을 가진다
        self.assertTrue(all(u for u in (s.to_dict()["reference_image_url"] for s in ApprovedSkill.load(SKILL_FILE).steps)))


class LiveCameraApiTests(ApiTests):
    @unittest.skipUnless((Path(__file__).resolve().parents[1] / "data/skills/reference_frames/nespresso_coffee/s01.jpg").is_file(), "시연 레슨의 실제 사진(reference_frames)은 git에 없음 — AI 담당 PC에서만 실행")
    def test_manual_confirm_and_static(self):
        _, v = self.call("POST", "/api/sessions", {"skill_id": "nespresso_coffee"})
        sid = v["session_id"]
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/manual_confirm")[0], 400)     # s01 = 자동 확인 Step
        self.call("POST", f"/api/sessions/{sid}/next")
        st, v = self.call("POST", f"/api/sessions/{sid}/manual_confirm")
        self.assertEqual((st, v["manual_confirmed"], v["last_check_result"]), (200, True, None))
        with urllib.request.urlopen(self.base + "/static/performer_ui.js", timeout=10) as r:
            self.assertIn("javascript", r.headers["Content-Type"])
            self.assertIn(b"CAMERA_PERMISSION_DENIED", r.read())
        with urllib.request.urlopen(self.base + "/", timeout=10) as r:
            html = r.read().decode("utf-8")
        for needle in ("playsinline", "getUserMedia", "object-fit:contain", "safe-area-inset-bottom", "100dvh",
                       "image_base64", "manual_confirm"):
            self.assertIn(needle, html + (STATIC_JS := (V2 / "whatnext/static/performer_ui.js").read_text(encoding="utf-8")))
        self.assertEqual(self.call("GET", "/static/../performer.py")[0], 404)
        with urllib.request.urlopen(self.base + "/api/skills/nespresso_coffee/steps/s04/reference.jpg", timeout=10) as r:
            self.assertEqual((r.status, r.read(3)), (200, bytes([0xFF, 0xD8, 0xFF])))           # JPEG
        self.assertEqual(self.call("GET", "/api/skills/nespresso_coffee/steps/s99/reference.jpg")[0], 404)
        self.assertEqual(self.call("GET", "/api/skills/nespresso_coffee/steps/s04/before.jpg")[0], 404)   # 시작 전 장면 없음 → 404, PiP는 완료 장면만


class JsLogicTests(unittest.TestCase):
    def test_node_ui_logic(self):
        import shutil as sh
        import subprocess
        node = sh.which("node")
        if not node:
            self.skipTest("node 없음 — server/tests/js 는 수동 실행")
        r = subprocess.run([node, "--test", str(V2 / "tests/js/performer_ui.test.js")], capture_output=True, text=True,
                           encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
