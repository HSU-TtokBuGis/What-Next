"""LFM3VLEvidenceVerifier — 모델·서버·인터넷 없이 검증 (가짜 transport 주입)."""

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
from whatnext.lfm3vl_verifier import (MAX_TOKENS, SAMPLING, LFM3VLEvidenceVerifier, LFM3VLServerClient,  # noqa: E402
                                         split_final)
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.qwen35_verifier import InvalidModelOutput, build_prompt  # noqa: E402

PROC = load_procedure(V2 / "data/procedures/nespresso_coffee.v2.json")
C, I = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE"


def chat(content, reasoning=None, finish="stop"):
    msg = {"role": "assistant", "content": content}
    if reasoning is not None:
        msg["reasoning_content"] = reasoning
    return 200, {"choices": [{"message": msg, "finish_reason": finish}], "usage": {"completion_tokens": 50}}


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
        Image.new("RGB", (40, 30), (10, 10, 200)).save(self.img)

    def sample(self, sid="a", gt=C, step="s01"):
        return ImageSample(sid, step, self.img, gt)

    def verifier(self, *responses):
        t = FakeTransport(responses)
        return LFM3VLEvidenceVerifier(LFM3VLServerClient("http://127.0.0.1:9", transport=t)), t


class ParseTests(Base):
    def test_complete_and_incomplete_with_separate_reasoning(self):
        v, _ = self.verifier(chat("COMPLETE_EVIDENCE", "컵이 보인다..."), chat(" INCOMPLETE_EVIDENCE\n", "캡슐이 없다"))
        self.assertEqual(v.assess(PROC.step("s01"), self.sample()).label, C)
        self.assertEqual(v.last["reasoning"], "컵이 보인다...")
        r = v.assess(PROC.step("s04"), self.sample(step="s04"))
        self.assertEqual(r.label, I)
        self.assertEqual(json.loads(r.evidence)["reasoning_chars"], len("캡슐이 없다"))

    def test_final_label_extracted_after_think_block(self):
        final, reasoning = split_final("<think>레버가 왼쪽에 있다. COMPLETE일까?</think>\nINCOMPLETE_EVIDENCE")
        self.assertEqual(final.strip(), I)
        self.assertIn("레버가 왼쪽", reasoning)
        v, _ = self.verifier(chat("<think>INCOMPLETE_EVIDENCE 같지만 아니다</think>COMPLETE_EVIDENCE"))
        self.assertEqual(v.assess(PROC.step("s06"), self.sample(step="s06")).label, C)  # 추론 속 label은 무시

    def test_invalid_outputs(self):
        for content in ("COMPLETE", "정답: COMPLETE_EVIDENCE", "COMPLETE_EVIDENCE입니다", "", None,
                        "<think>끝나지 않은 추론", "AMBIGUOUS"):
            v, _ = self.verifier(chat(content))
            with self.subTest(content=content), self.assertRaises(InvalidModelOutput):
                v.assess(PROC.step("s01"), self.sample())

    def test_truncated_by_max_tokens_is_invalid(self):
        v, _ = self.verifier(chat("COMPLETE_EVIDENCE", "...", finish="length"))
        with self.assertRaises(InvalidModelOutput):
            v.assess(PROC.step("s01"), self.sample())
        self.assertEqual(v.last["finish_reason"], "length")

    def test_invalid_recorded_as_error(self):
        v, _ = self.verifier(chat("COMPLETE"), chat("COMPLETE_EVIDENCE"))
        recs = run_evidence_benchmark(v, PROC, [self.sample("a"), self.sample("b")])
        self.assertEqual((recs[0].status, recs[1].status), ("error", "ok"))


class TransportTests(Base):
    def run_one(self, response):
        v, _ = self.verifier(response)
        return run_evidence_benchmark(v, PROC, [self.sample()])[0]

    def test_unavailable_503_timeout(self):
        self.assertEqual(self.run_one(VerifierUnavailable("refused")).status, "unavailable")
        self.assertEqual(self.run_one((503, {"error": "loading"})).status, "unavailable")
        self.assertEqual(self.run_one(TimeoutError("180s")).status, "timeout")
        self.assertEqual(self.run_one((200, {"no": "choices"})).status, "error")

    def test_real_closed_port_is_unavailable(self):
        client = LFM3VLServerClient("http://127.0.0.1:1", timeout_s=0.5)
        m = evidence_metrics(run_evidence_benchmark(LFM3VLEvidenceVerifier(client), PROC, [self.sample()]))
        self.assertEqual(m["reliability"]["unavailable"], 1)


class RequestTests(Base):
    def test_payload_uses_qwen_prompt_and_model_card_sampling(self):
        v, t = self.verifier(chat("COMPLETE_EVIDENCE"))
        step = PROC.step("s04")
        v.assess(step, self.sample(step="s04"))
        url, payload, timeout = t.calls[0]
        self.assertTrue(url.endswith("/v1/chat/completions"))
        self.assertEqual(payload["messages"][0]["content"][1]["text"], build_prompt(step))  # Qwen과 같은 prompt
        self.assertEqual({k: payload[k] for k in SAMPLING}, {"temperature": 0.1, "top_p": 1.0, "top_k": 50,
                                                             "min_p": 0.0, "repeat_penalty": 1.1})
        self.assertEqual(payload["max_tokens"], MAX_TOKENS)
        self.assertEqual(len(payload["messages"]), 1)  # system prompt 없음, Step 정보만
        self.assertEqual(timeout, 0.0 + v.client.timeout_s)


if __name__ == "__main__":
    unittest.main()
