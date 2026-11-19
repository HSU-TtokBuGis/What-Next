"""HANDHELD_AUTO (실험): 서버 meta·로그 계약, motion calibration report, A/B/C 집계, JS 순수 로직 실행."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))
sys.path.insert(0, str(V2 / "tests"))
sys.path.insert(0, str(V2 / "scripts"))

from test_performer import CUP_IN, REF, image_bytes, make  # noqa: E402
from whatnext.gdino_detector import Detection  # noqa: E402
from whatnext.performer import ExperimentLog  # noqa: E402

import performer_ab_report as ab  # noqa: E402
import performer_motion_calib as calib  # noqa: E402

HANDHELD_META = {"check_mode": "HANDHELD_AUTO", "scene_version": 5, "trigger_reason": "scene_stable", "material_scene_version": 5,
                 "motion_class": "HANDHELD_OK", "motion_sample_version": 321, "frame_age_ms": 250, "best_frame": True}


class ServerContractTests(unittest.TestCase):
    def setUp(self):
        self.service, self.det, _ = make()
        self.sess = self.service.start_session("nespresso_coffee")
        self.det.scene = [Detection("coffee machine", 0.5, REF), Detection("cup", 0.8, CUP_IN)]

    def test_handheld_meta_echo_and_log(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.service.experiment_log = ExperimentLog(tmp)
        r = self.sess.request_check(image_bytes(), dict(HANDHELD_META, evil="x"))
        self.assertEqual(r["meta"]["material_scene_version"], 5)
        self.assertEqual(r["meta"]["best_frame"], True)
        self.assertNotIn("evil", r["meta"])
        self.assertEqual(r["status"], "COMPLETE")          # verifier 판정은 모드와 무관 (같은 경로)
        chk = json.loads((tmp / "events.jsonl").read_text(encoding="utf-8").splitlines()[0])
        for k in ("material_scene_version", "motion_class", "frame_age_ms", "best_frame"):
            self.assertEqual(chk[k], HANDHELD_META[k])
        self.assertFalse((tmp / "frames").exists())        # frame은 --save-check-frames일 때만

    def test_motion_events_accepted(self):
        n = self.service.record_events(self.sess.session_id, [
            {"type": "calibration_start", "label": "HANDHELD_IDLE"},
            {"type": "motion_sample", "classification": "HANDHELD_OK", "aligned_global_diff": 0.01, "calib_label": "HANDHELD_IDLE"},
            {"type": "calibration_end", "label": "HANDHELD_IDLE"}])
        self.assertEqual(n, {"recorded": 3})
        self.assertEqual(self.service.check_log[-2]["classification"], "HANDHELD_OK")


def ms(label, i, cell, cls, hgate, sgate, trig=False, moving=None, mode="HANDHELD_AUTO", cts=None):
    r = {"type": "motion_sample", "session_id": "s1", "calib_label": label, "t_ms": i * 250, "ts": i * 0.25, "mode": mode,
         "cell_max_eff": cell, "aligned_global_diff": cell / 4, "raw_global_diff": 0.03, "classification": cls,
         "handheld_gate_open": hgate, "strict_gate_open": sgate, "strict_state": "STABLE" if sgate else "MOVING", "check_triggered": trig}
    if moving is not None:
        r["truth_moving"] = moving
    if cts is not None:
        r["client_ts"] = cts
    return r


class CalibrationReportTests(unittest.TestCase):
    def test_separable_distributions(self):
        recs = [{"type": "calibration_start", "label": "HANDHELD_IDLE", "session_id": "s1"}]
        recs += [ms(None, i, 0.02 + 0.001 * (i % 10), "HANDHELD_OK", i >= 3, i % 4 == 0) for i in range(40)]
        recs += [{"type": "calibration_end", "label": "HANDHELD_IDLE", "session_id": "s1"}]
        recs += [ms("MANIPULATION", i, 0.08 + 0.002 * (i % 10), "MANIPULATION", False, False, moving=True) for i in range(30)]
        recs += [ms("MANIPULATION", i, 0.02, "HANDHELD_OK", True, False, moving=False) for i in range(10)]   # 손이 잠깐 멈춤
        rep = calib.report(recs)
        self.assertEqual(rep["n_samples"]["HANDHELD_IDLE"], 40)                           # calibration 구간 배정
        self.assertEqual(rep["separation"]["cell_max_eff"]["auc"], 1.0)
        self.assertTrue(rep["separation"]["cell_max_eff"]["idle_P95_below_manip_P25"])
        self.assertEqual(rep["verdict"]["separability"], "SEPARABLE")
        km = rep["key_metrics"]
        self.assertEqual(km["handheld_blocking_rate"], {"STRICT_AUTO": 0.75, "HANDHELD_AUTO": 0.075})
        self.assertEqual(km["gate_open_while_manipulating"]["HANDHELD_AUTO"], 0.0)       # truth_moving sample만
        self.assertEqual(km["manipulation_check_rate"], 0.0)

    def test_not_separable_verdict(self):
        recs = [ms("HANDHELD_IDLE", i, 0.05 + 0.001 * (i % 7), "HANDHELD_OK", True, False) for i in range(30)]
        recs += [ms("MANIPULATION", i, 0.05 + 0.001 * ((i + 3) % 7), "HANDHELD_OK", True, False) for i in range(30)]
        rep = calib.report(recs)
        self.assertEqual(rep["verdict"]["separability"], "NOT_SEPARABLE")               # → 튜닝 중단 근거

    def test_auc(self):
        self.assertEqual(calib.auc([1, 2, 3], [4, 5]), 1.0)
        self.assertEqual(calib.auc([1, 2], [1, 2]), 0.5)


class AbcReportTests(unittest.TestCase):
    def test_three_modes_and_key_metrics(self):
        E = lambda t, **k: {"ts": t, "session_id": "s1", "step_id": "s01", "client_ts": int(t * 1000), **k}   # noqa: E731
        recs = [
            E(0, type="trial_start", label="handheld_idle", check_mode="HANDHELD_AUTO"),
            *[ms(None, i, 0.02, "HANDHELD_OK", i >= 2, False, cts=100 + i * 250) for i in range(8)],
            E(1.0, type="check", check_mode="HANDHELD_AUTO", result="COMPLETE", latency_ms=800),
            E(1.1, type="check_outcome", outcome="APPLIED", result="COMPLETE", monitor_phase="CANDIDATE_COMPLETE", check_mode="HANDHELD_AUTO"),
            E(1.6, type="check", check_mode="HANDHELD_AUTO", result="COMPLETE", latency_ms=700),
            E(1.7, type="check_outcome", outcome="APPLIED", result="COMPLETE", monitor_phase="COMPLETE_STABLE", check_mode="HANDHELD_AUTO"),
            E(2.2, type="trial_end", label="handheld_idle"),
            E(3, type="trial_start", label="manipulation", check_mode="HANDHELD_AUTO"),
            *[ms(None, i, 0.09, "MANIPULATION", False, False, trig=(i == 5), cts=3100 + i * 250) for i in range(8)],
            E(5.2, type="trial_end", label="manipulation"),
            E(6, type="trial_start", label="handheld_idle", check_mode="STRICT_AUTO"),
            *[ms(None, i, 0.02, "HANDHELD_OK", True, i == 7, mode="STRICT_AUTO", cts=6100 + i * 250) for i in range(8)],
            E(8.2, type="trial_end", label="handheld_idle"),
        ]
        ts = ab.trials(recs)
        self.assertEqual([t["label"] for t in ts], ["handheld_idle", "manipulation", "handheld_idle"])
        self.assertTrue(ts[0]["pass"])                                  # COMPLETE_STABLE만 PASS
        self.assertEqual(ts[0]["stable_complete_s"], 1.7)
        self.assertEqual(ts[0]["gate_closed_rate"], 0.25)
        self.assertEqual(ts[1]["check_trigger_rate"], 0.125)
        self.assertEqual(ts[2]["gate_closed_rate"], 0.875)               # STRICT는 strict gate로 계산
        s = ab.summarize_trials(ts)
        self.assertEqual(s["HANDHELD_AUTO/s01"]["handheld_blocking_rate"], 0.25)
        self.assertEqual(s["HANDHELD_AUTO/s01"]["manipulation_check_rate"], 0.125)
        self.assertEqual(s["STRICT_AUTO/s01"]["handheld_blocking_rate"], 0.875)
        self.assertEqual(s["HANDHELD_AUTO/s01"]["false_complete"], 0)


class JsHandheldTests(unittest.TestCase):
    def test_node_handheld_logic(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node 없음")
        r = subprocess.run([node, "--test", str(V2 / "tests/js/handheld_motion.test.js")], capture_output=True, text=True,
                           encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])

    def test_no_domain_strings_in_motion_core(self):
        src = (V2 / "whatnext/static/motion_estimator.js").read_text(encoding="utf-8").lower()
        for w in ("cup", "coffee", "nespresso", "capsule", "s01", "s04"):
            self.assertNotIn(w, src)


if __name__ == "__main__":
    unittest.main()
