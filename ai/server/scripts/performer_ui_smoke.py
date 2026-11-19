"""Performer Live Camera UI smoke — 헤드리스 Chrome + 가짜 카메라(기존 이미지)로 실제 UI 흐름을 끝까지 실행한다.

  ai/.venv/Scripts/python server/scripts/performer_ui_smoke.py              # 실제 엔진 (GDINO + d1 llama-server 기동)
  ai/.venv/Scripts/python server/scripts/performer_ui_smoke.py --image server/data/benchmark/static_spatial_v1/images/s04_complete_01.jpg

- Chrome의 fake camera(--use-file-for-fake-video-capture)에 이미지 1장을 MJPEG로 넣는다. 화면 조작은
  server/tests/js/ui_selftest.html(같은 origin iframe)이 한다. 결과: server/runs/performer_ui_smoke_<시각>/result.json + screenshot.
- 실제 iPhone Safari 검증을 대신하지 않는다 (iOS 고유 동작은 docs의 수동 checklist).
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
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from performer_server import load_all  # noqa: E402
from whatnext.performer import PerformerService, build_real_check_service  # noqa: E402
from whatnext.performer_api import make_handler  # noqa: E402

HARNESS = AI / "server/tests/js/ui_selftest.html"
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
    return im.size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", default="server/data/benchmark/static_spatial_v1/images/s01_complete_01.jpg")
    a = ap.parse_args()
    from http.server import HTTPServer
    import d1_server
    out = AI / "server/runs" / time.strftime("performer_ui_smoke_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    cam_size = to_mjpeg(AI / a.image, out / "fake_camera.mjpeg")
    d1 = d1_server.start(out / "llama_server.log")
    chrome = None
    try:
        d1_server.wait_ready(d1)
        skills, registry = load_all()
        service = PerformerService(skills, build_real_check_service(registry))
        done, holder = threading.Event(), {}
        Base = make_handler(service)

        class Handler(Base):
            def do_GET(self):
                if self.path.split("?")[0] == "/__selftest":
                    return self._send(200, HARNESS.read_bytes(), "text/html; charset=utf-8")
                return super().do_GET()

            def do_POST(self):
                if self.path == "/__selftest/result":
                    holder["result"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                    done.set()
                    return self._send(200, {"ok": True})
                return super().do_POST()

        from socketserver import ThreadingMixIn

        class Server(ThreadingMixIn, HTTPServer):   # harness 결과 POST와 check 요청이 겹칠 수 있어 thread 사용 (smoke 전용)
            daemon_threads = True

        httpd = Server(("127.0.0.1", 0), Handler)
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        exe = next(p for p in CHROME if os.path.exists(p))
        prof = tempfile.mkdtemp(prefix="wn_chrome_")
        flags = ["--headless=new", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                 f"--use-file-for-fake-video-capture={out / 'fake_camera.mjpeg'}", "--autoplay-policy=no-user-gesture-required",
                 f"--user-data-dir={prof}", "--no-first-run", "--window-size=420,820", "--disable-gpu"]
        chrome = subprocess.Popen([exe, *flags, f"http://127.0.0.1:{port}/__selftest"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ok = done.wait(240)
        res = holder.get("result") if ok else {"ok": False, "error": "harness timeout"}
        chrome.terminate()
        chrome.wait(15)
        # 화면 확인용 screenshot: 실시간 CDP (Node 내장 WebSocket). harness가 해당 화면에서 멈춘 뒤 캡처
        W = "document.getElementById('f').contentWindow.__whatnext"
        ready = {"s01": f"{W} && {W}.lastResult && !{W}.checkInFlight",
                 "s02": f"{W} && {W}.manualConfirmed",
                 "s04": f"{W} && {W}.view.step.step_id === 's04' && {W}.lastResult && !{W}.checkInFlight"}
        node = shutil.which("node")
        shots = {}
        if node:
            dbg = subprocess.Popen([exe, "--headless=new", "--remote-debugging-port=9339", "--use-fake-ui-for-media-stream",
                                    "--use-fake-device-for-media-stream", f"--use-file-for-fake-video-capture={out / 'fake_camera.mjpeg'}",
                                    "--autoplay-policy=no-user-gesture-required", f"--user-data-dir={prof}_dbg", "about:blank"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(3)
            for name, expr in ready.items():
                r = subprocess.run([node, str(AI / "server/tests/js/cdp_screenshot.js"), "9339",
                                    f"http://127.0.0.1:{port}/__selftest?shot={name}", str(out / f"screen_{name}.png"), expr, "120000"],
                                   capture_output=True, text=True, timeout=200)
                shots[name] = r.returncode == 0 and (out / f"screen_{name}.png").is_file()
            dbg.terminate()
            dbg.wait(15)
            shutil.rmtree(f"{prof}_dbg", ignore_errors=True)
        res.update(fake_camera_image=a.image, fake_camera_size=list(cam_size), browser=Path(exe).name, screenshots=shots)
        (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        httpd.shutdown()
        shutil.rmtree(prof, ignore_errors=True)
    finally:
        if chrome and chrome.poll() is None:
            chrome.kill()
        d1.terminate()
    print(json.dumps(res, ensure_ascii=False, indent=1))
    print(out)


if __name__ == "__main__":
    main()
