"""Evidence-level benchmark runner 검증 — mock verifier만 사용 (실제 모델/API 없음).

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

from whatnext.benchmark import (EVIDENCE_LABELS, EVIDENCE_REPORT_KEYS, AblationConfig,  # noqa: E402
                                   EvidenceResult, ImageSample, VerifierUnavailable, build_evidence_report,
                                   evidence_metrics, load_image_dataset, run_evidence_benchmark)
from whatnext.mock_verifiers import FakeClock, ScriptedEvidenceVerifier  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402

DATASET = V2 / "data/benchmark/static_spatial_v1/dataset.json"
PROC = load_procedure(V2 / "data/procedures/nespresso_coffee.v2.json")
C, I, A = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "AMBIGUOUS"

_orig = socket.socket.connect


def setUpModule():
    socket.socket.connect = lambda *a, **k: (_ for _ in ()).throw(ConnectionRefusedError("offline"))


def tearDownModule():
    socket.socket.connect = _orig


def load():
    return load_image_dataset(DATASET, check_images=False)


def ids(samples, step, label):
    return [s.sample_id for s in samples if s.step_id == step and s.ground_truth == label]


class DatasetTests(unittest.TestCase):
    def test_support_and_meta(self):
        samples, meta = load()
        self.assertEqual(meta["n_samples"], 29)
        self.assertEqual(meta["skipped_review"], [])
        self.assertEqual(meta["human_verified"], 29)  # 사람 검수 완료 dataset
        self.assertEqual(sum(s.ground_truth == C for s in samples), 13)
        self.assertEqual(sum(s.ground_truth == I for s in samples), 16)
        self.assertTrue(all(s.ground_truth in EVIDENCE_LABELS for s in samples))

    @unittest.skipUnless((DATASET.parent / "images").is_dir(), "benchmark 이미지 복사본 없음 (git 제외)")
    def test_images_exist(self):
        samples, _ = load_image_dataset(DATASET, check_images=True)
        self.assertEqual(len(samples), 29)


class MetricTests(unittest.TestCase):
    def setUp(self):
        self.samples, self.meta = load()

    def run_mock(self, **kw):
        return evidence_metrics(run_evidence_benchmark(ScriptedEvidenceVerifier("mock", **kw), PROC, self.samples))

    def test_oracle_all_correct(self):
        m = self.run_mock()
        self.assertEqual((m["total_samples"], m["answered"], m["accuracy"]), (29, 29, 1.0))
        self.assertEqual(m["supported_classes"], [C, I])
        for lb, n in ((C, 13), (I, 16)):
            self.assertEqual(m["per_class"][lb], {"supported": True, "support": n, "predicted_count": n,
                                                  "precision": 1.0, "recall": 1.0, "f1": 1.0})
        self.assertEqual(m["macro"], {"precision": 1.0, "recall": 1.0, "f1": 1.0})
        self.assertEqual((m["false_complete_count"], m["false_complete_rate"]), (0, 0.0))
        self.assertEqual(m["abstention_count"], 0)
        self.assertEqual(m["confusion_matrix"][C][C], 13)
        self.assertEqual(m["confusion_matrix"][I][I], 16)
        self.assertEqual(m["step_accuracy"]["s01"], {"n": 14, "correct": 14, "accuracy": 1.0})

    def test_flipped_complete_incomplete(self):
        c01, i01 = ids(self.samples, "s01", C)[:2], ids(self.samples, "s01", I)[:3]
        m = self.run_mock(answers={**{x: I for x in c01}, **{x: C for x in i01}})
        self.assertAlmostEqual(m["accuracy"], 24 / 29, places=4)
        pc, pi = m["per_class"][C], m["per_class"][I]
        self.assertAlmostEqual(pc["precision"], 11 / 14, places=4)   # TP 11, FP 3
        self.assertAlmostEqual(pc["recall"], 11 / 13, places=4)      # FN 2
        self.assertAlmostEqual(pc["f1"], 22 / 27, places=3)
        self.assertAlmostEqual(pi["precision"], 13 / 15, places=4)
        self.assertAlmostEqual(pi["recall"], 13 / 16, places=4)
        self.assertAlmostEqual(pi["f1"], 26 / 31, places=3)
        self.assertEqual(m["false_complete_count"], 3)
        self.assertAlmostEqual(m["false_complete_rate"], 3 / 16, places=4)
        self.assertEqual(m["confusion_matrix"][C][I], 2)
        self.assertEqual(m["confusion_matrix"][I][C], 3)
        self.assertEqual(m["step_accuracy"]["s01"]["correct"], 9)
        self.assertEqual(m["step_accuracy"]["s04"]["accuracy"], 1.0)
        self.assertEqual(m["step_accuracy"]["s06"]["accuracy"], 1.0)
        self.assertEqual(m["prediction_distribution"][C], 14)

    def test_ambiguous_is_wrong_and_unsupported(self):
        amb = ids(self.samples, "s04", C)[:2] + ids(self.samples, "s06", I)[:2]
        m = self.run_mock(answers={x: A for x in amb})
        self.assertAlmostEqual(m["accuracy"], 25 / 29, places=4)    # unsupported 예측 = 오답
        self.assertEqual(m["abstention_count"], 4)
        self.assertAlmostEqual(m["abstention_rate"], 4 / 29, places=4)
        self.assertEqual(m["per_class"][A], {"supported": False, "support": 0, "predicted_count": 4,
                                             "precision": None, "recall": None, "f1": None})
        self.assertEqual(m["supported_classes"], [C, I])            # macro는 C/I만
        self.assertAlmostEqual(m["per_class"][C]["recall"], 11 / 13, places=4)
        self.assertEqual(m["per_class"][C]["precision"], 1.0)
        self.assertAlmostEqual(m["macro"]["recall"], round((11 / 13 + 14 / 16) / 2, 4), places=4)
        self.assertEqual(m["confusion_matrix"][C][A], 2)            # support 0 label도 열로 보임
        self.assertEqual(m["confusion_matrix"][I][A], 2)
        self.assertEqual(m["false_complete_count"], 0)
        self.assertEqual(m["step_accuracy"]["s04"]["correct"], 7)
        self.assertEqual(m["step_accuracy"]["s06"]["correct"], 4)
        for lb in ("TARGET_NOT_VISIBLE", "MISTAKE_EVIDENCE"):
            self.assertIsNone(m["per_class"][lb]["recall"])

    def test_reliability_failures_excluded_from_accuracy(self):
        c = ids(self.samples, "s01", C)
        answers = {c[0]: TimeoutError("slow"), c[1]: VerifierUnavailable("model not loaded"),
                   c[2]: RuntimeError("boom"), ids(self.samples, "s04", C)[0]: "COMPLETE"}  # StepState 이름 = invalid
        m = self.run_mock(answers=answers)
        self.assertEqual(m["reliability"], {"timeout": 1, "error": 2, "unavailable": 1,
                                            "availability": round(25 / 29, 4)})
        self.assertEqual((m["total_samples"], m["answered"], m["accuracy"]), (29, 25, 1.0))
        self.assertEqual(m["per_class"][C]["support"], 9)
        self.assertEqual(m["latency_ms"]["n"], 25)

    def test_latency_stats_deterministic(self):
        clock = FakeClock()
        cost = {s.sample_id: 500 for s in self.samples}
        slow = [s.sample_id for s in self.samples][:4]
        cost.update({slow[0]: 1500, slow[1]: 1500, slow[2]: 1500, slow[3]: 2500})
        v = ScriptedEvidenceVerifier("timed", clock=clock, cost_ms=cost)
        lat = evidence_metrics(run_evidence_benchmark(v, PROC, self.samples, clock=clock))["latency_ms"]
        self.assertEqual(lat["mean"], round(19500 / 29, 1))
        self.assertEqual((lat["p50"], lat["p90"], lat["max"]), (500.0, 1500.0, 2500.0))
        self.assertEqual((lat["within_1s_count"], lat["within_2s_count"]), (25, 28))
        self.assertAlmostEqual(lat["within_2s_rate"], 28 / 29, places=4)

    def test_effective_and_deadline_correct_oracle(self):
        m = self.run_mock()  # latency 0 ms (실제 clock, mock은 즉시 반환)
        self.assertEqual(m["effective_accuracy"], 1.0)
        self.assertEqual((m["correct_within_1s_count"], m["correct_within_2s_count"]), (29, 29))
        self.assertEqual((m["correct_within_1s_rate"], m["correct_within_2s_rate"]), (1.0, 1.0))

    def test_effective_and_deadline_correct_mixed(self):
        # 손계산: 29장, 기본 500 ms
        #   실패 2 (timeout 1, unavailable 1) → answered 27
        #   오답 2 (s01 INCOMPLETE→COMPLETE @500ms, s04 INCOMPLETE→COMPLETE @1500ms) → correct 25
        #   정답 중 느린 것: 1500 ms ×3, 2500 ms ×1 → ≤1s 정답 21, ≤2s 정답 24
        s = self.samples
        c01, i01, i04, c06 = ids(s, "s01", C), ids(s, "s01", I), ids(s, "s04", I), ids(s, "s06", C)
        i06 = ids(s, "s06", I)
        answers = {c01[0]: TimeoutError("slow"), c01[1]: VerifierUnavailable("down"), i01[0]: C, i04[0]: C}
        clock = FakeClock()
        cost = {x.sample_id: 500 for x in s}
        cost.update({i04[0]: 1500, c06[0]: 1500, c06[1]: 1500, i06[0]: 1500, i06[1]: 2500})
        v = ScriptedEvidenceVerifier("mixed", answers=answers, clock=clock, cost_ms=cost)
        m = evidence_metrics(run_evidence_benchmark(v, PROC, s, clock=clock))
        self.assertEqual((m["total_samples"], m["answered"]), (29, 27))
        self.assertAlmostEqual(m["accuracy"], 25 / 27, places=4)            # conditional 유지
        self.assertAlmostEqual(m["effective_accuracy"], 25 / 29, places=4)
        self.assertEqual(m["correct_within_1s_count"], 21)
        self.assertAlmostEqual(m["correct_within_1s_rate"], 21 / 29, places=4)
        self.assertEqual(m["correct_within_2s_count"], 24)
        self.assertAlmostEqual(m["correct_within_2s_rate"], 24 / 29, places=4)
        self.assertAlmostEqual(m["reliability"]["availability"], 27 / 29, places=4)  # 유지
        self.assertEqual(m["latency_ms"]["within_1s_count"], 22)  # 기존 metric: 정답 여부 무관, 응답 27 중 ≤1s
        self.assertEqual(m["false_complete_count"], 2)

    def test_all_failures_effective_zero(self):
        m = self.run_mock(answers={x.sample_id: TimeoutError("t") for x in self.samples})
        self.assertIsNone(m["accuracy"])          # 응답 0 → conditional N/A
        self.assertEqual(m["effective_accuracy"], 0.0)
        self.assertEqual((m["correct_within_1s_count"], m["correct_within_2s_rate"]), (0, 0.0))
        self.assertEqual(m["reliability"]["availability"], 0.0)

    def test_runner_timeout_option(self):
        class Slow(ScriptedEvidenceVerifier):
            def assess(self, step, sample):
                time.sleep(0.5)
                return super().assess(step, sample)

        start = time.perf_counter()
        recs = run_evidence_benchmark(Slow("slow"), PROC, self.samples[:1], timeout_s=0.1)
        self.assertLess(time.perf_counter() - start, 0.4)
        self.assertEqual(recs[0].status, "timeout")
        self.assertIsNone(recs[0].predicted)

    def test_mistake_requires_matching_id(self):
        base = dict(step_id="s01", image=Path("x.jpg"), ground_truth="MISTAKE_EVIDENCE", mistake_id="cup_off_spout")
        samples = [ImageSample("m1", **base), ImageSample("m2", **base)]
        v = ScriptedEvidenceVerifier("m", answers={
            "m1": EvidenceResult("MISTAKE_EVIDENCE", mistake_id="cup_off_spout"),
            "m2": EvidenceResult("MISTAKE_EVIDENCE", mistake_id="other")})
        m = evidence_metrics(run_evidence_benchmark(v, PROC, samples))
        self.assertEqual(m["accuracy"], 0.5)
        self.assertEqual(m["supported_classes"], ["MISTAKE_EVIDENCE"])
        self.assertEqual(m["per_class"]["MISTAKE_EVIDENCE"]["recall"], 0.5)

    def test_report_schema(self):
        recs = run_evidence_benchmark(ScriptedEvidenceVerifier("oracle"), PROC, self.samples)
        rep = build_evidence_report(AblationConfig("criteria_only"), "oracle", self.meta, recs)
        for k in EVIDENCE_REPORT_KEYS:
            self.assertIn(k, rep)
        self.assertEqual(rep["ground_truth"]["human_verified"], 29)
        self.assertIsNone(rep["ground_truth"]["warning"])  # 29/29 검수 완료 → 경고 없음
        partial = build_evidence_report(AblationConfig("x"), "oracle", {**self.meta, "human_verified": 5}, recs)
        self.assertIsNotNone(partial["ground_truth"]["warning"])  # 일부만 검수면 경고
        self.assertEqual(len(rep["records"]), 29)
        self.assertNotIn("COMPLETE", {r["predicted"] for r in rep["records"]})  # runtime state 이름 없음
        json.dumps(rep, ensure_ascii=False)


if __name__ == "__main__":
    unittest.main()
