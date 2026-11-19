"""s06(object state) — s04와 같은 FocusAreaChoiceVerifier를 spec만 바꿔 쓰는지, router에서 3개 Step이 함께 동작하는지."""

import sys
import unittest
from pathlib import Path

from PIL import Image

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))

from whatnext.benchmark import ImageSample  # noqa: E402
from whatnext.gdino_detector import Detection  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import FocusAreaChoiceVerifier, SpatialRelationVerifier, VerificationSpec  # noqa: E402
from whatnext.verifiers.router import SpecRegistry, StepCheckService  # noqa: E402

PROC = load_procedure(V2 / "data/procedures/nespresso_coffee.v2.json")
SPECS = V2 / "data/verification_specs/nespresso_coffee"
C, I, U = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN"


class FakeDetector:
    def detect(self, image, labels):
        w, h = image.size   # 입력(축소본) 크기 기준 box
        return [Detection(lb, 0.5, (0.15 * w, 0.35 * h, 0.85 * w, 0.95 * h)) for lb in labels], 2.0


class FakeChoice:
    """id 이름과 무관하게 spec의 evidence가 정해진 choice를 고른다."""

    def __init__(self, spec_of_step, want):
        self.spec_of_step, self.want, self.calls = spec_of_step, want, []

    def decide(self, image, state, instructions, criteria):
        self.calls.append(criteria)
        spec = next(s for s in self.spec_of_step.values() if list(criteria) == [c["id"] for c in s.choices])
        pick = next(c["id"] for c in spec.choices if c["evidence"] == self.want)
        probs = {cid: (0.97 if cid == pick else 0.01) for cid in criteria}
        return {"choice": pick, "probabilities": probs, "confidence": 0.97}


class S06ReuseTests(unittest.TestCase):
    def setUp(self):
        self.s06 = VerificationSpec.load(SPECS / "s06.focus_area_choice.json")

    def test_s06_spec_is_same_verifier_type_as_s04(self):
        s04 = VerificationSpec.load(SPECS / "prototype/s04.json")
        self.assertEqual((self.s06.verifier_type, s04.verifier_type), ("focus_area_choice", "focus_area_choice"))
        self.assertEqual(self.s06.trigger, "user_check")
        self.assertEqual([c["evidence"] for c in self.s06.choices], [C, I, I, U])
        self.assertNotEqual([c["id"] for c in self.s06.choices], [c["id"] for c in s04.choices])

    def test_router_three_steps_same_core(self):
        specs = list(SpecRegistry.from_dir(SPECS / "prototype").specs.values()) + [self.s06]
        reg = SpecRegistry(specs)
        by_step = {s.step_id: s for s in specs}
        for want in (C, I, U):
            model = FakeChoice(by_step, want)
            svc = StepCheckService(reg, FakeDetector(), image_loader=lambda p, e: Image.new("RGB", (600, 1500), "gray"),
                                   choice_models={"d1": model})
            self.assertIsInstance(svc.verifier_for("nespresso_coffee", "s01"), SpatialRelationVerifier)
            v4, v6 = svc.verifier_for("nespresso_coffee", "s04"), svc.verifier_for("nespresso_coffee", "s06")
            self.assertIs(type(v4), type(v6))
            self.assertIs(type(v6), FocusAreaChoiceVerifier)
            r6 = svc.request_check("nespresso_coffee", PROC.step("s06"), ImageSample("x", "s06", Path("x.jpg"), C))
            self.assertEqual((r6.verifier_type, r6.label, r6.auto_advance), ("focus_area_choice", want, False))
            self.assertIn(PROC.step("s06").criteria.complete[0], r6.evidence["state"])


if __name__ == "__main__":
    unittest.main()
