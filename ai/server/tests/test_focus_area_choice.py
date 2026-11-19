"""FocusAreaChoiceVerifier — detector·choice model을 fake로 바꿔 GPU·서버 없이 검증."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))

from whatnext.benchmark import ImageSample  # noqa: E402
from whatnext.gdino_detector import Detection  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import (FocusAreaChoiceVerifier, SpatialRelationVerifier, SpecError,  # noqa: E402
                                   VerificationSpec, build_verifier)
from whatnext.verifiers.choice_models import D1ChoiceModel, InvalidChoice  # noqa: E402
from whatnext.verifiers.focus_area_choice import apply_policy  # noqa: E402
from whatnext.verifiers.router import SpecRegistry, StepCheckService  # noqa: E402

PROC = load_procedure(V2 / "data/procedures/nespresso_coffee.v2.json")
C, I, U = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN"
REF = (100, 400, 500, 900)            # source 좌표 (600x1000 이미지, detector 입력도 같은 크기)


def choices(ok="complete", bad="incomplete"):
    return [{"id": ok, "description": "기준 상태", "evidence": C},
            {"id": bad, "description": "기준과 다름", "evidence": I},
            {"id": "in_progress", "description": "조작 중", "evidence": I},
            {"id": "not_visible", "description": "확인 불가", "evidence": U}]


def spec_dict(reference="R", step="s04", ch=None, policy=None, box=None, frame="reference", trigger="user_check"):
    d = {"spec_version": "verification_spec/1", "spec_id": f"t.{step}", "procedure_id": "proc", "step_id": step,
         "verifier_type": "focus_area_choice", "trigger": trigger,
         "focus_area": {"frame": frame, "box": box or {"x": [0.2, 0.8], "y": [-0.9, -0.3]}, "description": "확인 영역"},
         "choices": ch or choices(), "model": {"provider": "fake", "max_edge": 256},
         "confidence_policy": policy or {"complete_min_prob": 0.85, "complete_min_margin": None, "incomplete_min_prob": None}}
    if frame == "reference":
        d["reference_object"] = {"label": reference, "min_score": 0.3}
        d["detection_groups"] = {"base": [reference]}
    return d


class FakeDetector:
    def __init__(self, dets):
        self.dets, self.calls = dets, []

    def detect(self, image, labels):
        self.calls.append(tuple(labels))
        return self.dets, 3.0


class FakeChoice:
    def __init__(self, probs):
        self.probs, self.calls = probs, []

    def decide(self, image, state, instructions, criteria):
        self.calls.append({"size": image.size, "state": state, "instructions": instructions, "criteria": criteria})
        top = max(self.probs, key=self.probs.get)
        return {"choice": top, "probabilities": dict(self.probs), "confidence": self.probs[top]}


LOADER = lambda p, e: Image.new("RGB", (600, 1000), "gray")  # noqa: E731


def assess(sd, dets, probs, step="s04"):
    model = FakeChoice(probs)
    v = build_verifier(VerificationSpec.from_dict(sd), FakeDetector(dets), choice_model=model, image_loader=LOADER)
    r = v.assess(PROC.step(step), ImageSample("x", step, Path("x.jpg"), C))
    return v, r, model


P = lambda c, i, g, n: {"complete": c, "incomplete": i, "in_progress": g, "not_visible": n}  # noqa: E731


class PolicyTests(unittest.TestCase):
    def test_policy(self):
        ch, pol = choices(), {"complete_min_prob": 0.85, "complete_min_margin": 0.3, "incomplete_min_prob": 0.6}
        self.assertEqual(apply_policy(P(.9, .05, .03, .02), ch, pol)[:2], (C, "complete_choice"))
        self.assertEqual(apply_policy(P(.8, .1, .05, .05), ch, pol)[:2], (U, "complete_low_probability"))
        self.assertEqual(apply_policy(P(.5, .4, .05, .05), ch, None)[:2], (C, "complete_choice"))      # B: 정책 없음
        self.assertEqual(apply_policy(P(.05, .4, .35, .2), ch, pol)[:2], (I, "incomplete_choice"))     # 0.4+0.35 ≥ 0.6
        self.assertEqual(apply_policy(P(.3, .32, .1, .28), ch, pol)[:2], (U, "incomplete_low_probability"))
        self.assertEqual(apply_policy(P(.1, .1, .1, .7), ch, pol)[:2], (U, "unknown_choice"))
        _, _, d = apply_policy(P(.9, .05, .03, .02), ch, {"complete_min_margin": 0.9})
        self.assertAlmostEqual(d["margin"], 0.85)

    def test_policy_never_creates_complete(self):
        ch = choices()
        for probs in (P(.1, .6, .2, .1), P(.1, .2, .1, .6), P(.3, .3, .35, .05)):
            for pol in (None, {"complete_min_prob": 0.0, "incomplete_min_prob": 0.99}):
                self.assertNotEqual(apply_policy(probs, ch, pol)[0], C)


class VerifierTests(unittest.TestCase):
    def test_crop_prompt_and_decision(self):
        v, r, m = assess(spec_dict(), [Detection("R", 0.5, REF)], P(.9, .05, .03, .02))
        self.assertEqual(r.label, C)
        # Focus Area = ref 기준 x 0.2–0.8, y −0.9–−0.3 (ref 폭 400, 아랫변 900) → (180, 540, 420, 780)
        self.assertEqual(v.last["focus_area_px"], [180.0, 540.0, 420.0, 780.0])
        self.assertEqual(m.calls[0]["size"], (240, 240))
        st = PROC.step("s04")
        self.assertIn(st.instruction, m.calls[0]["state"])
        self.assertIn(st.criteria.complete[0], m.calls[0]["state"])
        self.assertEqual(list(m.calls[0]["criteria"]), ["complete", "incomplete", "in_progress", "not_visible"])
        for k in ("verifier_type", "trigger", "reference_bbox", "reference_confidence", "focus_area_px", "decision",
                  "base_result", "final_result", "rule", "reason", "latency_ms"):
            self.assertIn(k, v.last)

    def test_reference_missing_is_unknown_without_model_call(self):
        for dets in ([], [Detection("R", 0.2, REF)], [Detection("other", 0.9, REF)]):
            v, r, m = assess(spec_dict(), dets, P(.9, .05, .03, .02))
            self.assertEqual((r.label, v.last["rule"]), (U, "reference_not_confident"))
            self.assertEqual(m.calls, [])            # 전체 이미지 fallback 없음

    def test_focus_area_out_of_frame_is_unknown(self):
        v, r, m = assess(spec_dict(box={"x": [1.2, 1.8], "y": [-0.9, -0.3]}), [Detection("R", 0.5, REF)], P(.9, .05, .03, .02))
        self.assertEqual((r.label, v.last["rule"]), (U, "focus_area_out_of_frame"))
        self.assertEqual(m.calls, [])

    def test_conservative_complete(self):
        _, r, _ = assess(spec_dict(), [Detection("R", 0.5, REF)], P(.8, .15, .03, .02))
        self.assertEqual(r.label, U)
        _, r, _ = assess(spec_dict(), [Detection("R", 0.5, REF)], P(.1, .1, .75, .05))
        self.assertEqual(r.label, I)

    def test_generic_reuse_cable_port(self):
        """core 수정 없이 spec만: '케이블이 포트에 완전히 연결되었는가?' / Focus Area = port 주변."""
        ch = [{"id": "connected", "description": "케이블 커넥터가 포트에 끝까지 들어가 있다", "evidence": C},
              {"id": "not_connected", "description": "포트가 비어 있거나 커넥터가 덜 들어갔다", "evidence": I},
              {"id": "in_progress", "description": "손이 커넥터를 잡고 끼우는 중이다", "evidence": I},
              {"id": "not_visible", "description": "포트가 가려져 보이지 않는다", "evidence": U}]
        sd = spec_dict("ethernet port", "s01", ch, box={"x": [-0.5, 1.5], "y": [-1.5, 0.5]})
        model = FakeChoice({"connected": 0.95, "not_connected": 0.03, "in_progress": 0.01, "not_visible": 0.01})
        det = FakeDetector([Detection("ethernet port", 0.6, (250, 500, 350, 560))])
        v = build_verifier(VerificationSpec.from_dict(sd), det, choice_model=model, image_loader=LOADER)
        self.assertIsInstance(v, FocusAreaChoiceVerifier)
        self.assertEqual(v.assess(PROC.step("s01"), ImageSample("y", "s01", Path("y.jpg"), C)).label, C)
        self.assertEqual(det.calls[0], ("ethernet port",))
        self.assertEqual(list(model.calls[0]["criteria"]), ["connected", "not_connected", "in_progress", "not_visible"])

    def test_image_frame_needs_no_detector(self):
        sd = spec_dict(frame="image", box={"x": [0.25, 0.75], "y": [0.4, 0.8]})
        v, r, _ = assess(sd, [], P(.9, .05, .03, .02))
        self.assertEqual(r.label, C)
        self.assertEqual(v.detector.calls, [])

    def test_spec_validation(self):
        for bad in ({**spec_dict(), "choices": choices()[:1]},
                    {**spec_dict(), "choices": [c | {"evidence": I} for c in choices()]},          # COMPLETE choice 없음
                    {**spec_dict(), "choices": choices() + [choices()[0]]},                       # id 중복
                    {**spec_dict(), "focus_area": {"frame": "reference", "box": {"x": [0.8, 0.2], "y": [-1, 0]}}},
                    {**spec_dict(), "confidence_policy": {"complete_min_prob": 1.5}},
                    {**spec_dict(), "model": {}},
                    {k: v for k, v in spec_dict().items() if k not in ("reference_object", "detection_groups")}):
            with self.assertRaises(SpecError):
                VerificationSpec.from_dict(bad)
        with self.assertRaises(ValueError):
            build_verifier(VerificationSpec.from_dict(spec_dict()), FakeDetector([]))   # choice_model 없음

    def test_d1_choice_model_payload_and_parse(self):
        class Client:
            def systemone(self, payload):
                self.payload = payload
                return {"answers": {"step_check": {"type": "choice", "choice": "b", "probabilities": {"a": 0.3, "b": 0.7},
                                                   "confidence": 0.7}}}
        cl = Client()
        out = D1ChoiceModel(cl).decide(Image.new("RGB", (64, 64)), "S", "Q", {"a": "A", "b": "B"})
        self.assertEqual(out["choice"], "b")
        q = cl.payload["questions"]["step_check"]
        self.assertEqual((q["type"], q["criteria"], cl.payload["state"]), ("choice", {"a": "A", "b": "B"}, "S"))
        self.assertTrue(cl.payload["images"][0].startswith("data:image/jpeg;base64,"))
        cl.systemone = lambda p: {"answers": {"step_check": {"choice": "free text", "probabilities": {"a": 1.0}}}}
        with self.assertRaises(InvalidChoice):
            D1ChoiceModel(cl).decide(Image.new("RGB", (8, 8)), "S", "Q", {"a": "A", "b": "B"})


class RouterTests(unittest.TestCase):
    def test_prototype_registry_routes_s01_spatial_s04_focus(self):
        reg = SpecRegistry.from_dir(V2 / "data/verification_specs/nespresso_coffee/prototype")
        s04 = reg.get("nespresso_coffee", "s04")
        self.assertEqual((s04.verifier_type, s04.trigger), ("focus_area_choice", "user_check"))
        model = FakeChoice({c["id"]: (0.97 if c["evidence"] == C else 0.01) for c in s04.choices})
        ref_label = s04.reference_object["label"]
        s01 = reg.get("nespresso_coffee", "s01")
        det = FakeDetector([Detection(ref_label, 0.5, REF)])
        svc = StepCheckService(reg, det, image_loader=LOADER, choice_models={"d1": model})
        self.assertIsInstance(svc.verifier_for("nespresso_coffee", "s01"), SpatialRelationVerifier)
        self.assertIsInstance(svc.verifier_for("nespresso_coffee", "s04"), FocusAreaChoiceVerifier)
        r4 = svc.request_check("nespresso_coffee", PROC.step("s04"), ImageSample("b", "s04", Path("b.jpg"), C))
        self.assertEqual((r4.verifier_type, r4.label, r4.message_key, r4.auto_advance),
                         ("focus_area_choice", C, "check_complete", False))
        r1 = svc.request_check("nespresso_coffee", PROC.step("s01"), ImageSample("a", "s01", Path("a.jpg"), C))
        self.assertEqual((r1.verifier_type, r1.auto_advance), ("spatial_relation", False))
        self.assertEqual(s01.verifier_type, "spatial_relation")

    def test_missing_choice_model_and_continuous(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "a.json").write_text(json.dumps(spec_dict(step="s04")), encoding="utf-8")
        (tmp / "b.json").write_text(json.dumps(spec_dict(step="s06", trigger="continuous")), encoding="utf-8")
        svc = StepCheckService(SpecRegistry.from_dir(tmp), FakeDetector([]), image_loader=LOADER)
        with self.assertRaises(ValueError):
            svc.verifier_for("proc", "s04")
        self.assertIsNone(svc.request_check("proc", PROC.step("s06"), ImageSample("c", "s06", Path("c.jpg"), C)))


if __name__ == "__main__":
    unittest.main()
