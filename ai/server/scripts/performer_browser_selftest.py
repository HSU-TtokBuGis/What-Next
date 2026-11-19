"""브라우저 selftest 실행기 — server/tests/js/<name>_selftest.html 을 headless Chrome(가짜 카메라)에서 돌리고 결과 JSON을 받는다.

  ai/.venv/Scripts/python server/scripts/performer_browser_selftest.py nav                 # 엔진 없이 (Step 이동만)
  ai/.venv/Scripts/python server/scripts/performer_browser_selftest.py monitor --engine real --image <사진>

- harness는 같은 origin iframe으로 실제 UI(/?debug=1)를 조작하고 /__selftest/result 로 결과를 보낸다.
- --engine none : StepCheckService 없이 (check 호출 시 CHECK_ERROR). real : GDINO + d1 (llama-server 기동).
- 결과: server/runs/performer_selftest_<name>_<시각>/result.json (+ check 로그)
"""

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import HTTPServer
from pathlib import Path
from socketserver import ThreadingMixIn

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from performer_server import load_all  # noqa: E402
from whatnext.performer import PerformerService  # noqa: E402
from whatnext.performer_api import make_handler  # noqa: E402

CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
          r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]


def to_mjpeg(src, dst, width=720, frames=30):
    from PIL import Image, ImageOps
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im = im.resize((width, round(im.height * width / im.width)))
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=88)
    Path(dst).write_bytes(buf.getvalue() * frames)


class _Server(ThreadingMixIn, HTTPServer):
    daemon_threads = True


def run(name, *, engine="none", image=None, timeout_s=300, extra_flags=(), out=None, service_kw=None, response_delays=None,
        query="", screenshot=None, video=None):
    """response_delays: {path 접미사: 초} — 처리 후 응답만 늦춘다 (네트워크 지연·응답 순서 뒤바뀜 재현용)."""
    out = out or AI / "server/runs" / time.strftime(f"performer_selftest_{name}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    harness = AI / f"server/tests/js/{name}_selftest.html"
    d1 = None
    try:
        skills, registry = load_all()
        if engine == "real":
            import d1_server
            from whatnext.performer import build_real_check_service
            d1 = d1_server.start(out / "llama_server.log")
            d1_server.wait_ready(d1)
            check = build_real_check_service(registry)
        else:
            check = None
        service = PerformerService(skills, check, **(service_kw or {}))
        done, holder = threading.Event(), {}
        Base = make_handler(service)

        class Handler(Base):
            def _send(self, status, payload, ctype="application/json; charset=utf-8"):
                for suffix, sec in (response_delays or {}).items():
                    if self.path.split("?")[0].endswith(suffix):
                        time.sleep(sec)
                return super()._send(status, payload, ctype)

            def do_GET(self):
                if self.path.split("?")[0] == "/__selftest":
                    return self._send(200, harness.read_bytes(), "text/html; charset=utf-8")
                return super().do_GET()

            def do_POST(self):
                if self.path == "/__selftest/result":
                    holder["result"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                    done.set()
                    return self._send(200, {"ok": True})
                return super().do_POST()

        httpd = _Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        exe = next(p for p in CHROME if os.path.exists(p))
        prof = tempfile.mkdtemp(prefix="wn_chrome_")
        flags = ["--headless=new", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                 "--autoplay-policy=no-user-gesture-required", f"--user-data-dir={prof}", "--no-first-run",
                 "--window-size=420,820", *extra_flags]
        if video:                                        # y4m (예: motion_synth.py --y4m) 를 그대로 가짜 카메라로
            flags.append(f"--use-file-for-fake-video-capture={Path(video).resolve()}")
        elif image:
            to_mjpeg(AI / image, out / "fake_camera.mjpeg")
            flags.append(f"--use-file-for-fake-video-capture={out / 'fake_camera.mjpeg'}")
        url = f"http://127.0.0.1:{httpd.server_address[1]}/__selftest{query}"
        if screenshot:                                   # (png 경로, ready JS 식): 실시간 CDP screenshot (Node 내장 WebSocket)
            chrome = subprocess.Popen([exe, *flags, "--remote-debugging-port=9341", "about:blank"],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(3)
            r = subprocess.run([shutil.which("node"), str(AI / "server/tests/js/cdp_screenshot.js"), "9341", url, str(screenshot[0]),
                                screenshot[1], "90000"], capture_output=True, text=True, timeout=150)
            res = {"ok": r.returncode == 0, "screenshot": str(screenshot[0]), "stderr": r.stderr[-500:]}
        else:
            chrome = subprocess.Popen([exe, *flags, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            ok = done.wait(timeout_s)
            res = holder.get("result") if ok else {"ok": False, "error": "harness timeout"}
        chrome.terminate()
        try:
            chrome.wait(15)
        except subprocess.TimeoutExpired:
            chrome.kill()
        httpd.shutdown()
        shutil.rmtree(prof, ignore_errors=True)
        res.update(harness=name, query=query, engine=engine, fake_camera_image=image, fake_camera_video=video, browser=Path(exe).name,
                   check_log=[r for r in (getattr(service, "check_log", None) or []) if r.get("type") != "motion_sample"])
        (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return res, out
    finally:
        if d1 is not None:
            d1.terminate()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--engine", default="none", choices=["none", "real"])
    ap.add_argument("--image")
    ap.add_argument("--video", help="가짜 카메라 y4m (motion_synth.py --y4m)")
    ap.add_argument("--experiment-log", help="이 폴더에 events.jsonl (motion_sample 포함) 기록")
    ap.add_argument("--save-check-frames", action="store_true")
    ap.add_argument("--query", default="", help="harness query, 예: ?scenario=static&step=s01")
    ap.add_argument("--shot", nargs=2, metavar=("PNG", "READY_JS"), help="harness가 멈춘 화면을 CDP로 캡처")
    ap.add_argument("--delay", action="append", default=[], help="path접미사=초, 예: /manual_confirm=1.0")
    a = ap.parse_args()
    delays = {d.split("=")[0]: float(d.split("=")[1]) for d in a.delay}
    kw = {}
    if a.experiment_log:
        from whatnext.performer import ExperimentLog
        kw["experiment_log"] = ExperimentLog(a.experiment_log, save_frames=a.save_check_frames)
    res, out = run(a.name, engine=a.engine, image=a.image, response_delays=delays, query=a.query, screenshot=a.shot,
                   video=a.video, service_kw=kw)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    print(out)
