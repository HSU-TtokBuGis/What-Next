"""D1EvidenceVerifier — 모델·서버·인터넷 없이 검증 (가짜 transport 주입)."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))

from PIL import Image  # noqa: E402

from whatnext.benchmark import ImageSample, VerifierUnavailable, evidence_metrics, run_evidence_benchmark  # noqa: E402
from whatnext.d1_verifier import (QUESTION, D1EvidenceVerifier, D1ServerClient, InvalidDecision,  # noqa: E402
                                     build_questions, build_state, decision_record, parse_decision)
from whatnext.procedure import load_procedure  # noqa: E402

PROC = load_procedure(V2 / "data/procedures/nespresso_coffee.v2.json")
C, I = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE"


def answer(choice, pc, conf=None):
    probs = {C: pc, I: round(1 - pc, 6)}
    return 200, {"answers": {QUESTION: {"choice": choice, "confidence": conf if conf is not None else max(probs.values()),
                                        "probabilities": probs}},
                 "usage": {"input_tokens": 300, "output_tokens": 0}}


class FakeTransport:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def __call__(self, url, payload, timeout_s):
        self.calls.append((url, payload, timeout_s))
        r = self.responses.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.img = self.tmp / "x.jpg"
        Image.new("RGB", (40, 30), (10, 200, 10)).save(self.img)

    def sample(self, sid="a", gt=C, step="s04"):
        return ImageSample(sid, step, self.img, gt)

    def verifier(self, *responses):
        t = FakeTransport(responses)
        return D1EvidenceVerifier(D1ServerClient("http://127.0.0.1:9", transport=t)), t


class ParseTests(Base):
    def test_complete_and_incomplete_with_probabilities(self):
        v, _ = self.verifier(answer(C, 0.83), answer(I, 0.1))
        r = v.assess(PROC.step("s04"), self.sample())
        self.assertEqual(r.label, C)
        d = json.loads(r.evidence)
        self.assertEqual((d["p_complete"], d["p_incomplete"], d["selected_probability"]), (0.83, 0.17, 0.83))
        self.assertAlmostEqual(d["margin"], 0.66, places=6)
        self.assertTrue(d["choice_matches_argmax"])
        r2 = v.assess(PROC.step("s04"), self.sample())
        self.assertEqual(r2.label, I)
        self.assertEqual(v.last_decision["p_incomplete"], 0.9)

    def test_choice_is_used_as_is_no_threshold(self):
        # 모델 choice가 argmax와 다르더라도 바꾸지 않고, 불일치만 기록한다
        rec = decision_record(I, None, {C: 0.6, I: 0.4})
        self.assertEqual(rec["choice"], I)
        self.assertFalse(rec["choice_matches_argmax"])

    def test_malformed_responses(self):
        bad = [
            {},                                                            # answers 없음
            {"answers": {}},                                               # 질문 이름 없음
            {"answers": {QUESTION: "COMPLETE_EVIDENCE"}},                  # object 아님
            {"answers": {QUESTION: {"choice": "COMPLETE", "probabilities": {C: 0.9, I: 0.1}}}},   # runtime state 이름
            {"answers": {QUESTION: {"choice": "AMBIGUOUS", "probabilities": {C: 0.5, I: 0.5}}}},  # 2-class 밖
            {"answers": {QUESTION: {"choice": C}}},                        # 확률 없음
            {"answers": {QUESTION: {"choice": C, "probabilities": {C: 0.9}}}},                    # label 누락
            {"answers": {QUESTION: {"choice": C, "probabilities": {C: 1.2, I: -0.2}}}},           # 범위 밖
            {"answers": {QUESTION: {"choice": C, "probabilities": {C: "0.9", I: "0.1"}}}},        # 숫자 아님
        ]
        for body in bad:
            with self.subTest(body=body), self.assertRaises(InvalidDecision):
                parse_decision(body)

    def test_malformed_recorded_as_error_in_benchmark(self):
        v, _ = self.verifier((200, {"answers": {}}), answer(C, 0.7))
        recs = run_evidence_benchmark(v, PROC, [self.sample("a"), self.sample("b")])
        self.assertEqual(recs[0].status, "error")
        self.assertIn("invalid d1 decision", recs[0].error)
        self.assertEqual((recs[1].status, recs[1].predicted), ("ok", C))


class TransportTests(Base):
    def run_one(self, response):
        v, _ = self.verifier(response)
        return run_evidence_benchmark(v, PROC, [self.sample()])[0]

    def test_unavailable_503_timeout_http_error(self):
        self.assertEqual(self.run_one(VerifierUnavailable("refused")).status, "unavailable")
        self.assertEqual(self.run_one((503, {"error": "Loading model"})).status, "unavailable")
        self.assertEqual(self.run_one(TimeoutError("30s")).status, "timeout")
        self.assertEqual(self.run_one((500, {"error": "x"})).status, "error")

    def test_real_closed_port_is_unavailable(self):
        client = D1ServerClient("http://127.0.0.1:1", timeout_s=0.5)  # localhost only
        self.assertFalse(client.health())
        m = evidence_metrics(run_evidence_benchmark(D1EvidenceVerifier(client), PROC, [self.sample()]))
        self.assertEqual(m["reliability"]["unavailable"], 1)


class RequestTests(Base):
    def test_native_choice_payload(self):
        v, t = self.verifier(answer(C, 0.9))
        step = PROC.step("s06")
        v.assess(step, self.sample(step="s06"))
        url, payload, _ = t.calls[0]
        self.assertTrue(url.endswith("/v1/systemone"))            # native decision endpoint (텍스트 생성 아님)
        self.assertEqual(set(payload), {"state", "images", "questions"})
        self.assertEqual(payload["state"], build_state(step))
        self.assertIn(step.instruction, payload["state"])
        self.assertIn(step.criteria.complete[0], payload["state"])
        self.assertNotIn(PROC.step("s01").instruction, payload["state"])
        self.assertTrue(payload["images"][0].startswith("data:image/jpeg;base64,"))
        q = payload["questions"][QUESTION]
        self.assertEqual(q["type"], "choice")
        self.assertEqual(list(q["criteria"]), [C, I])
        self.assertEqual(payload["questions"], build_questions())
        self.assertNotIn("max_tokens", payload)
        self.assertNotIn("temperature", payload)


if __name__ == "__main__":
    unittest.main()
