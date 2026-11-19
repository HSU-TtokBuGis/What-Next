"""server UI smoke — 헤드리스 Chrome(가짜 카메라)으로 수행자·전수자 화면을 실제로 조작한다. 모델 없음(fake check, 추출형 Q&A).

  ai/.venv/Scripts/python server/scripts/branch_ui_smoke.py
결과: server/runs/branch_ui_smoke_<시각>/ (screenshot, flow_report.json). JS 예외가 있으면 실패.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
from whatnext.app import WhatNextApp  # noqa: E402
from whatnext.store import Store  # noqa: E402
from whatnext.verifiers.router import CheckResult, SpecRegistry  # noqa: E402

CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"]


class FakeCheck:
    def __init__(self):
        self.registry, self._verifiers, self.detector = SpecRegistry([]), {}, None

    def request_check(self, procedure_id, step, sample, *, spec_id=None):
        return CheckResult(procedure_id, step.step_id, "fake", "UNKNOWN", "check_unknown", {"rule": "complete_low_probability"})


def main():
    out = AI / "server/runs" / time.strftime("branch_ui_smoke_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    store = Store(out / "store")
    auto = AI / "server/data/store/skills/nespresso_auto"      # 시작 전·완료 장면이 모두 있는 자동 생성 Skill (PiP 확인용)
    if auto.is_dir():
        from whatnext.expert.review import approve_skill
        store.import_skill_dir(auto)
        approve_skill(store, "nespresso_auto", criteria_confirmed=True)
    from whatnext.target_match import ReferenceRegionMatcher
    app = WhatNextApp(store, check_service=FakeCheck(), legacy_skill_files=sorted((AI / "server/data/skills").glob("*.json")),
                      target_matcher=ReferenceRegionMatcher(None))      # 작업 위치 영역 (SIFT만, 9라운드)
    httpd = app.serve("127.0.0.1", 0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    mjpeg = out / "fake_camera.mjpeg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i",
                    str(CAM if (CAM := AI / "server/runs/e26_target/img/nespresso_auto__s01__start.jpg").is_file()
                        else AI / "server/data/skills/reference_frames/nespresso_coffee/s01.jpg"),
                    "-t", "4", "-vf", "scale=480:-2", "-r", "10", "-f", "mjpeg", str(mjpeg)], check=True)
    exe = next(c for c in CHROME if Path(c).is_file())
    prof = tempfile.mkdtemp(prefix="wn_chrome_")
    dbg = 9333
    chrome = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={dbg}", f"--user-data-dir={prof}",
                               "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                               f"--use-file-for-fake-video-capture={mjpeg}", "--no-first-run", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                import urllib.request
                urllib.request.urlopen(f"http://127.0.0.1:{dbg}/json/version", timeout=1)
                break
            except Exception:
                time.sleep(0.25)
        r = subprocess.run(["node", str(AI / "server/tests/js/branch_flow_cdp.js"), str(dbg), f"http://127.0.0.1:{port}", str(out)],
                           capture_output=True, text=True, encoding="utf-8", timeout=180)
        print(r.stdout[-3000:], r.stderr[-2000:])
        print("exit", r.returncode, "→", out)
        sys.exit(r.returncode)
    finally:
        chrome.terminate()
        chrome.wait(15)
        httpd.shutdown()
        shutil.rmtree(prof, ignore_errors=True)


if __name__ == "__main__":
    main()
