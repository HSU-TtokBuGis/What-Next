"""ActorProvider + keypoint interaction gate — mediapipe·detector·GPU 없이 검증."""

import itertools
import sys
import unittest
from pathlib import Path

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))

from whatnext.benchmark import ImageSample, run_evidence_benchmark  # noqa: E402
from whatnext.gdino_detector import Detection  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import ObjectInteractionGate, VerificationSpec, bbox, build_verifier  # noqa: E402
from whatnext.verifiers.actors import Actor, ActorProvider, DetectorActorProvider  # noqa: E402
from whatnext.verifiers.safety import is_safe_transition  # noqa: E402

PROC = load_procedure(V2 / "data/procedures/nespresso_coffee.v2.json")
C, I, U = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN"
REF_BOX, TGT = (100, 0, 500, 600), (210, 604, 470, 804)
TIPS, PALM = [4, 8, 12, 16, 20], [0, 5, 9, 13, 17]


def hand(points_inside, score=0.95):
    """21 keypoints: 손가락 끝 중 points_inside개를 target 안에, 나머지는 멀리."""
    pts = [(900.0, 100.0)] * 21
    for i, k in enumerate(TIPS):
        pts[k] = (300.0 + 10 * i, 700.0) if i < points_inside else (900.0, 100.0)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return Actor("A", score, (min(xs), min(ys), max(xs), max(ys)), tuple(pts), "fake-landmarks")


def gate_dict(refine=True):
    g = {"id": "gk", "type": "object_interaction", "actor": "A", "target": "T", "actor_source": "kp",
         "thresholds": {"actor_candidate_score": 0.5, "actor_strong_score": 0.5, "expand_x": 0.25, "expand_y": 0.25},
         "keypoint_rule": {"contact_keypoints": TIPS, "palm_keypoints": PALM, "min_contact_strong": 2, "min_contact_ambiguous": 1}}
    if refine:
        g["on_unknown_strong"] = I
    return g


def spec_dict():
    return {"spec_version": "verification_spec/1", "spec_id": "t.kp", "step_id": "s01", "verifier_type": "spatial_relation",
            "detection_groups": {"base": ["R", "T"]},
            "target_object": {"label": "T", "complete_min_score": 0.45, "candidate_min_score": 0.30},
            "reference_object": {"label": "R", "min_score": 0.30},
            "relation": {"type": "target_zone", "features": ["dx", "dtop", "wr"]},
            "reference_features": {"zone_inner": {"dx": [-0.15, 0.22], "dtop": [-0.31, 0.12], "wr": [0.49, 0.81]},
                                   "zone_outer": {"dx": [-0.30, 0.37], "dtop": [-0.46, 0.27], "wr": [0.34, 0.96]}},
            "safety_gates": [gate_dict()]}


class FakeProvider(ActorProvider):
    name = "fake"

    def __init__(self, actors):
        self.actors, self.calls = actors, 0

    def observe(self, image, labels):
        self.calls += 1
        return [Actor(labels[0], a.score, a.box, a.keypoints, a.provider) for a in self.actors], 3.0


class FakeDetector:
    def __init__(self, dets):
        self.dets, self.calls = dets, []

    def detect(self, image, labels):
        self.calls.append(tuple(labels))
        return self.dets, 5.0


class FakeImage:
    size = (576, 1024)


class KeypointTests(unittest.TestCase):
    def test_keypoint_features(self):
        f = bbox.keypoint_features(hand(3).keypoints, TGT, contact_idx=TIPS, palm_idx=PALM)
        self.assertEqual((f["n_contact_points"], f["n_contact_in_target"]), (5, 3))
        self.assertEqual(f["min_contact_distance_norm"], 0.0)
        self.assertFalse(f["palm_center_in_expanded_target"])

    def test_keypoint_gate_levels_and_monotonic(self):
        g = ObjectInteractionGate(gate_dict())
        self.assertEqual(g.apply(C, [hand(3)], TGT)[0], I)              # strong
        self.assertEqual(g.apply(C, [hand(1)], TGT)[0], U)              # ambiguous
        self.assertEqual(g.apply(C, [hand(0)], TGT)[0], C)              # none
        self.assertEqual(g.apply(C, [hand(3, score=0.3)], TGT)[0], C)   # 후보 score 미만
        self.assertEqual(g.apply(U, [hand(3)], TGT)[0], I)
        self.assertEqual(g.apply(U, [hand(1)], TGT)[0], U)
        for base, n in itertools.product((C, U, I), range(6)):
            out, _ = g.apply(base, [hand(n)], TGT)
            self.assertTrue(is_safe_transition(base, out))

    def test_detector_actor_provider_wraps_detections(self):
        p = DetectorActorProvider(FakeDetector([Detection("A", 0.8, (1, 2, 3, 4))]))
        actors, ms = p.observe(FakeImage(), ["A"])
        self.assertEqual((actors[0].label, actors[0].box, actors[0].keypoints, ms), ("A", (1, 2, 3, 4), None, 5.0))


class VerifierProviderTests(unittest.TestCase):
    def _run(self, actors, target_box=TGT):
        det = FakeDetector([Detection("R", 0.5, REF_BOX), Detection("T", 0.75, target_box)])
        prov = FakeProvider(actors)
        v = build_verifier(VerificationSpec.from_dict(spec_dict()), det, actor_providers={"kp": prov},
                           image_loader=lambda p, e: FakeImage())
        rec = run_evidence_benchmark(v, PROC, [ImageSample("x", "s01", Path("x.jpg"), C)])[0]
        return v, rec, det, prov

    def test_provider_used_and_base_query_unchanged(self):
        v, rec, det, prov = self._run([hand(3)])
        self.assertEqual(rec.predicted, I)
        self.assertEqual(det.calls, [("R", "T")])     # actor는 detector query에 섞이지 않는다
        self.assertEqual(prov.calls, 1)
        self.assertEqual(v.last["safety_gates"][0]["actors_considered"][0]["provider"], "fake-landmarks")

    def test_no_actor_keeps_complete_and_incomplete_skips_provider(self):
        _, rec, _, prov = self._run([])
        self.assertEqual(rec.predicted, C)
        _, rec, _, prov = self._run([hand(3)], target_box=(-300, 604, -40, 804))   # base INCOMPLETE
        self.assertEqual((rec.predicted, prov.calls), (I, 0))

    def test_missing_provider_is_an_error(self):
        with self.assertRaises(ValueError):
            build_verifier(VerificationSpec.from_dict(spec_dict()), FakeDetector([]), actor_providers={})


if __name__ == "__main__":
    unittest.main()
