"""모델 게이트웨이 — GPU 서버에서 llama-server 모델들을 띄우고, 주소 하나 + 키 하나로 묶어 내보낸다.

  (GPU 서버)  ai/.venv/bin/python server/scripts/model_gateway.py --models analysis --key <키> --start
              → http://0.0.0.0:8890/<모델 이름>/...  를 그 서버 안의 llama-server로 넘긴다
  (AI 서버)   whatnext_server.py --remote-gpu https://<GPU 서버 주소> --remote-key <키> --remote-models analysis

모델 이름: qwen3-vl-8b(전수자 분석) · d1-2b(판정) · qwen3.5-2b(질문 답) · lfm3-vl-2b(선택)
  --models analysis = qwen3-vl-8b만 (권장: 이 PC는 실시간 판정, GPU 서버는 분석)
  --models all      = d1-2b, qwen3.5-2b, qwen3-vl-8b (24 GB 이상 GPU)
키: 요청 헤더 Authorization: Bearer <키> (또는 X-Access-Key). GET /health는 키 없이 {"ok": true}만, 키가 있으면 모델별 상태.
"""
import argparse
import atexit
import hmac
import http.client
import json
import os
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import model_server  # noqa: E402

PRESETS = {"analysis": ["qwen3-vl-8b"], "all": ["d1-2b", "qwen3.5-2b", "qwen3-vl-8b"]}
MAX_BODY = 64 * 2**20


def make_handler(models, key, upstream_host="127.0.0.1"):
    ports = {n: model_server.MODELS[n]["port"] for n in models}

    class Gateway(BaseHTTPRequestHandler):
        server_version = "WhatNextModelGateway/1"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        def _reply(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if status >= 400:
                print(f"[{time.strftime('%H:%M:%S')}] {status} {self.command} {self.path} — {payload.get('error')}", file=sys.stderr, flush=True)
                self.close_connection = True                 # 읽지 않은 본문이 다음 요청에 섞이지 않게
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if self.close_connection:
                self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def _key_ok(self):
            if not key:
                return True
            got = self.headers.get("X-Access-Key") or ""
            auth = self.headers.get("Authorization") or ""
            if auth.lower().startswith("bearer "):
                got = auth[7:].strip()
            return hmac.compare_digest(got.encode(), key.encode())

        def _health(self):
            out = {}
            for n, port in ports.items():
                try:
                    c = http.client.HTTPConnection(upstream_host, port, timeout=3)
                    c.request("GET", "/health")
                    out[n] = c.getresponse().status == 200
                except OSError:
                    out[n] = False
            return out

        def _forward(self, method):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if 0 < n <= MAX_BODY else b""
            path = self.path
            if path.split("?")[0].rstrip("/") == "/health":           # 살아 있나 확인은 키 없이 (모델별 상태는 키가 있을 때만)
                return self._reply(200, {"ok": True, **({"models": self._health()} if key and self._key_ok() else {})})
            if not self._key_ok():
                return self._reply(401, {"error": "키가 맞지 않습니다", "code": "GATEWAY_KEY"})
            if n > MAX_BODY:
                self.close_connection = True
                return self._reply(413, {"error": "요청이 너무 큽니다"})
            parts = path.lstrip("/").split("/", 1)
            name, rest = parts[0], "/" + (parts[1] if len(parts) > 1 else "")
            if name not in ports:
                return self._reply(404, {"error": f"없는 모델: {name} (이 게이트웨이: {', '.join(ports)})"})
            try:
                c = http.client.HTTPConnection(upstream_host, ports[name], timeout=600)
                c.request(method, rest, body=body if method == "POST" else None,
                          headers={"Content-Type": self.headers.get("Content-Type") or "application/json"})
                r = c.getresponse()
                data = r.read()
            except OSError as e:
                return self._reply(502, {"error": f"{name} llama-server 연결 실패: {e}"})
            self.send_response(r.status)
            self.send_header("Content-Type", r.getheader("Content-Type") or "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._forward("GET")

        def do_POST(self):
            self._forward("POST")

    return Gateway


def main():
    ap = argparse.ArgumentParser(description="What-Next 모델 게이트웨이 (GPU 서버용)")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8890)
    ap.add_argument("--models", default="analysis", help="analysis · all · 이름,이름")
    ap.add_argument("--key", default=os.environ.get("WHATNEXT_GATEWAY_KEY") or None, help="접속 키 (환경 변수 WHATNEXT_GATEWAY_KEY)")
    ap.add_argument("--start", action="store_true", help="llama-server 모델을 이 게이트웨이가 직접 띄운다")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    models = PRESETS.get(a.models) or [x.strip() for x in a.models.split(",") if x.strip()]
    bad = [n for n in models if n not in model_server.MODELS]
    if bad:
        sys.exit(f"모르는 모델: {bad} (가능: {', '.join(model_server.MODELS)})")
    if not a.key:
        print("주의: 키 없이 열었어요. 인터넷에 열 때는 반드시 --key를 쓰세요.", flush=True)
    procs = []
    if a.start:
        model_server.kill_orphans()
        for n in models:
            procs.append(model_server.start(n, HERE.parent / "runs" / f"gateway_{n}.log"))
        for n, p in zip(models, procs):
            print(f"{n} ready {model_server.wait_ready(n, p, timeout_s=900):.1f}s", flush=True)

    def stop(*_):
        for p in procs:
            if p.poll() is None:
                p.terminate()
        sys.exit(0)
    atexit.register(lambda: [p.terminate() for p in procs if p.poll() is None])
    signal.signal(signal.SIGTERM, stop)
    httpd = ThreadingHTTPServer((a.host, a.port), make_handler(models, a.key))
    print(f"모델 게이트웨이 http://{a.host}:{a.port}  모델: {', '.join(models)}  키: {'사용' if a.key else '없음'}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop()


if __name__ == "__main__":
    main()
