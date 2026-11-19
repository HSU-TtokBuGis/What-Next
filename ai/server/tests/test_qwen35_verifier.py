"""Qwen35EvidenceVerifier / LlamaServerClient — 모델·서버·인터넷 없이 검증 (가짜 transport 주입)."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))

from PIL import Image  # noqa: E402

from whatnext.benchmark import ImageSample, VerifierUnavailable, evidence_metrics, run_evidence_benchmark  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.qwen35_verifier import (InvalidModelOutput, LlamaServerClient, Qwen35EvidenceVerifier,  # noqa: E402
                                         build_prompt, parse_label, prepare_image)

PROC = load_procedure(V2 / "data/procedures/nespresso_coffee.v2.json")


def chat_body(content):
    return 200, {"choices": [{"message": {"role": "assistant", "content": content}}], "usage": {"prompt_tokens": 1}}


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
        Image.new("RGB", (40, 30), (200, 10, 10)).save(self.img)

    def sample(self, sid="a", gt="COMPLETE_EVIDENCE", step="s04"):
        return ImageSample(sid, step, self.img, gt)

    def verifier(self, *responses):
        t = FakeTransport(responses)
        return Qwen35EvidenceVerifier(LlamaServerClient("http://127.0.0.1:9", transport=t)), t


class ParseTests(Base):
    def test_complete_and_incomplete(self):
        v, _ = self.verifier(chat_body("COMPLETE_EVIDENCE"), chat_body("INCOMPLETE_EVIDENCE"))
        step = PROC.step("s04")
        self.assertEqual(v.assess(step, self.sample()).label, "COMPLETE_EVIDENCE")
        self.assertEqual(v.assess(step, self.sample()).label, "INCOMPLETE_EVIDENCE")

    def test_whitespace_only_normalization(self):
        v, _ = self.verifier(chat_body("  COMPLETE_EVIDENCE\n"))
        r = v.assess(PROC.step("s01"), self.sample())
        self.assertEqual(r.label, "COMPLETE_EVIDENCE")
        self.assertIn("raw=", r.evidence)

    def test_invalid_outputs_not_repaired(self):
        for bad in ("COMPLETE", "COMPLETE_EVIDENCE.", "`COMPLETE_EVIDENCE`", "complete_evidence",
                    "COMPLETE_EVIDENCE 컵이 있다", "", None, "AMBIGUOUS"):  # AMBIGUOUS: 2-class 모드에서 허용 안 됨
            with self.subTest(bad=bad), self.assertRaises(InvalidModelOutput) as cm:
                parse_label(bad)
            self.assertEqual(cm.exception.raw, bad)

    def test_invalid_label_recorded_as_error_in_benchmark(self):
        v, _ = self.verifier(chat_body("COMPLETE"), chat_body("COMPLETE_EVIDENCE"))
        recs = run_evidence_benchmark(v, PROC, [self.sample("a"), self.sample("b")])
        self.assertEqual(recs[0].status, "error")
        self.assertIn("'COMPLETE'", recs[0].error)  # raw 출력이 기록됨
        self.assertEqual(recs[1].status, "ok")


class TransportTests(Base):
    def run_one(self, response):
        v, _ = self.verifier(response)
        return run_evidence_benchmark(v, PROC, [self.sample()])[0]

    def test_unavailable_and_503(self):
        self.assertEqual(self.run_one(VerifierUnavailable("refused")).status, "unavailable")
        self.assertEqual(self.run_one((503, {"error": "Loading model"})).status, "unavailable")

    def test_timeout(self):
        self.assertEqual(self.run_one(TimeoutError("30s")).status, "timeout")

    def test_http_error_and_bad_shape(self):
        self.assertEqual(self.run_one((500, {"error": "x"})).status, "error")
        self.assertEqual(self.run_one((200, {"unexpected": True})).status, "error")

    def test_real_closed_port_is_unavailable(self):
        # localhost only, 인터넷 불필요. 짧은 read timeout이어도 연결 실패는 timeout이 아니라 unavailable이어야 한다
        client = LlamaServerClient("http://127.0.0.1:1", timeout_s=0.5)
        self.assertFalse(client.health())
        with self.assertRaises(VerifierUnavailable):
            client.chat({"messages": []})
        m = evidence_metrics(run_evidence_benchmark(Qwen35EvidenceVerifier(client), PROC, [self.sample()]))
        self.assertEqual(m["reliability"]["unavailable"], 1)

    def test_health(self):
        t = FakeTransport([(200, {"status": "ok"}), (503, {"status": "loading model"})])
        c = LlamaServerClient(transport=t)
        self.assertTrue(c.health())
        self.assertFalse(c.health())
        self.assertTrue(t.calls[0][0].endswith("/health"))


class RequestTests(Base):
    def test_payload_minimal_and_deterministic(self):
        v, t = self.verifier(chat_body("COMPLETE_EVIDENCE"))
        step = PROC.step("s04")
        v.assess(step, self.sample())
        url, payload, _ = t.calls[0]
        self.assertTrue(url.endswith("/v1/chat/completions"))
        self.assertEqual(payload["temperature"], 0.0)
        self.assertEqual(payload["max_tokens"], 16)
        content = payload["messages"][0]["content"]
        self.assertTrue(content[0]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        text = content[1]["text"]
        self.assertEqual(text, build_prompt(step))
        self.assertIn(step.instruction, text)
        self.assertIn(step.criteria.complete[0], text)
        self.assertNotIn(PROC.step("s01").instruction, text)  # 다른 Step 정보 없음

    def test_prepare_image_applies_exif_rotation_and_resize(self):
        p = self.tmp / "rot.jpg"
        im = Image.new("RGB", (1600, 1200))
        exif = im.getexif()
        exif[274] = 6  # 90° 회전 필요 (휴대폰 세로 사진)
        im.save(p, exif=exif)
        _, size = prepare_image(p, max_edge=768)
        self.assertEqual(size, (576, 768))  # 세로로 회전 + 긴 변 768


if __name__ == "__main__":
    unittest.main()
