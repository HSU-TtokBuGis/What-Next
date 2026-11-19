"""guidance/1 (플랫폼 독립 시각 안내) + view 순서 보호 + stale Step + 실험 로그 + inference 중 navigation."""

import base64
import io
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))
sys.path.insert(0, str(V2 / "tests"))

from test_performer import CUP_IN, REF, SKILL_FILE, FakeChoice, FakeDetector, goto, image_bytes, make  # noqa: E402
from whatnext.gdino_detector import Detection  # noqa: E402
from whatnext.guidance import build_guidance, compose_message  # noqa: E402
from whatnext.performer import ApprovedSkill, ExperimentLog, PerformerService, StaleStepError  # noqa: E402
from whatnext.performer_api import serve  # noqa: E402
from whatnext.verifiers import VerificationSpec  # noqa: E402

SPECS = V2 / "data/verification_specs/nespresso_coffee/prototype"
S01 = VerificationSpec.load(SPECS / "s01.json")
S04 = VerificationSpec.load(SPECS / "s04.json")
ZI = S01.reference_features["zone_inner"]
W, H = 600, 2000          # REF 아래로 target이 벗어나는 경우도 이미지 안에 들어오게


def spatial_ev(target_feats=None, target_box=None, rule="target_outside_zone", ref=True, score=0.8):
    ev = {"image_size": [W, H], "rule": rule, "reference": {"label": "R", "score": 0.5, "box": list(REF)} if ref else None,
          "targets": []}
    if target_box:
        ev["targets"] = [{"label": "T", "score": score, "box": list(target_box), "features": target_feats}]
        if rule in ("target_in_zone", "target_near_zone_or_low_confidence"):
            ev["selected"] = ev["targets"][0]
    return ev


def in01(region):
    return all(0.0 <= region[k] <= 1.0 for k in ("x", "y", "width", "height")) and region["x"] + region["width"] <= 1.0001 \
        and region["y"] + region["height"] <= 1.0001


CFR = S01.reference_features["complete_feature_range"]


class SpatialGuidanceTests(unittest.TestCase):
    """Target-Only: 사용자 guidance는 reference 기준 승인 영역만. 움직이는 target bbox·화살표·방향은 없다."""

    def expected_region(self):
        rw, rcx, rb = REF[2] - REF[0], (REF[0] + REF[2]) / 2, REF[3]
        w_rep = (CFR["wr"][0] + CFR["wr"][1]) / 2 * rw
        return ((rcx + CFR["dx"][0] * rw - w_rep / 2) / W, (rb + CFR["dtop"][0] * rw) / H,
                (CFR["dx"][1] - CFR["dx"][0]) * rw / W + w_rep / W, ((CFR["dtop"][1] - CFR["dtop"][0]) * rw + w_rep) / H)

    def test_target_region_from_reference_only(self):
        g = build_guidance(S01, spatial_ev(), "INCOMPLETE")
        self.assertEqual((g["version"], g["coordinate_space"], g["kind"], g["policy"]),
                         ("guidance/1", "IMAGE_NORMALIZED", "SPATIAL_TARGET", "TARGET_ONLY"))
        t = g["target_region"]
        x, y, w, h = self.expected_region()
        self.assertAlmostEqual(t["x"], x, places=3); self.assertAlmostEqual(t["y"], y, places=3)
        self.assertAlmostEqual(t["width"], w, places=3); self.assertAlmostEqual(t["height"], h, places=3)
        self.assertTrue(in01(t))
        self.assertEqual((t["basis"]["source"], t["basis"]["uses_target_detection"]), ("REFERENCE_RELATIVE", False))
        self.assertEqual((g["hint"], g["detected_region"], g["correction"], g["arrow"]), ("PLACE_TARGET_IN_REGION", None, None, None))

    def test_target_region_does_not_move_with_detected_object(self):
        """같은 reference면 컵이 어디서 어떻게 검출되든(없어도) target 영역은 같다."""
        rw = REF[2] - REF[0]
        mid = {k: (v[0] + v[1]) / 2 for k, v in ZI.items()}
        base = build_guidance(S01, spatial_ev(), "INCOMPLETE")["target_region"]
        for f, rule, st in (({**mid, "dx": ZI["dx"][0] - 0.2}, "target_outside_zone", "INCOMPLETE"),
                            (mid, "target_in_zone", "COMPLETE"), ({**mid, "wr": ZI["wr"][1] + 0.3}, "target_outside_zone", "INCOMPLETE")):
            cx = (REF[0] + REF[2]) / 2 + f["dx"] * rw
            w = f["wr"] * rw
            top = REF[3] + f["dtop"] * rw
            g = build_guidance(S01, spatial_ev(f, (cx - w / 2, top, cx + w / 2, top + w * 1.7), rule=rule), st)
            self.assertEqual({k: g["target_region"][k] for k in ("x", "y", "width", "height")},
                             {k: base[k] for k in ("x", "y", "width", "height")})
            self.assertEqual((g["detected_region"], g["arrow"], g["correction"]), (None, None, None))

    def test_highest_score_fallback_not_used_for_guidance(self):
        """컵이 없고 다른 물체가 'cup' 후보로 zone 밖에서 검출됨 (실제 iPhone False Guidance 상황)."""
        rw = REF[2] - REF[0]
        f = {"dx": 0.55, "dtop": -0.8, "wr": 0.6}                        # 캡슐 그릇 등 엉뚱한 위치의 고득점 후보
        cx, top, w = (REF[0] + REF[2]) / 2 + f["dx"] * rw, REF[3] + f["dtop"] * rw, f["wr"] * rw
        ev = spatial_ev(f, (cx - w / 2, top, cx + w / 2, top + w), rule="target_outside_zone", score=0.54)
        g = build_guidance(S01, ev, "INCOMPLETE")
        self.assertIsNone(g["detected_region"]); self.assertIsNone(g["arrow"]); self.assertIsNone(g["correction"])
        self.assertIsNotNone(g["target_region"])                          # 목표 위치는 계속 표시
        self.assertEqual(compose_message(g, "컵"), "컵을 표시된 영역에 놓아 주세요.")
        self.assertNotIn("debug", g)
        d = build_guidance(S01, ev, "INCOMPLETE", debug=True)["debug"]    # debug에서만: 근거가 '최고 score 후보'임을 명시
        self.assertIsNone(d["selected_target"])
        self.assertEqual(d["legacy_direction"]["basis"], "highest_score_candidate_UNSAFE")
        self.assertEqual(len(d["candidates"]), 1)

    def test_debug_legacy_direction_only_in_debug(self):
        rw = REF[2] - REF[0]
        mid = {k: (v[0] + v[1]) / 2 for k, v in ZI.items()}
        cases = [({**mid, "dx": ZI["dx"][0] - 0.2}, ("RIGHT", None)), ({**mid, "dx": ZI["dx"][1] + 0.2}, ("LEFT", None)),
                 ({**mid, "dtop": ZI["dtop"][0] - 0.2}, (None, "DOWN")), ({**mid, "dtop": ZI["dtop"][1] + 0.2}, (None, "UP"))]
        for f, want in cases:
            cx = (REF[0] + REF[2]) / 2 + f["dx"] * rw
            w = f["wr"] * rw
            top = REF[3] + f["dtop"] * rw
            g = build_guidance(S01, spatial_ev(f, (cx - w / 2, top, cx + w / 2, top + w)), "INCOMPLETE", debug=True)
            self.assertEqual((g["correction"], g["arrow"], g["hint"]), (None, None, "PLACE_TARGET_IN_REGION"))
            ld = g["debug"]["legacy_direction"]
            self.assertEqual((ld["horizontal"], ld["vertical"]), want, f)

    def test_complete_unknown_and_reference_missing(self):
        mid = {k: (v[0] + v[1]) / 2 for k, v in ZI.items()}
        g = build_guidance(S01, spatial_ev(mid, CUP_IN, rule="target_in_zone"), "COMPLETE", debug=True)
        self.assertEqual((g["hint"], g["detected_region"], g["arrow"]), ("TARGET_IN_PLACE", None, None))
        self.assertIsNotNone(g["debug"]["selected_target"])               # verifier가 zone 안에서 고른 target은 debug에 표시
        g = build_guidance(S01, spatial_ev(mid, CUP_IN, rule="target_near_zone_or_low_confidence", score=0.35), "UNKNOWN")
        self.assertEqual((g["hint"], g["detected_region"]), ("CHECK_TARGET_REGION", None))
        g = build_guidance(S01, spatial_ev(ref=False), "UNKNOWN")
        self.assertEqual((g["hint"], g["target_region"], g["detected_region"]), ("SHOW_REFERENCE", None, None))

    def test_messages_have_no_direction_or_numbers(self):
        for hint in ("TARGET_IN_PLACE", "PLACE_TARGET_IN_REGION", "CHECK_TARGET_REGION", "SHOW_REFERENCE", "SHOW_FOCUS_AREA",
                     "FOCUS_AREA_OK", "LOOK_AT_TARGET", "SEMANTIC_TARGET"):
            m = compose_message({"hint": hint}, "부품")
            self.assertTrue(m)
            self.assertNotRegex(m, r"\d|왼쪽|오른쪽|위로|아래로")
        self.assertIsNone(compose_message({"hint": "MOVE_TARGET"}, "컵"))       # 방향 hint는 더 이상 없다

    def test_generic_reuse_other_object(self):
        d = json.loads((SPECS / "s01.json").read_text(encoding="utf-8"))
        d.update(spec_id="t.cable", procedure_id="p", step_id="x", target_object={**d["target_object"], "label": "cable"},
                 reference_object={**d["reference_object"], "label": "port"}, detection_groups={"base": ["port", "cable"]})
        spec = VerificationSpec.from_dict(d)
        g = build_guidance(spec, spatial_ev(), "INCOMPLETE")
        self.assertEqual((g["kind"], g["target_region"]["basis"]["reference_object"]), ("SPATIAL_TARGET", "port"))
        self.assertIn("케이블", compose_message(g, "케이블"))


class FocusGuidanceTests(unittest.TestCase):
    def test_focus_region_and_no_direction(self):
        ev = {"image_size": [1536, 2048], "rule": "incomplete_choice", "focus_area_clipped_px": [300.0, 500.0, 1200.0, 1400.0],
              "detected_objects": [{"label": "capsule", "score": 0.4, "box": [1, 2, 3, 4]}]}
        for status in ("COMPLETE", "INCOMPLETE", "UNKNOWN"):
            g = build_guidance(S04, ev, status)
            self.assertEqual(g["kind"], "FOCUS_AREA")
            f = g["focus_region"]
            self.assertAlmostEqual(f["x"], 300 / 1536, places=3)
            self.assertTrue(in01(f))
            self.assertEqual((g["detected_region"], g["correction"], g["arrow"], g["target_region"]), (None, None, None, None))
            self.assertEqual(f["basis"]["source"], "FOCUS_AREA")
        self.assertEqual(build_guidance(S04, {"image_size": [10, 10], "rule": "reference_not_confident"}, "UNKNOWN")["hint"],
                         "SHOW_REFERENCE")
        self.assertIsNone(build_guidance(S04, ev, "CHECK_ERROR"))


class SessionContractTests(unittest.TestCase):
    def setUp(self):
        self.service, self.det, self.model = make()
        self.sess = self.service.start_session("nespresso_coffee")

    def test_view_version_monotonic(self):
        v0 = self.sess.view()["view_version"]
        v1 = self.sess.next()["view_version"]
        v2 = self.sess.manual_confirm()["view_version"]
        v3 = self.sess.previous()["view_version"]
        self.assertTrue(v0 < v1 < v2 < v3)
        self.det.scene = [Detection("coffee machine", 0.5, REF), Detection("cup", 0.8, CUP_IN)]
        r = self.sess.request_check(image_bytes())
        self.assertGreater(r["view_version"], v3)
        self.assertFalse(self.sess.previous()["moved"])                      # 이동 없으면 version 그대로
        self.assertEqual(self.sess.view()["view_version"], r["view_version"])

    def test_auto_manual_auto_regression(self):
        seq = []
        seq.append(self.sess.view())
        seq.append(self.sess.next())
        seq.append(self.sess.manual_confirm())
        seq.append(self.sess.previous())
        self.assertEqual([(v["step"]["step_id"], v["step_mode"], v["step"]["visual_check"]["available"], v["manual_confirmed"]) for v in seq],
                         [("s01", "AUTO_CHECK", True, False), ("s02", "MANUAL", False, False),
                          ("s02", "MANUAL", False, True), ("s01", "AUTO_CHECK", True, False)])
        goto(self.sess, "s04")
        a = self.sess.next()
        b = self.sess.previous()
        self.assertEqual([(v["step"]["step_id"], v["step_mode"]) for v in (a, b)], [("s05", "MANUAL"), ("s04", "AUTO_CHECK")])

    def test_check_carries_guidance_and_meta_and_no_auto_advance(self):
        self.det.scene = [Detection("coffee machine", 0.5, REF), Detection("cup", 0.8, (20, 860, 260, 1060))]   # 왼쪽으로 벗어남
        r = self.sess.request_check(image_bytes(), {"check_mode": "AUTO_MONITOR", "scene_version": 7, "trigger_reason": "scene_stable",
                                                    "step_id": "s01", "junk": "x"})
        self.assertEqual((r["contract"], r["status"], r["auto_advance"]), ("step_check_result/1", "INCOMPLETE", False))
        self.assertEqual(r["meta"]["scene_version"], 7); self.assertNotIn("junk", r["meta"])
        g = r["guidance"]
        self.assertEqual((g["correction"], g["detected_region"], g["arrow"], g["hint"]), (None, None, None, "PLACE_TARGET_IN_REGION"))
        self.assertEqual(g["message"], "컵을 표시된 영역에 놓아 주세요.")
        self.assertNotIn("debug", g)
        r2 = self.sess.request_check(image_bytes(), {"debug": True})                # debug 요청일 때만 raw 검출·legacy 방향
        self.assertEqual(r2["guidance"]["debug"]["legacy_direction"]["horizontal"], "RIGHT")
        self.assertEqual(self.sess.current_step.step_id, "s01")
        goto(self.sess, "s04")
        self.det.scene = [Detection("coffee machine", 0.5, REF)]
        r = self.sess.request_check(image_bytes())
        self.assertEqual((r["guidance"]["kind"], r["guidance"]["correction"]), ("FOCUS_AREA", None))

    def test_stale_step_rejected(self):
        with self.assertRaises(StaleStepError):
            self.sess.request_check(image_bytes(), {"step_id": "s04"})            # frame은 다른 Step에서 찍힘
        class MovingCheck:                                                      # 분석 중 사용자가 Step 이동
            def __init__(s, sess): s.sess = sess
            def request_check(s, *a, **k):
                s.sess.next()
                from whatnext.verifiers.router import CheckResult
                return CheckResult("nespresso_coffee", "s01", "spatial_relation", "COMPLETE_EVIDENCE", "x", {})
        self.sess.check_service = MovingCheck(self.sess)
        with self.assertRaises(StaleStepError):
            self.sess.request_check(image_bytes())
        self.assertIsNone(self.sess.last_check_result)
        self.assertEqual(self.sess.current_step.step_id, "s02")
        stale = [e for e in self.service.check_log if e.get("server_stale")]
        self.assertEqual([e["server_stale"] for e in stale], ["server_step_mismatch", "server_step_changed"])

    def test_events_and_experiment_log(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        for save in (False, True):
            d = tmp / str(save)
            self.service.experiment_log = ExperimentLog(d, save_frames=save)
            self.det.scene = [Detection("coffee machine", 0.5, REF), Detection("cup", 0.8, CUP_IN)]
            r = self.sess.request_check(image_bytes(), {"check_mode": "AUTO_MONITOR", "scene_version": 3, "trigger_reason": "scene_stable"})
            self.service.record_events(self.sess.session_id, [{"type": "check_outcome", "check_id": r["check_id"], "outcome": "STALE"},
                                                               {"type": "trial_start", "label": "wrong_left"}])
            recs = [json.loads(x) for x in (d / "events.jsonl").read_text(encoding="utf-8").splitlines()]
            chk = recs[0]
            for k in ("ts", "session_id", "step_id", "check_mode", "scene_version", "trigger_reason", "result", "latency_ms",
                      "guidance_kind", "check_id"):
                self.assertIn(k, chk)
            self.assertEqual([r_["type"] for r_ in recs], ["check", "check_outcome", "trial_start"])
            self.assertEqual((d / "frames").exists(), save)                     # frame 저장은 명시적으로 켰을 때만
            self.assertEqual("frame_file" in chk, save)
        with self.assertRaises(ValueError):
            self.service.record_events(self.sess.session_id, [{"type": "rm -rf"}])


class ConcurrencyApiTests(unittest.TestCase):
    """inference(느린 check) 중에도 Step 이동은 즉시 처리되고, 그 check 결과는 409(stale)로 버려진다."""

    def test_navigation_not_blocked_by_inference(self):
        skill = ApprovedSkill.load(SKILL_FILE)
        gate = threading.Event()

        class SlowCheck:
            def request_check(self, *a, **k):
                gate.wait(5)
                from whatnext.verifiers.router import CheckResult
                return CheckResult("nespresso_coffee", "s01", "spatial_relation", "COMPLETE_EVIDENCE", "x", {})
        service = PerformerService({skill.skill_id: skill}, SlowCheck())
        httpd = serve(service, "127.0.0.1", 0)
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        def call(method, path, body=None):
            req = urllib.request.Request(base + path, method=method, headers={"Content-Type": "application/json"},
                                         data=json.dumps(body).encode() if body is not None else None)
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())
        _, v = call("POST", "/api/sessions", {"skill_id": "nespresso_coffee"})
        sid = v["session_id"]
        out = {}
        t = threading.Thread(target=lambda: out.update(check=call("POST", f"/api/sessions/{sid}/check",
                                                                  {"image_base64": base64.b64encode(image_bytes()).decode(),
                                                                   "meta": {"step_id": "s01"}})))
        t.start()
        time.sleep(0.2)
        t0 = time.perf_counter()
        st, nv = call("POST", f"/api/sessions/{sid}/next")
        self.assertLess(time.perf_counter() - t0, 1.0)                          # inference를 기다리지 않음
        self.assertEqual((st, nv["step"]["step_id"]), (200, "s02"))
        gate.set()
        t.join(5)
        self.assertEqual(out["check"][0], 409)
        self.assertTrue(out["check"][1]["stale"])
        st, ev = call("POST", f"/api/sessions/{sid}/events", {"events": [{"type": "user_action", "action": "next"}]})
        self.assertEqual((st, ev["recorded"]), (200, 1))
        self.assertEqual(call("POST", f"/api/sessions/{sid}/events", {"events": [{"type": "nope"}]})[0], 400)


class AbReportTests(unittest.TestCase):
    def test_trial_metrics(self):
        sys.path.insert(0, str(V2 / "scripts"))
        import performer_ab_report as ab
        E = lambda t, **k: {"ts": t, "session_id": "s1", "step_id": "s01", **k}   # noqa: E731
        recs = [
            E(0, type="trial_start", label="wrong_left", check_mode="AUTO_MONITOR"),
            E(1, type="check", check_mode="AUTO_MONITOR", result="COMPLETE", latency_ms=800),
            E(1.1, type="check_outcome", outcome="APPLIED", result="COMPLETE", monitor_phase="CANDIDATE_COMPLETE", check_mode="AUTO_MONITOR"),
            E(2, type="check", check_mode="AUTO_MONITOR", result="INCOMPLETE", latency_ms=900),
            E(2.1, type="check_outcome", outcome="APPLIED", result="INCOMPLETE", monitor_phase="INCOMPLETE",
              correction={"horizontal": "RIGHT", "vertical": None}, check_mode="AUTO_MONITOR"),
            E(3, type="trial_end", label="wrong_left"),
            E(4, type="trial_start", label="wrong_right", check_mode="AUTO_MONITOR"),
            E(5, type="check_outcome", outcome="APPLIED", result="COMPLETE", monitor_phase="CANDIDATE_COMPLETE"),   # 단일 COMPLETE ≠ PASS
            E(5.5, type="check_outcome", outcome="STALE", result="COMPLETE"),
            E(6, type="trial_end"),
            E(7, type="trial_start", label="absent", check_mode="MANUAL_TRIGGER"),
            E(8, type="check", check_mode="MANUAL_TRIGGER", result="COMPLETE", latency_ms=700),
            E(8.1, type="check_outcome", outcome="APPLIED", result="COMPLETE", check_mode="MANUAL_TRIGGER"),
            E(8.2, type="user_action", action="check_button", check_mode="MANUAL_TRIGGER"),
            E(9, type="trial_end"),
        ]
        ts = ab.trials(recs)
        self.assertEqual([(t["label"], t["pass"], t["false_complete"], t["direction_ok"]) for t in ts],
                         [("wrong_left", False, False, True), ("wrong_right", False, False, None), ("absent", True, True, None)])
        self.assertEqual(ts[1]["stale"], 1)
        s = ab.summarize_trials(ts)
        self.assertEqual(s["MANUAL_TRIGGER/s01"]["false_complete"], 1)
        pm = ab.per_mode(recs)
        self.assertEqual((pm["AUTO_MONITOR"]["checks"], pm["MANUAL_TRIGGER"]["button_interactions"]), (2, 1))


class JsLogicTests(unittest.TestCase):
    def test_node_auto_monitor_logic(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node 없음")
        r = subprocess.run([node, "--test", str(V2 / "tests/js/auto_monitor.test.js")], capture_output=True, text=True,
                           encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
