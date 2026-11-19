"""Observability (visibility) gate — FocusAreaChoiceVerifier의 범용 확장. 장비 이름 없이 spec으로만 동작."""

import io
import json
import sys
import unittest
from pathlib import Path

from PIL import Image

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))
sys.path.insert(0, str(V2 / "tests"))

from whatnext.benchmark import ImageSample  # noqa: E402
from whatnext.gdino_detector import Detection  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import SpecError, VerificationSpec, build_verifier  # noqa: E402
from whatnext.verifiers.focus_area_choice import build_prompt, observability_metrics  # noqa: E402

PROC = load_procedure(V2 / "data/procedures/nespresso_coffee.v2.json")
W, H = 600, 1000


def img_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (W, H), "gray").save(buf, format="JPEG")
    return buf.getvalue()


class Det:
    def __init__(self, box, label="ref"):
        self.box, self.label, self.calls = box, label, 0

    def detect(self, image, labels):
        self.calls += 1
        return ([Detection(self.label, 0.8, self.box)] if self.box else []), 1.0


class Model:
    """질문 문구(state)로 답을 고르는 결정적 fake. 호출된 prompt를 기록한다."""

    def __init__(self, state_pick="closed", vis_pick="visible", p=0.95):
        self.state_pick, self.vis_pick, self.p, self.prompts = state_pick, vis_pick, p, []

    def decide(self, image, state, instructions, choices):
        self.prompts.append(state)
        pick = self.vis_pick if "VISQ" in state else self.state_pick
        probs = {c: (self.p if c == pick else (1 - self.p) / (len(choices) - 1)) for c in choices}
        return {"choice": pick, "probabilities": probs, "confidence": probs[pick]}


def spec(step="s05", obs=True, vis=False, ref_label="ref", region=None, state="STATEQ: 영역의 상태만 본다", choices=None):
    d = {"spec_version": "verification_spec/1", "spec_id": f"t.{step}", "procedure_id": "nespresso_coffee", "step_id": step,
         "verifier_type": "focus_area_choice", "trigger": "user_check", "detector": {"input_max_edge": 1024},
         "reference_object": {"label": ref_label, "min_score": 0.3},
         "focus_area": {"frame": "reference", "box": region or {"x": [0.0, 1.0], "y": [-1.2, -0.2]}, "min_visible_fraction": 0.5,
                        "source_max_edge": 2048},
         "question": {"state": state},
         "choices": choices or [{"id": "closed", "description": "닫힘", "evidence": "COMPLETE_EVIDENCE"},
                                {"id": "open", "description": "열림", "evidence": "INCOMPLETE_EVIDENCE"},
                                {"id": "partly", "description": "중간", "evidence": "INCOMPLETE_EVIDENCE"},
                                {"id": "not_visible", "description": "판단 불가", "evidence": "UNKNOWN"}],
         "confidence_policy": {"complete_min_prob": 0.8, "complete_min_margin": None, "incomplete_min_prob": None},
         "model": {"provider": "fake", "max_edge": 256}}
    if obs:
        d["observability"] = {"reference_edge_margin": 0.005, "min_region_visible_fraction": 0.95}
        if vis:
            d["observability"]["visibility_question"] = {
                "state": "VISQ: 영역이 보이는지만", "min_prob": 0.6,
                "choices": [{"id": "visible", "description": "전체가 보임", "observable": True},
                            {"id": "cut", "description": "잘림", "observable": False},
                            {"id": "absent", "description": "없음", "observable": False}]}
    return VerificationSpec.from_dict(d)


def loader(src, max_edge):
    with Image.open(io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else src) as im:
        return im.convert("RGB")


def run(sp, ref_box, model=None, step="s05"):
    model = model or Model()
    det = Det(ref_box, (sp.reference_object or {}).get("label"))
    v = build_verifier(sp, det, choice_model=model, image_loader=loader)
    r = v.assess(PROC.step(step), ImageSample("x", step, img_bytes(), "UNKNOWN"))
    return r.label, v.last, model


FULL = (100, 500, 500, 950)          # 기준 물체가 화면 안 + 위쪽 required region(높이 0.2–1.2 rw)도 화면 안


class ObservabilityGateTests(unittest.TestCase):
    def test_required_region_fully_visible_passes(self):
        lab, ev, m = run(spec(), FULL)
        self.assertEqual((lab, ev["rule"]), ("COMPLETE_EVIDENCE", "complete_choice"))
        self.assertEqual(ev["observability"]["required_region_visible_fraction"], 1.0)
        self.assertGreater(ev["observability"]["reference_edge_margin_min"], 0.005)

    def test_reference_touching_edge_is_unknown_without_model_call(self):
        lab, ev, m = run(spec(), (100, 0, 500, 700))                     # 기준 box가 위 경계에 닿음 (잘린 기준)
        self.assertEqual((lab, ev["rule"]), ("UNKNOWN", "reference_not_fully_in_frame"))
        self.assertEqual(m.prompts, [])                                   # state를 묻지 않는다

    def test_required_region_clipped_is_unknown(self):
        lab, ev, _ = run(spec(), (100, 400, 500, 900))                    # region y: 900−1.2*400=420 … 820 → 화면 안
        self.assertEqual(lab, "COMPLETE_EVIDENCE")
        lab, ev, _ = run(spec(region={"x": [0.0, 1.0], "y": [-2.4, -0.2]}), (100, 400, 500, 900))   # 위쪽이 화면 밖
        self.assertEqual((lab, ev["rule"]), ("UNKNOWN", "required_region_not_fully_in_frame"))
        self.assertLess(ev["observability"]["required_region_visible_fraction"], 0.95)

    def test_reference_detected_but_required_region_outside_frame(self):
        """머신(기준)은 검출됐지만 판단 영역(헤드)은 화면 밖: '기준 검출 = 영역 보임'이 아니다."""
        lab, ev, m = run(spec(region={"x": [0.0, 1.0], "y": [-3.0, -2.0]}), (100, 600, 500, 990 - 10))
        self.assertEqual(lab, "UNKNOWN")
        self.assertIn(ev["rule"], ("required_region_not_fully_in_frame", "focus_area_out_of_frame"))
        self.assertEqual(m.prompts, [])

    def test_state_mapping_closed_only_complete(self):
        for pick, want in (("closed", "COMPLETE_EVIDENCE"), ("open", "INCOMPLETE_EVIDENCE"),
                           ("partly", "INCOMPLETE_EVIDENCE"), ("not_visible", "UNKNOWN")):
            self.assertEqual(run(spec(), FULL, Model(state_pick=pick))[0], want, pick)
        self.assertEqual(run(spec(), FULL, Model(state_pick="closed", p=0.7))[0], "UNKNOWN")     # 확신 부족 → UNKNOWN

    def test_semantic_visibility_question(self):
        lab, ev, m = run(spec(vis=True), FULL, Model(vis_pick="cut"))
        self.assertEqual((lab, ev["rule"]), ("UNKNOWN", "required_region_not_observable"))
        self.assertEqual(len(m.prompts), 1)                               # state 질문 전에 멈춤
        lab, ev, m = run(spec(vis=True), FULL, Model(vis_pick="visible"))
        self.assertEqual(lab, "COMPLETE_EVIDENCE")
        self.assertEqual(ev["visibility_decision"]["top1"], "visible")

    def test_step_wording_does_not_enter_neutral_prompt(self):
        s05, s12 = spec("s05"), spec("s12")
        p05 = build_prompt(s05, PROC.step("s05"))[0]
        p12 = build_prompt(s12, PROC.step("s12"))[0]
        self.assertEqual(p05, p12)                                        # 같은 이미지 → 같은 visual state 질문
        self.assertNotIn(PROC.step("s05").instruction, p05)
        a = run(s05, FULL, Model(), "s05")[1]["decision"]["probabilities"]
        b = run(s12, FULL, Model(), "s12")[1]["decision"]["probabilities"]
        self.assertEqual(a, b)

    def test_visibility_failure_guidance(self):
        """기준이 잘리면 영역을 그리지 않고, 판단 영역이 덜 보이면 영역 + '충분히 보이도록' 안내 (COMPLETE 없음)."""
        from whatnext.guidance import build_guidance, compose_message
        lab, ev, _ = run(spec(), (100, 0, 500, 700))
        g = build_guidance(spec(), ev, "UNKNOWN")
        self.assertEqual((g["focus_region"], g["hint"]), (None, "SHOW_REQUIRED_REGION"))
        self.assertEqual(compose_message(g, "헤드"), "확인 영역이 카메라에 충분히 보이도록 맞춰 주세요.")
        lab, ev, _ = run(spec(region={"x": [0.0, 1.0], "y": [-2.4, -0.2]}), (100, 400, 500, 900))
        g = build_guidance(spec(), ev, "UNKNOWN")
        self.assertEqual(g["hint"], "SHOW_REQUIRED_REGION")
        self.assertIsNotNone(g["focus_region"])

    def test_metrics_function(self):
        m = observability_metrics((0, 10, 50, 90), (0, -20, 50, 20), (100, 100))
        self.assertEqual(m["reference_edge_margin_min"], 0.0)
        self.assertEqual(m["required_region_visible_fraction"], 0.5)

    def test_spec_validation(self):
        with self.assertRaises(SpecError):
            VerificationSpec.from_dict({**self._base(), "observability": {"bogus": 1}})
        with self.assertRaises(SpecError):
            VerificationSpec.from_dict({**self._base(), "observability": {"visibility_question": {
                "choices": [{"id": "a", "description": "a", "observable": True}, {"id": "b", "description": "b", "observable": True}]}}})

    def _base(self):
        return {"spec_version": "verification_spec/1", "verifier_type": "focus_area_choice", "reference_object": {"label": "r"},
                "focus_area": {"frame": "reference", "box": {"x": [0, 1], "y": [-1, 0]}},
                "choices": [{"id": "c", "description": "c", "evidence": "COMPLETE_EVIDENCE"},
                            {"id": "i", "description": "i", "evidence": "INCOMPLETE_EVIDENCE"}], "model": {"provider": "x"}}

    def test_s04_without_observability_unchanged(self):
        s04 = VerificationSpec.load(V2 / "data/verification_specs/nespresso_coffee/prototype/s04.json")
        self.assertIsNone(s04.observability)
        m = Model(state_pick="complete")
        det = Det((100, 0, 500, 700), "coffee machine")                   # 경계에 닿아도 s04는 gate 없음 (기존 동작)
        v = build_verifier(s04, det, choice_model=m, image_loader=loader)
        r = v.assess(PROC.step("s04"), ImageSample("x", "s04", img_bytes(), "UNKNOWN"))
        self.assertNotIn("observability", v.last)
        self.assertEqual(r.label, "COMPLETE_EVIDENCE")
        self.assertTrue(m.prompts[0].startswith("작업 단계: "))            # s04 prompt는 기존 Step 지시문 형식 그대로

    def test_generic_fake_port_example(self):
        """다른 장비: 포트 영역이 충분히 보이는가 → 케이블 연결됨/안 됨. core 변경 없이 spec만."""
        choices = [{"id": "plugged", "description": "케이블이 꽂혀 있다", "evidence": "COMPLETE_EVIDENCE"},
                   {"id": "empty", "description": "포트가 비어 있다", "evidence": "INCOMPLETE_EVIDENCE"},
                   {"id": "not_visible", "description": "포트가 안 보인다", "evidence": "UNKNOWN"}]
        sp = spec(ref_label="router", region={"x": [0.05, 0.25], "y": [-0.4, -0.1]}, state="STATEQ: 포트 상태만", choices=choices, vis=True)
        sp = VerificationSpec.from_dict({**{k: getattr(sp, k) for k in ("verifier_type", "reference_object", "focus_area",
                                                                        "confidence_policy", "model", "question", "observability",
                                                                        "trigger", "detector")},
                                         "spec_version": "verification_spec/1", "spec_id": "t.port", "procedure_id": "nespresso_coffee",
                                         "step_id": "s05", "choices": list(sp.choices)})
        self.assertEqual(run(sp, (100, 300, 500, 600), Model(state_pick="plugged"))[0], "COMPLETE_EVIDENCE")
        self.assertEqual(run(sp, (100, 300, 500, 600), Model(state_pick="plugged", vis_pick="cut"))[0], "UNKNOWN")
        self.assertEqual(run(sp, (0, 300, 500, 600), Model(state_pick="plugged"))[1]["rule"], "reference_not_fully_in_frame")


class HeadClosedCandidateSpecTests(unittest.TestCase):
    """candidate s05/s12 spec: 같은 전략·같은 질문·CLOSED만 COMPLETE·observability gate 포함 (prototype 폴더에는 아직 없음)."""

    def load(self, step):
        p = V2 / f"data/verification_specs/nespresso_coffee/candidates/{step}.head_closed.visibility_gated.json"
        if not p.exists():
            self.skipTest("candidate spec 없음")
        return VerificationSpec.load(p)

    def test_s05_s12_share_strategy_and_closed_only_complete(self):
        a, b = self.load("s05"), self.load("s12")
        for k in ("verifier_type", "focus_area", "choices", "confidence_policy", "question", "observability", "model"):
            self.assertEqual(getattr(a, k), getattr(b, k), k)
        self.assertEqual([c["id"] for c in a.choices if c["evidence"] == "COMPLETE_EVIDENCE"], ["fully_closed"])
        self.assertEqual(a.observability["reference_edge_margin"], 0.005)
        self.assertEqual(a.observability["min_region_visible_fraction"], 0.95)
        self.assertNotIn(PROC.step("s05").instruction, a.question["state"])
        proto = V2 / "data/verification_specs/nespresso_coffee/prototype"
        self.assertFalse(any("head_closed" in p.name for p in proto.glob("*.json")))     # 승격 전: prototype에 없음

    def test_candidate_mapping_with_fake_model(self):
        sp = self.load("s05")
        for pick, want in (("fully_closed", "COMPLETE_EVIDENCE"), ("open", "INCOMPLETE_EVIDENCE"),
                           ("partly_open", "INCOMPLETE_EVIDENCE"), ("hand_on_head", "UNKNOWN"), ("not_visible", "UNKNOWN")):
            det = Det((100, 500, 500, 950), "coffee machine")
            v = build_verifier(sp, det, choice_model=Model(state_pick=pick), image_loader=loader)
            self.assertEqual(v.assess(PROC.step("s05"), ImageSample("x", "s05", img_bytes(), "UNKNOWN")).label, want, pick)
        det = Det((100, 0, 500, 950), "coffee machine")                    # 기준이 위 경계에서 잘림 → UNKNOWN
        v = build_verifier(sp, det, choice_model=Model(state_pick="fully_closed"), image_loader=loader)
        self.assertEqual(v.assess(PROC.step("s05"), ImageSample("x", "s05", img_bytes(), "UNKNOWN")).label, "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
