"""Safety gate monotonic contract + decoupled base/safety detection — detector·GPU 없이 검증."""

import itertools
import sys
import unittest
from pathlib import Path

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))

from whatnext.benchmark import ImageSample, run_evidence_benchmark  # noqa: E402
from whatnext.gdino_detector import Detection  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import ObjectInteractionGate, SpecError, VerificationSpec, build_verifier  # noqa: E402
from whatnext.verifiers.safety import SafetyContractError, check_transition, is_safe_transition  # noqa: E402

PROC = load_procedure(V2 / "data/procedures/nespresso_coffee.v2.json")
C, I, U = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN"
REF_BOX = (100, 0, 500, 600)
TGT_IN = (210, 604, 470, 804)      # inner zone (dx 0.1, dtop 0.01, wr 0.65)
TGT_NEAR = (90, 604, 350, 804)     # outer만 (dx −0.2)
TGT_OUT = (-300, 604, -40, 804)    # zone 밖
ACTOR_BESIDE = (430, 650, 560, 800)


def gate_spec(refine=True, group="actor_group"):
    g = {"id": "g0", "type": "object_interaction", "actor": "A", "target": "T", "detection_group": group,
         "thresholds": {"actor_candidate_score": 0.3, "actor_strong_score": 0.7, "expand_x": 0.5, "expand_y": 0.1},
         "on_strong": I, "on_ambiguous": U}
    if refine:
        g["on_unknown_strong"] = I
    return g


def spec_dict(refine=True, decoupled=True, gates=True):
    d = {"spec_version": "verification_spec/1", "spec_id": "t.x", "step_id": "s01", "verifier_type": "spatial_relation",
         "target_object": {"label": "T", "complete_min_score": 0.45, "candidate_min_score": 0.30},
         "reference_object": {"label": "R", "min_score": 0.30},
         "relation": {"type": "target_zone", "features": ["dx", "dtop", "wr"]},
         "reference_features": {"zone_inner": {"dx": [-0.15, 0.22], "dtop": [-0.31, 0.12], "wr": [0.49, 0.81]},
                                "zone_outer": {"dx": [-0.30, 0.37], "dtop": [-0.46, 0.27], "wr": [0.34, 0.96]}},
         "safety_gates": [gate_spec(refine, "actor_group" if decoupled else None)] if gates else []}
    if decoupled:
        d["detection_groups"] = {"base": ["R", "T"], "actor_group": ["A"]}
    return d


class GroupDetector:
    """label set마다 다른 결과를 돌려주는 가짜 detector (query 간 bbox 차이를 흉내)."""

    def __init__(self, by_labels):
        self.by_labels, self.calls = by_labels, []

    def detect(self, image, labels):
        self.calls.append(tuple(labels))
        return self.by_labels[tuple(labels)], 5.0


class FakeImage:
    size = (576, 1024)


def run(spec, det, use_gates=True):
    v = build_verifier(VerificationSpec.from_dict(spec), det, use_gates=use_gates, image_loader=lambda p, e: FakeImage())
    rec = run_evidence_benchmark(v, PROC, [ImageSample("x", "s01", Path("x.jpg"), C)])[0]
    return v, rec


class ContractTests(unittest.TestCase):
    def test_transition_table(self):
        allowed = {(C, C), (C, U), (C, I), (U, U), (U, I), (I, I)}
        for a, b in itertools.product((C, U, I), repeat=2):
            self.assertEqual(is_safe_transition(a, b), (a, b) in allowed, (a, b))
        for a, b in ((U, C), (I, U), (I, C)):
            with self.assertRaises(SafetyContractError):
                check_transition(a, b)

    def test_gate_is_monotonic_for_all_inputs(self):
        actors = {"strong": [Detection("A", 0.9, ACTOR_BESIDE)], "ambiguous": [Detection("A", 0.5, ACTOR_BESIDE)],
                  "none": [], "far": [Detection("A", 0.9, (900, 0, 950, 50))]}
        for refine, base, (kind, dets), box in itertools.product((True, False), (C, U, I), actors.items(), (TGT_IN, None)):
            out, _ = ObjectInteractionGate(gate_spec(refine)).apply(base, dets, box)
            self.assertTrue(is_safe_transition(base, out), (refine, base, kind, box, out))

    def test_expected_mapping(self):
        g = ObjectInteractionGate(gate_spec(refine=True))
        strong, amb = [Detection("A", 0.9, ACTOR_BESIDE)], [Detection("A", 0.5, ACTOR_BESIDE)]
        self.assertEqual(g.apply(C, strong, TGT_IN)[0], I)
        self.assertEqual(g.apply(C, amb, TGT_IN)[0], U)
        self.assertEqual(g.apply(C, [], TGT_IN)[0], C)
        self.assertEqual(g.apply(U, strong, TGT_IN)[0], I)
        self.assertEqual(g.apply(U, amb, TGT_IN)[0], U)      # UNKNOWN + ambiguous → UNKNOWN 유지
        self.assertEqual(g.apply(U, [], TGT_IN)[0], U)
        self.assertEqual(g.apply(I, strong, TGT_IN), (I, None))
        self.assertEqual(ObjectInteractionGate(gate_spec(refine=False)).apply(U, strong, TGT_IN), (U, None))

    def test_spec_validation(self):
        bad = spec_dict()
        bad["safety_gates"][0]["on_unknown_strong"] = C
        with self.assertRaises(SpecError):
            VerificationSpec.from_dict(bad)
        bad = spec_dict()
        bad["detection_groups"]["base"] = ["R"]          # target 누락
        with self.assertRaises(SpecError):
            VerificationSpec.from_dict(bad)
        bad = spec_dict()
        bad["safety_gates"][0]["detection_group"] = "missing"
        with self.assertRaises(SpecError):
            VerificationSpec.from_dict(bad)


class DecoupledTests(unittest.TestCase):
    def det(self, target_box, actor, base_extra=()):
        return GroupDetector({("R", "T"): [Detection("R", 0.5, REF_BOX), Detection("T", 0.75, target_box), *base_extra],
                              ("A",): actor})

    def test_base_result_identical_with_and_without_gate(self):
        for tbox in (TGT_IN, TGT_NEAR, TGT_OUT):
            a, _ = run(spec_dict(), self.det(tbox, [Detection("A", 0.9, ACTOR_BESIDE)]), use_gates=False)
            b, _ = run(spec_dict(), self.det(tbox, [Detection("A", 0.9, ACTOR_BESIDE)]), use_gates=True)
            for k in ("base_result", "reference", "targets", "detected_objects"):
                self.assertEqual(a.last[k], b.last[k], (tbox, k))

    def test_conditional_actor_detection(self):
        cases = [(TGT_IN, True, 2, I), (TGT_NEAR, True, 2, I), (TGT_NEAR, False, 1, U), (TGT_OUT, True, 1, I)]
        for tbox, refine, n_calls, final in cases:
            beside = (tbox[2] - 40, tbox[1] + 46, tbox[2] + 90, tbox[1] + 196)   # 각 target의 오른쪽, 같은 높이
            v, rec = run(spec_dict(refine=refine), self.det(tbox, [Detection("A", 0.9, beside)]))
            self.assertEqual(len(v.detector.calls), n_calls, (tbox, refine))
            self.assertEqual(rec.predicted, final, (tbox, refine))
            if n_calls == 1:
                self.assertTrue(v.last["safety_gates_skipped"] or not v.last["safety_gates"])

    def test_gate_uses_actor_group_not_base_query(self):
        # base query에 actor가 섞여 나와도 decoupled 모드에서는 무시한다
        v, rec = run(spec_dict(), self.det(TGT_IN, [], base_extra=[Detection("A", 0.9, ACTOR_BESIDE)]))
        self.assertEqual(rec.predicted, C)
        v, rec = run(spec_dict(decoupled=False), GroupDetector({("R", "T", "A"): [
            Detection("R", 0.5, REF_BOX), Detection("T", 0.75, TGT_IN), Detection("A", 0.9, ACTOR_BESIDE)]}))
        self.assertEqual(rec.predicted, I)   # shared query: 같은 결과 안의 actor 사용 (기존 동작)
        self.assertEqual(v.last["detection_mode"], "shared")

    def test_unknown_without_target_box_stays_unknown(self):
        det = GroupDetector({("R", "T"): [Detection("T", 0.75, TGT_IN)], ("A",): [Detection("A", 0.9, ACTOR_BESIDE)]})
        v, rec = run(spec_dict(), det)       # reference 미검출 → UNKNOWN, target box 없음 → actor 검출 생략
        self.assertEqual((rec.predicted, len(det.calls)), (U, 1))


if __name__ == "__main__":
    unittest.main()
