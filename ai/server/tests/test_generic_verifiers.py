"""범용 verifier 계열(verifiers/) — detector·GPU 없이 검증. 같은 코드가 config만 바꿔 다른 object/Step에 쓰이는지 확인."""

import json
import re
import sys
import unittest
from pathlib import Path

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))

from whatnext.benchmark import ImageSample, run_evidence_benchmark  # noqa: E402
from whatnext.gdino_detector import Detection, match_label  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import (GATES, VERIFIERS, ObjectInteractionGate, SpecError, VerificationSpec,  # noqa: E402
                                   bbox, build_verifier)

PROC = load_procedure(V2 / "data/procedures/nespresso_coffee.v2.json")
C, I, U = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN"


def spec_dict(target="cup", reference="coffee machine", actor="human hand", step="s01", gates=True):
    return {
        "spec_version": "verification_spec/1", "spec_id": f"t.{step}", "step_id": step, "verifier_type": "spatial_relation",
        "detector": {"input_max_edge": 1024},
        "target_object": {"label": target, "complete_min_score": 0.45, "candidate_min_score": 0.30},
        "reference_object": {"label": reference, "min_score": 0.30},
        "relation": {"type": "target_zone", "features": ["dx", "dtop", "wr"]},
        "reference_features": {"zone_inner": {"dx": [-0.15, 0.22], "dtop": [-0.31, 0.12], "wr": [0.49, 0.81]},
                               "zone_outer": {"dx": [-0.30, 0.37], "dtop": [-0.46, 0.27], "wr": [0.34, 0.96]}},
        "safety_gates": [{"type": "object_interaction", "actor": actor, "target": target,
                          "thresholds": {"actor_candidate_score": 0.3, "actor_strong_score": 0.6,
                                         "expand_x": 0.48, "expand_y": 0.1}}] if gates else [],
    }


REF_BOX = (100, 0, 500, 600)
TGT_BOX = (210, 604, 470, 804)   # zone 안 (dx 0.1, dtop 0.01, wr 0.65)


class FakeDetector:
    def __init__(self, dets):
        self.dets, self.calls = dets, []

    def detect(self, image, labels):
        self.calls.append(tuple(labels))
        return self.dets, 10.0


class FakeImage:
    size = (576, 1024)


def run(spec, dets, step="s01"):
    v = build_verifier(VerificationSpec.from_dict(spec), FakeDetector(dets), image_loader=lambda p, e: FakeImage())
    rec = run_evidence_benchmark(v, PROC, [ImageSample("x", step, Path("x.jpg"), C)])[0]
    return v, rec


class BBoxTests(unittest.TestCase):
    def test_basic(self):
        a, b = (0, 0, 10, 10), (5, 5, 15, 15)
        self.assertEqual(bbox.intersection(a, b), 25)
        self.assertAlmostEqual(bbox.iou(a, b), 25 / 175)
        self.assertEqual(bbox.min_distance(a, (13, 14, 20, 20)), 5.0)
        self.assertEqual(bbox.expand((10, 10, 20, 30), 0.5, 0.0), (5.0, 10.0, 25.0, 30.0))

    def test_relative_features_scale_translation_invariant(self):
        f = bbox.relative_features(TGT_BOX, REF_BOX)
        g = bbox.relative_features(tuple(v * 3 + 7 for v in TGT_BOX), tuple(v * 3 + 7 for v in REF_BOX))
        for k in f:
            self.assertAlmostEqual(f[k], g[k], places=3)
        self.assertAlmostEqual(f["dx"], 0.1, places=3)

    def test_interaction_features(self):
        hand_beside = (430, 650, 560, 800)    # target 오른쪽, 같은 높이
        arm_above = (250, 300, 560, 820)      # target 위쪽에 중심
        f1 = bbox.interaction_features(hand_beside, TGT_BOX, expand_x=0.48, expand_y=0.1)
        f2 = bbox.interaction_features(arm_above, TGT_BOX, expand_x=0.48, expand_y=0.1)
        self.assertTrue(f1["actor_center_in_expanded_target"])
        self.assertFalse(f2["actor_center_in_expanded_target"])
        self.assertGreater(f2["inter_over_target"], f1["inter_over_target"])  # 겹침만으로는 구분 안 됨
        for k in ("iou", "inter_over_target", "inter_over_actor", "min_distance_norm", "center_distance_norm",
                  "target_center_in_expanded_actor"):
            self.assertIn(k, f1)


class SpecTests(unittest.TestCase):
    def test_validation(self):
        with self.assertRaises(SpecError):
            VerificationSpec.from_dict({**spec_dict(), "spec_version": "x"})
        with self.assertRaises(SpecError):
            VerificationSpec.from_dict({**spec_dict(), "target_object": {}})
        bad = spec_dict()
        bad["safety_gates"][0]["on_ambiguous"] = C   # gate는 COMPLETE를 만들 수 없다
        with self.assertRaises(SpecError):
            VerificationSpec.from_dict(bad)

    def test_detection_labels_from_config(self):
        s = VerificationSpec.from_dict(spec_dict("ethernet cable", "ethernet port", "human hand"))
        self.assertEqual(s.detection_labels(), ["ethernet port", "ethernet cable", "human hand"])

    def test_registry(self):
        self.assertIn("spatial_relation", VERIFIERS)
        self.assertIn("object_interaction", GATES)
        self.assertIn("object_presence", VERIFIERS)
        with self.assertRaises(SpecError):   # object_presence는 구현됨: spatial_relation식 spec은 schema에서 거부
            VerificationSpec.from_dict({**spec_dict(), "verifier_type": "object_presence"})
        with self.assertRaises(NotImplementedError):
            build_verifier(VerificationSpec.from_dict({**spec_dict(), "verifier_type": "object_state"}), FakeDetector([]))
        with self.assertRaises(SpecError):
            build_verifier(VerificationSpec.from_dict({**spec_dict(), "verifier_type": "nope"}), FakeDetector([]))

    def test_nespresso_spec_file_is_valid(self):
        p = V2 / "data/verification_specs/nespresso_coffee/s01.json"
        s = VerificationSpec.load(p)
        self.assertEqual(s.verifier_type, "spatial_relation")
        self.assertEqual({g["on_strong"] for g in s.safety_gates} | {g["on_ambiguous"] for g in s.safety_gates}, {I, U})


class GateTests(unittest.TestCase):
    def setUp(self):
        self.g = ObjectInteractionGate(spec_dict()["safety_gates"][0])

    def test_passthrough_when_not_complete(self):
        for base in (I, U):
            self.assertEqual(self.g.apply(base, [Detection("human hand", 0.9, (430, 650, 560, 800))], TGT_BOX), (base, None))

    def test_strong_ambiguous_none(self):
        beside = (430, 650, 560, 800)
        self.assertEqual(self.g.apply(C, [Detection("human hand", 0.9, beside)], TGT_BOX)[0], I)
        self.assertEqual(self.g.apply(C, [Detection("human hand", 0.45, beside)], TGT_BOX)[0], U)
        self.assertEqual(self.g.apply(C, [Detection("human hand", 0.25, beside)], TGT_BOX)[0], C)   # 후보 미만
        self.assertEqual(self.g.apply(C, [Detection("human hand", 0.9, (250, 300, 560, 820))], TGT_BOX)[0], C)
        self.assertEqual(self.g.apply(C, [], TGT_BOX)[0], C)


class VerifierTests(unittest.TestCase):
    def test_same_code_different_objects(self):
        """config만 바꿔 다른 장비·object 이름에 같은 코드가 동작한다."""
        for tgt, ref, actor in (("cup", "coffee machine", "human hand"), ("ethernet cable", "ethernet port", "gloved hand")):
            sd = spec_dict(tgt, ref, actor)
            v, rec = run(sd, [Detection(ref, 0.5, REF_BOX), Detection(tgt, 0.75, TGT_BOX)])
            self.assertEqual(rec.predicted, C, tgt)
            self.assertEqual(v.detector.calls[0], (ref, tgt, actor))
            v, rec = run(sd, [Detection(ref, 0.5, REF_BOX), Detection(tgt, 0.75, TGT_BOX),
                              Detection(actor, 0.9, (430, 650, 560, 800))])
            self.assertEqual(rec.predicted, I, tgt)
            self.assertEqual(v.last["safety_gates"][0]["action"], "block")
            self.assertEqual(v.last["base_result"], C)

    def test_gate_off_ablation_and_evidence_schema(self):
        v = build_verifier(VerificationSpec.from_dict(spec_dict()), FakeDetector(
            [Detection("coffee machine", 0.5, REF_BOX), Detection("cup", 0.75, TGT_BOX),
             Detection("human hand", 0.9, (430, 650, 560, 800))]), use_gates=False, image_loader=lambda p, e: FakeImage())
        rec = run_evidence_benchmark(v, PROC, [ImageSample("x", "s01", Path("x.jpg"), C)])[0]
        self.assertEqual(rec.predicted, C)
        for k in ("verifier_type", "target_object", "reference_object", "detected_objects", "base_result", "targets",
                  "safety_gates", "final_result", "reason", "latency_ms"):
            self.assertIn(k, v.last)

    def test_reference_missing_unknown_and_step_mismatch_error(self):
        _, rec = run(spec_dict(), [Detection("cup", 0.75, TGT_BOX)])
        self.assertEqual(rec.predicted, U)
        _, rec = run(spec_dict(), [Detection("coffee machine", 0.5, REF_BOX)], step="s04")
        self.assertEqual(rec.status, "error")

    def test_no_nespresso_strings_in_generic_code(self):
        src = "".join(p.read_text(encoding="utf-8") for p in (V2 / "whatnext/verifiers").glob("*.py"))
        src += (V2 / "whatnext/gdino_detector.py").read_text(encoding="utf-8")
        code = re.sub(r'(?s)""".*?"""', "", src)  # docstring 예시 제외
        code = re.sub(r"#[^\n]*", "", code)
        for word in ("cup", "coffee", "nespresso", "machine", "s01", "capsule", "lever", "hand"):
            self.assertNotRegex(code.lower(), rf"['\"][^'\"]*{word}[^'\"]*['\"]", word)
        self.assertEqual(match_label("a coffee machine", ["machine", "coffee machine"]), "coffee machine")


if __name__ == "__main__":
    unittest.main()
