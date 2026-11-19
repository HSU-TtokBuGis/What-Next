"""S01CupPlacementVerifier / geometry 규칙 — detector·GPU 없이 검증 (가짜 detector 주입)."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))

from whatnext.benchmark import ImageSample, evidence_metrics, run_evidence_benchmark  # noqa: E402
from whatnext.gdino_detector import Detection  # noqa: E402  (torch는 detector 생성 시에만 import)
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.s01_geometry import (COMPLETE, INCOMPLETE, UNKNOWN, S01CupPlacementVerifier, S01Reference,  # noqa: E402
                                      decide, features)

PROC = load_procedure(V2 / "data/procedures/nespresso_coffee.v2.json")
REF = S01Reference(zone_inner={"dx": [-0.15, 0.22], "dtop": [-0.31, 0.12], "wr": [0.49, 0.81]},
                   zone_outer={"dx": [-0.30, 0.37], "dtop": [-0.46, 0.27], "wr": [0.34, 0.96]},
                   machine_min_score=0.30, cup_complete_score=0.45, cup_candidate_score=0.30, version="test")
MACHINE_BOX = (100, 0, 500, 600)  # 폭 400, 아랫변 y=600


def m(score=0.5, box=MACHINE_BOX):
    return Detection("coffee machine", score, box)


def cup(score, dx, dtop, wr=0.65):
    """machine-relative feature로 cup box 생성 (MACHINE_BOX 기준)."""
    w = wr * 400
    cx = 300 + dx * 400
    y0 = 600 + dtop * 400
    return Detection("cup", score, (cx - w / 2, y0, cx + w / 2, y0 + 200))


class FeatureTests(unittest.TestCase):
    def test_machine_relative_invariance(self):
        mb, cb = (100, 50, 500, 650), (250, 660, 510, 900)
        f = features(mb, cb)
        scaled = features(tuple(v * 2.5 + 30 for v in mb), tuple(v * 2.5 + 30 for v in cb))  # 확대 + 평행이동
        for k in f:
            self.assertAlmostEqual(f[k], scaled[k], places=3)

    def test_feature_values(self):
        f = features(MACHINE_BOX, cup(0.7, 0.1, 0.02).box)
        self.assertAlmostEqual(f["dx"], 0.1, places=3)
        self.assertAlmostEqual(f["dtop"], 0.02, places=3)
        self.assertAlmostEqual(f["wr"], 0.65, places=3)


class DecideTests(unittest.TestCase):
    def test_machine_missing_or_low_score_is_unknown(self):
        self.assertEqual(decide([cup(0.8, 0, 0)], REF)[0], UNKNOWN)
        self.assertEqual(decide([m(0.2), cup(0.8, 0, 0)], REF)[0], UNKNOWN)

    def test_confident_cup_in_inner_zone_is_complete(self):
        label, ev = decide([m(), cup(0.75, 0.05, 0.01)], REF)
        self.assertEqual(label, COMPLETE)
        self.assertEqual(ev["rule"], "cup_in_target_zone")

    def test_low_score_cup_in_zone_is_unknown_not_complete(self):
        self.assertEqual(decide([m(), cup(0.40, 0.05, 0.01)], REF)[0], UNKNOWN)

    def test_between_inner_and_outer_is_unknown(self):
        self.assertEqual(decide([m(), cup(0.8, -0.22, 0.26)], REF)[0], UNKNOWN)

    def test_outside_zone_and_no_cup_are_incomplete(self):
        label, ev = decide([m(), cup(0.8, 0.55, -0.66, 0.38)], REF)  # 캡슐 그릇 위치
        self.assertEqual((label, ev["rule"]), (INCOMPLETE, "cup_outside_zone"))
        label, ev = decide([m()], REF)
        self.assertEqual((label, ev["rule"]), (INCOMPLETE, "no_cup"))
        self.assertEqual(decide([m(), cup(0.24, 0.0, 0.17, 0.40)], REF)[0], INCOMPLETE)  # 후보 threshold 미만

    def test_distractor_outside_does_not_block_real_cup(self):
        self.assertEqual(decide([m(), cup(0.54, 0.5, -0.69, 0.39), cup(0.72, 0.1, 0.0)], REF)[0], COMPLETE)

    def test_reference_load(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        (d / "r.json").write_text(json.dumps({**REF.__dict__, "extra_field": 1}), encoding="utf-8")
        self.assertEqual(S01Reference.load(d / "r.json"), REF)


class FakeDetector:
    def __init__(self, dets):
        self.dets = dets

    def detect(self, image):
        return self.dets, 12.5


class FakeImage:
    size = (576, 1024)


class VerifierTests(unittest.TestCase):
    def run_one(self, dets, step="s01"):
        v = S01CupPlacementVerifier(FakeDetector(dets), REF, image_loader=lambda p, e: FakeImage())
        return v, run_evidence_benchmark(v, PROC, [ImageSample("x", step, Path("x.jpg"), COMPLETE)])[0]

    def test_unknown_is_valid_benchmark_output(self):
        v, rec = self.run_one([])
        self.assertEqual((rec.status, rec.predicted), ("ok", UNKNOWN))
        m = evidence_metrics([rec])
        self.assertEqual(m["abstention_count"], 1)
        self.assertFalse(rec.correct)

    def test_evidence_contents(self):
        v, rec = self.run_one([m(), cup(0.75, 0.05, 0.01)])
        self.assertEqual(rec.predicted, COMPLETE)
        for k in ("machine", "cups", "rule", "reason", "latency_ms", "detections", "reference_version"):
            self.assertIn(k, v.last)
        self.assertEqual(v.last["latency_ms"]["detector"], 12.5)

    def test_rejects_other_steps(self):
        _, rec = self.run_one([m(), cup(0.75, 0.05, 0.01)], step="s04")
        self.assertEqual(rec.status, "error")


if __name__ == "__main__":
    unittest.main()
