"""Step capability (AUTO_VERIFY / ASSISTED_MANUAL / MANUAL_ONLY) + Target-Only guidance + locate + 다른 장비 fake config."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))
sys.path.insert(0, str(V2 / "tests"))

from test_performer import CUP_IN, REF, SKILL_FILE, FakeDetector, goto, image_bytes, make  # noqa: E402
from whatnext.gdino_detector import Detection  # noqa: E402
from whatnext.performer import (ApprovedSkill, PerformerService, SkillError, coverage, _frame_loader)  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import VerificationSpec  # noqa: E402
from whatnext.verifiers.focus_area_choice import build_prompt  # noqa: E402
from whatnext.verifiers.router import SpecRegistry, StepCheckService  # noqa: E402

SKILL = json.loads(SKILL_FILE.read_text(encoding="utf-8"))
PROC_FILE = V2.parent / SKILL["procedure"]


def write_skill(tmp, **changes):
    d = json.loads(json.dumps(SKILL))
    for sid, b in changes.get("steps", {}).items():
        if b is None:
            d["steps"].pop(sid)
        else:
            d["steps"][sid] = b
    p = Path(tmp) / "skill.json"
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return p


class CapabilityMatrixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_all_12_steps_have_explicit_capability(self):
        skill = ApprovedSkill.load(SKILL_FILE)
        proc = load_procedure(PROC_FILE)
        self.assertEqual(len(proc.steps), 12)
        self.assertEqual(set(SKILL["steps"]), {s.step_id for s in proc.steps})               # 누락 Step 없음
        for st in skill.steps:
            self.assertIn(st.capability, ("AUTO_VERIFY", "ASSISTED_MANUAL", "MANUAL_ONLY"))
            if st.capability == "AUTO_VERIFY":
                self.assertTrue(st.verification_spec_id and st.strategy)
            else:
                self.assertIsNone(st.verification_spec_id)
                self.assertTrue(st.capability_reason)
                self.assertTrue(st.completion_criteria)
        self.assertEqual({s.step_id for s in skill.steps if s.capability == "AUTO_VERIFY"} >= {"s01", "s04"}, True)
        self.assertEqual(next(s for s in skill.steps if s.step_id == "s06").capability, "ASSISTED_MANUAL")  # s06 실패 결론 유지

    @unittest.skipUnless((Path(__file__).resolve().parents[1] / "data/skills/reference_frames/nespresso_coffee/s01.jpg").is_file(), "시연 레슨의 실제 사진(reference_frames)은 git에 없음 — AI 담당 PC에서만 실행")
    def test_coverage_metrics(self):
        cov = coverage(ApprovedSkill.load(SKILL_FILE))
        self.assertEqual(cov["n_steps"], 12)
        self.assertEqual(sum(cov["counts"].values()), 12)
        for k in ("auto_verification_coverage", "assisted_coverage", "manual_only_coverage", "target_guidance_coverage",
                  "reference_guidance_coverage"):
            self.assertTrue(0.0 <= cov[k] <= 1.0, k)
        self.assertEqual(cov["reference_guidance_coverage"], 1.0)           # 12 Step 모두 전수자 완료 장면

    def test_auto_verify_without_spec_fails(self):
        with self.assertRaisesRegex(SkillError, "AUTO_VERIFY인데 verification_spec_id"):
            ApprovedSkill.load(write_skill(self.tmp, steps={"s05": {"capability": "AUTO_VERIFY"}}))

    def test_manual_only_without_reason_fails(self):
        with self.assertRaisesRegex(SkillError, "MANUAL_ONLY에는 이유"):
            ApprovedSkill.load(write_skill(self.tmp, steps={"s08": {"capability": "MANUAL_ONLY"}}))

    def test_missing_capability_fails(self):
        with self.assertRaisesRegex(SkillError, "capability 누락"):
            ApprovedSkill.load(write_skill(self.tmp, steps={"s07": None}))       # spec 없음 ≠ 자동 MANUAL

    def test_assisted_without_reason_fails_and_spec_on_non_auto_fails(self):
        with self.assertRaisesRegex(SkillError, "ASSISTED_MANUAL에는"):
            ApprovedSkill.load(write_skill(self.tmp, steps={"s07": {"capability": "ASSISTED_MANUAL"}}))
        with self.assertRaisesRegex(SkillError, "verification_spec_id가 있다"):
            ApprovedSkill.load(write_skill(self.tmp, steps={"s04": {"capability": "ASSISTED_MANUAL", "capability_reason": "x",
                                                                     "verification_spec_id": "nespresso_coffee.s04.focus_area_choice.v1"}}))

    def test_trigger_mode_not_part_of_capability(self):
        with self.assertRaisesRegex(SkillError, "trigger"):
            ApprovedSkill.load(write_skill(self.tmp, steps={"s01": {**SKILL["steps"]["s01"], "trigger_mode": "HANDHELD_AUTO"}}))
        # 같은 AUTO_VERIFY Step을 어떤 trigger mode로 불러도 같은 verifier 경로·같은 결과
        service, det, _ = make()
        sess = service.start_session("nespresso_coffee")
        det.scene = [Detection("coffee machine", 0.5, REF), Detection("cup", 0.8, CUP_IN)]
        res = {m: sess.request_check(image_bytes(), {"check_mode": m})["status"] for m in ("MANUAL_TRIGGER", "STRICT_AUTO", "HANDHELD_AUTO")}
        self.assertEqual(set(res.values()), {"COMPLETE"})
        self.assertNotIn("trigger_mode", sess.view()["step"])

    @unittest.skipUnless((Path(__file__).resolve().parents[1] / "data/skills/reference_frames/nespresso_coffee/s01.jpg").is_file(), "시연 레슨의 실제 사진(reference_frames)은 git에 없음 — AI 담당 PC에서만 실행")
    def test_view_and_confirm_by_capability(self):
        service, _, _ = make()
        sess = service.start_session("nespresso_coffee")
        v = sess.view()
        self.assertEqual((v["capability"], v["step"]["confirm_kind"], v["step_mode"]), ("AUTO_VERIFY", None, "AUTO_CHECK"))
        sess.next()
        v = sess.view()
        self.assertEqual((v["capability"], v["step"]["confirm_kind"], v["step_mode"]), ("ASSISTED_MANUAL", "CRITERIA_CHECK", "MANUAL"))
        self.assertTrue(v["step"]["reference_image_url"] and v["step"]["target"]["locatable"])
        self.assertIn("완료 기준", v["manual_notice"])
        v = sess.manual_confirm()
        self.assertEqual((v["manual_confirmed"], v["last_check_result"]), (True, None))       # AI 판정 아님

    def test_new_verifier_routing_is_generic(self):
        """새 Step을 AUTO_VERIFY로 올릴 때 코드 분기 없이 spec만 추가하면 된다."""
        cand = V2 / "data/verification_specs/nespresso_coffee/candidates"
        files = sorted(cand.glob("s11.*.json"))
        if not files:
            self.skipTest("candidate spec 없음")
        reg_dir = Path(self.tmp) / "specs"
        shutil.copytree(V2 / "data/verification_specs/nespresso_coffee/prototype", reg_dir)
        shutil.copy(files[-1], reg_dir / "s11.json")
        spec = VerificationSpec.load(reg_dir / "s11.json")
        d = json.loads(json.dumps(SKILL))
        d["verification_spec_dir"] = str(reg_dir)
        d["steps"]["s11"] = {"capability": "AUTO_VERIFY", "verification_spec_id": spec.spec_id,
                             "target": {"region": "head_holder_area"}}
        p = Path(self.tmp) / "k.json"
        p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        skill = ApprovedSkill.load(p, registry=SpecRegistry.from_dir(reg_dir))
        st = next(s for s in skill.steps if s.step_id == "s11")
        self.assertEqual((st.capability, st.strategy), ("AUTO_VERIFY", "focus_area_choice"))

    def test_neutral_prompt_option_keeps_s04_prompt(self):
        proc = load_procedure(PROC_FILE)
        s04 = VerificationSpec.load(V2 / "data/verification_specs/nespresso_coffee/prototype/s04.json")
        state, _, _ = build_prompt(s04, proc.step("s04"))
        self.assertTrue(state.startswith("작업 단계: " + proc.step("s04").instruction))          # 기존 prompt 그대로
        d = json.loads((V2 / "data/verification_specs/nespresso_coffee/prototype/s04.json").read_text(encoding="utf-8"))
        d["question"] = {"state": "관찰 대상: 영역 상태"}
        state2, _, _ = build_prompt(VerificationSpec.from_dict(d), proc.step("s04"))
        self.assertTrue(state2.startswith("관찰 대상: 영역 상태"))
        self.assertNotIn(proc.step("s04").instruction, state2)


class TargetOnlyCheckTests(unittest.TestCase):
    def setUp(self):
        self.service, self.det, self.model = make()
        self.sess = self.service.start_session("nespresso_coffee")

    def test_no_cup_other_object_detected_has_no_bbox_or_arrow(self):
        """실제 iPhone False Guidance 재현: 컵 없음 + 다른 물체가 cup 후보 (zone 밖)."""
        self.det.scene = [Detection("coffee machine", 0.5, REF), Detection("cup", 0.54, (420, 100, 560, 240))]
        r = self.sess.request_check(image_bytes())
        g = r["guidance"]
        self.assertEqual(r["status"], "INCOMPLETE")                                    # COMPLETE 아님
        self.assertEqual((g["detected_region"], g["arrow"], g["correction"]), (None, None, None))
        self.assertIsNotNone(g["target_region"])
        self.assertEqual(g["message"], "컵을 표시된 영역에 놓아 주세요.")
        self.assertNotIn("debug", g)
        dbg = self.sess.request_check(image_bytes(), {"debug": True})["guidance"]["debug"]
        self.assertEqual(dbg["raw_detections"][1]["label"], "cup")                   # debug에서만 raw box
        self.assertEqual(dbg["legacy_direction"]["basis"], "highest_score_candidate_UNSAFE")

    def test_target_region_same_with_or_without_cup(self):
        self.det.scene = [Detection("coffee machine", 0.5, REF)]
        a = self.sess.request_check(image_bytes())["guidance"]["target_region"]
        self.det.scene = [Detection("coffee machine", 0.5, REF), Detection("cup", 0.8, CUP_IN)]
        b = self.sess.request_check(image_bytes())["guidance"]["target_region"]
        key = ("x", "y", "width", "height")
        self.assertEqual([a[k] for k in key], [b[k] for k in key])
        loc = self.sess.locate(image_bytes())["guidance"]["target_region"]              # 검증 전 locate도 같은 영역
        self.assertEqual([loc[k] for k in key], [a[k] for k in key])

    def test_locate_assisted_manual_semantic_and_missing_reference(self):
        goto(self.sess, "s02")
        self.det.scene = [Detection("coffee machine", 0.5, REF)]
        r = self.sess.locate(image_bytes(), {"step_id": "s02"})
        g = r["guidance"]
        self.assertEqual((r["status"], r["verdict"], g["kind"]), ("TARGET_ONLY", None, "TARGET_REGION"))
        self.assertEqual((g["target_region"]["basis"]["source"], g["target_region"]["label"]), ("FOCUS_AREA", "레버"))
        self.assertEqual((g["detected_region"], g["arrow"]), (None, None))
        self.assertEqual(self.model.calls, 0)                                          # 모델 호출 없음 (검증 아님)
        self.det.scene = []
        g = self.sess.locate(image_bytes())["guidance"]
        self.assertEqual((g["hint"], g["target_region"]), ("SHOW_REFERENCE", None))     # 기준이 없으면 영역을 지어내지 않음
        goto(self.sess, "s03")
        g = self.sess.locate(image_bytes())["guidance"]
        self.assertEqual((g["hint"], g["target_region"]), ("SEMANTIC_TARGET", None))
        self.assertIn("캡슐 용기", g["message"])

    def test_locate_does_not_change_step_state(self):
        self.det.scene = [Detection("coffee machine", 0.5, REF)]
        v0 = self.sess.view()["view_version"]
        self.sess.locate(image_bytes())
        self.assertEqual((self.sess.view()["view_version"], self.sess.last_check_result), (v0, None))


# ---------------------------------------------------------------- 다른 장비: core 변경 없이 config만
def fake_procedure(tmp, pid, steps):
    d = {"procedure_id": pid, "version": "0.1", "title": pid, "status": "draft", "source": {}, "steps": []}
    for i, (sid, instr, target, complete) in enumerate(steps, 1):
        d["steps"].append({"step_id": sid, "order": i, "instruction": instr, "visual_target": target,
                           "criteria": {"complete": complete},
                           "verification": {"type": "static_state", "temporal_type": "instant", "visually_verifiable": True,
                                            "sampling": {"mode": "periodic", "hz": 1.0}}})
    p = Path(tmp) / f"{pid}.json"
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return p


def fake_skill(tmp, pid, proc_path, targets, steps):
    reg = Path(tmp) / "empty_specs"
    reg.mkdir(exist_ok=True)
    d = {"schema_version": "approved_skill/1", "skill_id": pid, "procedure": str(proc_path), "verification_spec_dir": str(reg),
         "targets": targets, "steps": steps}
    p = Path(tmp) / f"{pid}.skill.json"
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return ApprovedSkill.load(p, root=Path(tmp).anchor)


class OtherDeviceConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def run_locate(self, skill, ref_label, ref_box):
        det = FakeDetector()
        det.scene = [Detection(ref_label, 0.8, ref_box)]
        from PIL import Image

        def open_rgb(src, max_edge):
            with Image.open(src) as im:
                return im.convert("RGB")
        svc = StepCheckService(skill.registry, det, image_loader=_frame_loader(open_rgb))
        sess = PerformerService({skill.skill_id: skill}, svc).start_session(skill.skill_id)
        return sess, det

    def test_raspberry_pi_wire_to_port(self):
        proc = fake_procedure(self.tmp, "rpi_gpio", [
            ("p1", "점퍼선을 GPIO 핀 헤더의 지정된 핀에 연결한다.", {"name": "GPIO 핀 헤더", "where": "보드 오른쪽 위 가장자리"},
             ["점퍼선이 지정된 핀에 꽂혀 있다"]),
            ("p2", "전원 케이블을 연결한다.", {"name": "USB-C 전원 포트", "where": "보드 왼쪽 아래"}, ["전원 LED가 켜져 있다"])])
        skill = fake_skill(self.tmp, "rpi_gpio", proc,
                           {"gpio_header": {"source": "APPROVED_STATIC_TARGET", "frame": "reference", "reference_object": "circuit board",
                                            "box": {"x": [0.55, 0.98], "y": [-0.95, -0.80]}},
                            "power_port": {"source": "APPROVED_STATIC_TARGET", "frame": "reference", "reference_object": "circuit board",
                                           "box": {"x": [0.02, 0.18], "y": [-0.20, -0.02]}}},
                           {"p1": {"capability": "ASSISTED_MANUAL", "target": {"region": "gpio_header", "label": "GPIO 핀"},
                                   "capability_reason": "핀 하나 단위 접촉은 현재 해상도로 확인 불가 — 핀 헤더 위치 안내"},
                            "p2": {"capability": "ASSISTED_MANUAL", "target": {"region": "power_port"},
                                   "capability_reason": "LED 상태 verifier 미구현"}})
        sess, det = self.run_locate(skill, "circuit board", (100, 300, 500, 700))
        g = sess.locate(image_bytes())["guidance"]
        t = g["target_region"]
        self.assertEqual((t["basis"]["source"], t["label"], g["detected_region"], g["arrow"]), ("APPROVED_STATIC_TARGET", "GPIO 핀", None, None))
        self.assertAlmostEqual(t["x"], (100 + 0.55 * 400) / 600, places=3)
        self.assertEqual(det.calls[-1], ("circuit board",))                              # 움직이는 전선 검출 없음
        self.assertEqual(coverage(skill)["counts"]["ASSISTED_MANUAL"], 2)

    def test_ethernet_port(self):
        proc = fake_procedure(self.tmp, "router_lan", [
            ("e1", "랜 케이블을 1번 이더넷 포트에 꽂는다.", {"name": "이더넷 포트 1", "where": "공유기 뒷면 왼쪽"},
             ["랜 케이블이 1번 포트에 꽂혀 있다"])])
        skill = fake_skill(self.tmp, "router_lan", proc,
                           {"lan1": {"source": "APPROVED_STATIC_TARGET", "frame": "reference", "reference_object": "router",
                                     "box": {"x": [0.05, 0.22], "y": [-0.35, -0.05]}}},
                           {"e1": {"capability": "ASSISTED_MANUAL", "target": {"region": "lan1"},
                                   "capability_reason": "포트 점유 상태 verifier 미검증 — 포트 위치 안내"}})
        sess, _ = self.run_locate(skill, "router", (50, 400, 550, 600))
        g = sess.locate(image_bytes())["guidance"]
        self.assertEqual((g["target_region"]["label"], g["target_region"]["basis"]["reference_object"]), ("이더넷 포트 1", "router"))
        self.assertIn("이더넷 포트 1", g["message"])


class JsTargetOnlyTests(unittest.TestCase):
    def test_node_target_only_logic(self):
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node 없음")
        r = subprocess.run([node, "--test", str(V2 / "tests/js/target_only.test.js")], capture_output=True, text=True,
                           encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
