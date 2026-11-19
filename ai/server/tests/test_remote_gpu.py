"""원격 GPU 연결 (GPU·네트워크 없이): 가짜 llama-server ← model_gateway(키) ← AI 서버의 실제 클라이언트.

- remote.configure 뒤 model_server.url()이 원격 주소를 주는지, 로컬 모델은 그대로인지
- 키가 원격 요청에만 붙는지, 틀린 키·없는 모델은 401·404인지
- d1 판정 클라이언트(/v1/systemone)와 분석 모델 클라이언트(/v1/chat/completions)가 게이트웨이를 거쳐 동작하는지
"""
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))
sys.path.insert(0, str(SERVER / "scripts"))
import model_gateway  # noqa: E402
import model_server  # noqa: E402
from whatnext import remote  # noqa: E402
from whatnext.d1_verifier import D1ServerClient  # noqa: E402
from whatnext.llm import OpenAICompatClient  # noqa: E402


class FakeLlama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._json({"status": "ok"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path, self.headers.get("Authorization")))
        if self.path == "/v1/systemone":
            self._json({"answers": {"q": {"choice": "complete", "probabilities": {"complete": 0.9}}}})
        else:
            self._json({"choices": [{"message": {"content": "원격 답 " + body["messages"][-1]["content"][:5]}}],
                        "usage": {}})


def serve(handler):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.seen = []
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


class RemoteGpuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.llama = serve(FakeLlama)
        cls.saved = {n: dict(m) for n, m in model_server.MODELS.items()}
        for n in ("qwen3-vl-8b", "d1-2b"):
            model_server.MODELS[n]["port"] = cls.llama.server_address[1]     # 게이트웨이 뒤의 '로컬' llama-server = 가짜
        cls.gw = serve(model_gateway.make_handler(["qwen3-vl-8b", "d1-2b"], "secret-key"))
        cls.base = f"http://127.0.0.1:{cls.gw.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        model_server.MODELS.update(cls.saved)
        remote.configure()
        for s in (cls.gw, cls.llama):
            s.shutdown()
            s.server_close()

    def tearDown(self):
        remote.configure()

    def test_urls_switch_only_for_remote_models(self):
        remote.configure(self.base, "secret-key", ["qwen3-vl-8b"])
        self.assertEqual(model_server.url("qwen3-vl-8b"), self.base + "/qwen3-vl-8b")
        self.assertTrue(model_server.url("qwen3.5-2b").startswith("http://127.0.0.1:"))
        self.assertTrue(model_server.is_remote("qwen3-vl-8b") and not model_server.is_remote("d1-2b"))
        self.assertEqual(remote.auth_headers("http://127.0.0.1:8092/v1"), {})

    def test_analysis_client_through_gateway(self):
        remote.configure(self.base, "secret-key", ["qwen3-vl-8b"])
        c = OpenAICompatClient(model_server.url("qwen3-vl-8b"), model="qwen3-vl-8b", timeout_s=10)
        self.assertTrue(c.health())
        out = c.complete([{"role": "user", "content": "안녕하세요 테스트"}], max_tokens=16)
        self.assertIn("원격 답", out if isinstance(out, str) else json.dumps(out, ensure_ascii=False))
        self.assertEqual(self.llama.seen[-1][0], "/v1/chat/completions")
        self.assertIsNone(self.llama.seen[-1][1])                              # 키는 게이트웨이에서 멈춘다

    def test_d1_client_through_gateway(self):
        remote.configure(self.base, "secret-key", ["d1-2b"])
        c = D1ServerClient(model_server.url("d1-2b"), timeout_s=5)
        self.assertTrue(c.health())
        self.assertIn("answers", c.systemone({"state": {}, "images": [], "questions": {}}))

    def test_wrong_key_and_unknown_model(self):
        remote.configure(self.base, "wrong", ["qwen3-vl-8b"])
        c = OpenAICompatClient(model_server.url("qwen3-vl-8b"), model="qwen3-vl-8b", timeout_s=5)
        with self.assertRaises(Exception):
            c.complete([{"role": "user", "content": "x"}], max_tokens=8)
        import urllib.error
        import urllib.request
        req = urllib.request.Request(self.base + "/nope/v1/chat/completions", data=b"{}", method="POST",
                                     headers={"Authorization": "Bearer secret-key", "Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(e.exception.code, 404)
        with urllib.request.urlopen(self.base + "/health", timeout=5) as r:      # 키 없는 health는 ok만
            self.assertEqual(json.loads(r.read()), {"ok": True})


if __name__ == "__main__":
    unittest.main()
