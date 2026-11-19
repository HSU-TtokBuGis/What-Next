"""ObjectPresenceVerifier + trigger + Step Check router — detector·GPU 없이 검증."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))

from whatnext.benchmark import ImageSample  # noqa: E402
from whatnext.gdino_detector import Detection  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import (ObjectPresenceVerifier, SpatialRelationVerifier, SpecError,  # noqa: E402
                                   VerificationSpec, build_verifier)
from whatnext.verifiers.router import SpecRegistry, StepCheckService  # noqa: E402

PROC = load_procedure(V2 / "data/procedures/nespresso_coffee.v2.json")
C, I, U = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN"
REF = (100, 100, 500, 900)            # 폭 400, 아랫변 y=900
ROI_IN = {"x": [0.3, 0.7], "y": [-0.8, -0.4]}      # pixel: x 220–380, y 580–740
ROI_OUT = {"x": [0.15, 0.85], "y": [-0.95, -0.25]}
IN_BOX = (240, 600, 360, 720)        # wr 0.30, ROI 안
EDGE_BOX = (330, 600, 450, 720)      # 중심 x 390 → inner 밖, outer 안
OUT_BOX = (520, 100, 640, 220)


def presence_spec(target="capsule", reference="coffee machine", step="s04", trigger="user_check", frame="reference"):
    d = {"spec_version": "verification_spec/1", "spec_id": f"t.{step}", "procedure_id": "proc", "step_id": step,
         "verifier_type": "object_presence", "trigger": trigger,
         "detection_groups": {"base": [reference, target] if frame == "reference" else [target]},
         "target_object": {"label": target, "candidate_min_score": 0.2, "complete_min_score": 0.3},
         "relation": {"type": "inside_roi", "roi_frame": frame},
         "reference_features": {"roi_inner": ROI_IN, "roi_outer": ROI_OUT, "size_inner": [0.2, 0.45],
                                "size_outer": [0.05, 0.6], "min_containment": 0.5}}
    if frame == "reference":
        d["reference_object"] = {"label": reference, "min_score": 0.3}
    else:
        d["reference_features"].update(roi_inner={"x": [0.38, 0.62], "y": [0.55, 0.75]},
                                       roi_outer={"x": [0.25, 0.75], "y": [0.45, 0.85]}, size_inner=[0.15, 0.35],
                                       size_outer=[0.05, 0.6])
    return d


def spatial_spec(step="s01", trigger="user_check"):
    return {"spec_version": "verification_spec/1", "spec_id": f"t.{step}", "procedure_id": "proc", "step_id": step,
            "verifier_type": "spatial_relation", "trigger": trigger, "detection_groups": {"base": ["R", "T"]},
            "target_object": {"label": "T", "complete_min_score": 0.45, "candidate_min_score": 0.30},
            "reference_object": {"label": "R", "min_score": 0.30},
            "relation": {"type": "target_zone", "features": ["dx", "dtop", "wr"]},
            "reference_features": {"zone_inner": {"dx": [-0.15, 0.22], "dtop": [-0.31, 0.12], "wr": [0.49, 0.81]},
                                   "zone_outer": {"dx": [-0.30, 0.37], "dtop": [-0.46, 0.27], "wr": [0.34, 0.96]}}}


class FakeDetector:
    def __init__(self, by_labels):
        self.by_labels, self.calls = by_labels, []

    def detect(self, image, labels):
        self.calls.append(tuple(labels))
        return self.by_labels.get(tuple(labels), []), 4.0


class FakeImage:
    size = (600, 1000)


LOADER = lambda p, e: FakeImage()  # noqa: E731


def assess(spec_d, dets, step="s04"):
    s = VerificationSpec.from_dict(spec_d)
    v = build_verifier(s, FakeDetector({tuple(s.base_labels()): dets}), image_loader=LOADER)
    r = v.assess(PROC.step(step), ImageSample("x", step, Path("x.jpg"), C))
    return v, r


class PresenceTests(unittest.TestCase):
    def ref(self, score=0.5):
        return Detection("coffee machine", score, REF)

    def test_decisions(self):
        cases = [([self.ref(), Detection("capsule", 0.4, IN_BOX)], C, "target_inside_roi"),
                 ([self.ref(), Detection("capsule", 0.25, IN_BOX)], U, "target_near_roi_or_low_confidence"),
                 ([self.ref(), Detection("capsule", 0.5, EDGE_BOX)], U, "target_near_roi_or_low_confidence"),
                 ([self.ref(), Detection("capsule", 0.5, OUT_BOX)], I, "target_outside_roi"),
                 ([self.ref()], I, "no_target"),
                 ([Detection("capsule", 0.5, IN_BOX)], U, "reference_not_confident"),
                 ([self.ref(0.2), Detection("capsule", 0.5, IN_BOX)], U, "reference_not_confident"),
                 ([self.ref(), Detection("capsule", 0.6, REF)], I, "no_target")]   # 크기 gate: reference 크기 box 제외
        for dets, label, rule in cases:
            v, r = assess(presence_spec(), dets)
            self.assertEqual((r.label, v.last["rule"]), (label, rule), (dets, label))

    def test_evidence_schema(self):
        v, r = assess(presence_spec(), [self.ref(), Detection("capsule", 0.4, IN_BOX)])
        for k in ("verifier_type", "trigger", "target_object", "reference_object", "target_bbox", "reference_bbox",
                  "target_confidence", "reference_confidence", "roi", "containment_ratio", "center_inside",
                  "base_result", "reason", "latency_ms"):
            self.assertIn(k, v.last)
        self.assertEqual(v.last["containment_ratio"], 1.0)
        self.assertEqual(v.last["roi"]["inner_px"], [220.0, 580.0, 380.0, 740.0])

    def test_image_frame_roi_without_reference(self):
        box = (240, 600, 360, 700)   # 이미지 중앙 하단, 폭 0.20 (size_inner 0.15–0.35)
        v, r = assess(presence_spec(frame="image"), [Detection("capsule", 0.5, box)])
        self.assertEqual(r.label, C)
        self.assertIsNone(v.last["reference_object"])

    def test_same_code_other_objects(self):
        for tgt, ref in (("bolt", "mounting hole"), ("ethernet cable", "ethernet port")):
            v, r = assess(presence_spec(tgt, ref), [Detection(ref, 0.5, REF), Detection(tgt, 0.5, IN_BOX)])
            self.assertEqual(r.label, C, tgt)
            self.assertEqual(v.detector.calls[0], (ref, tgt))

    def test_spec_validation(self):
        bad = presence_spec()
        del bad["reference_features"]["roi_outer"]
        with self.assertRaises(SpecError):
            VerificationSpec.from_dict(bad)
        with self.assertRaises(SpecError):
            VerificationSpec.from_dict({**presence_spec(), "trigger": "sometimes"})
        bad = presence_spec()
        bad["safety_gates"] = [{"type": "object_interaction", "actor": "a", "target": "capsule", "actor_source": "x",
                                "thresholds": {"actor_candidate_score": 0.3, "actor_strong_score": 0.6}}]
        with self.assertRaises(ValueError):
            build_verifier(VerificationSpec.from_dict(bad), FakeDetector({}), actor_providers={"x": object()})


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write(self, name, d):
        (self.tmp / name).write_text(json.dumps(d), encoding="utf-8")

    def test_router_selects_different_verifiers_and_never_auto_advances(self):
        self.write("s01.json", spatial_spec("s01"))
        self.write("s04.json", presence_spec(step="s04"))
        det = FakeDetector({("R", "T"): [Detection("R", 0.5, (100, 0, 500, 600)), Detection("T", 0.75, (210, 604, 470, 804))],
                            ("coffee machine", "capsule"): [Detection("coffee machine", 0.5, REF), Detection("capsule", 0.25, IN_BOX)]})
        svc = StepCheckService(SpecRegistry.from_dir(self.tmp), det, image_loader=LOADER)
        r1 = svc.request_check("proc", PROC.step("s01"), ImageSample("a", "s01", Path("a.jpg"), C))
        r4 = svc.request_check("proc", PROC.step("s04"), ImageSample("b", "s04", Path("b.jpg"), C))
        self.assertIsInstance(svc.verifier_for("proc", "s01"), SpatialRelationVerifier)
        self.assertIsInstance(svc.verifier_for("proc", "s04"), ObjectPresenceVerifier)
        self.assertEqual((r1.verifier_type, r1.label, r1.message_key), ("spatial_relation", C, "check_complete"))
        self.assertEqual((r4.verifier_type, r4.label, r4.message_key), ("object_presence", U, "check_unknown"))
        self.assertFalse(r1.auto_advance or r4.auto_advance)
        self.assertIsNone(svc.request_check("proc", PROC.step("s06"), ImageSample("c", "s06", Path("c.jpg"), C)))

    def test_continuous_spec_not_run_by_user_check(self):
        self.write("s04.json", presence_spec(step="s04", trigger="continuous"))
        svc = StepCheckService(SpecRegistry.from_dir(self.tmp), FakeDetector({}), image_loader=LOADER)
        self.assertIsNone(svc.request_check("proc", PROC.step("s04"), ImageSample("b", "s04", Path("b.jpg"), C)))

    def test_prototype_specs_load_and_route(self):
        reg = SpecRegistry.from_dir(V2 / "data/verification_specs/nespresso_coffee/prototype")
        s01, s04 = reg.get("nespresso_coffee", "s01"), reg.get("nespresso_coffee", "s04")
        self.assertEqual((s01.verifier_type, s01.trigger, len(s01.safety_gates)), ("spatial_relation", "user_check", 0))
        self.assertEqual((s04.verifier_type, s04.trigger), ("focus_area_choice", "user_check"))   # P1 이후
        old = VerificationSpec.load(V2 / "data/verification_specs/nespresso_coffee/s04.object_presence.prototype_v1.json")
        self.assertEqual((old.verifier_type, old.trigger), ("object_presence", "user_check"))         # 보존본


if __name__ == "__main__":
    unittest.main()
