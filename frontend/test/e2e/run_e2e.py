"""모바일 앱 E2E (웹 빌드로 같은 앱 코드를 헤드리스 Chrome + 가짜 카메라로 끝까지 조작).

  ai/.venv/Scripts/python frontend/test/e2e/run_e2e.py      (먼저 frontend에서 npx expo export --platform web --output-dir dist)
  python frontend/test/e2e/run_e2e.py --ai mock             팀원용: 가짜 AI 서버(ai/mock, GPU 없음)로 같은 흐름

구성: AI 서버(실제 WhatNextApp 코드 + 가짜 판정: 홀수 Step = COMPLETE, 짝수 = UNKNOWN, 분석 파이프라인 = 실패)
     → 백엔드(backend/src/server.js) → 앱(dist) → Chrome(가짜 카메라 = 전수자 '작업 전' 장면).
결과: frontend/test/e2e/out_<시각>/ (화면 캡처, report.json). JS 예외가 있으면 실패.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]           # What-Next/
AI = ROOT / "ai"
sys.path.insert(0, str(AI / "server"))
from whatnext.app import WhatNextApp  # noqa: E402
from whatnext.expert.review import approve_skill  # noqa: E402
from whatnext.store import Store  # noqa: E402
from whatnext.verifiers.router import CheckResult, SpecRegistry  # noqa: E402

CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"]
LESSON, DRAFT = "buds_auto", "dyson_auto"


class AlternatingCheck:
    def __init__(self):
        self.registry, self._verifiers, self.detector, self.calls = SpecRegistry([]), {}, None, []

    def request_check(self, procedure_id, step, sample, *, spec_id=None):
        self.calls.append(step.step_id)
        if step.order % 2 == 1:
            return CheckResult(procedure_id, step.step_id, "fake", "COMPLETE_EVIDENCE", "check_complete", {"rule": "complete_choice"})
        return CheckResult(procedure_id, step.step_id, "fake", "UNKNOWN", "check_unknown", {"rule": "complete_low_probability"})


class FailingPipeline:
    def run(self, *a, **k):
        raise RuntimeError("E2E: 분석 파이프라인 없음")


def run_flow(out, ai_url, tmp):
    """백엔드 → 앱(dist) → Chrome(가짜 카메라)로 흐름을 돌리고 (종료 코드, 백엔드 프로세스 정리 함수)를 돌려준다."""
    be_port = free_port()
    env = {**os.environ, "PORT": str(be_port), "HOST": "127.0.0.1", "AI_URL": ai_url, "DB_PATH": str(tmp / "be.db")}
    backend = subprocess.Popen(["node", "--disable-warning=ExperimentalWarning", str(ROOT / "backend/src/server.js")], env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    api = f"http://127.0.0.1:{be_port}"
    web = chrome = None
    prof = tempfile.mkdtemp(prefix="wn_chrome_")
    try:
        wait_http(api + "/api/v1/health")
        web_port = free_port()
        web = subprocess.Popen(["node", str(Path(__file__).parent / "static_server.mjs"), str(ROOT / "frontend/dist"), str(web_port)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_http(f"http://127.0.0.1:{web_port}/")
        mjpeg = out / "fake_camera.mjpeg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(AI / "server/data/store/skills" / LESSON / "reference_frames" / "s01_before.jpg"),
                        "-t", "4", "-vf", "scale=640:-2", "-r", "10", "-f", "mjpeg", str(mjpeg)], check=True)
        exe = next(c for c in CHROME if Path(c).is_file())
        dbg = free_port()
        chrome = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={dbg}", f"--user-data-dir={prof}",
                                   "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                   f"--use-file-for-fake-video-capture={mjpeg}", "--autoplay-policy=no-user-gesture-required",
                                   "--no-first-run", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_http(f"http://127.0.0.1:{dbg}/json/version")
        r = subprocess.run(["node", str(Path(__file__).parent / "app_flow_cdp.mjs"), str(dbg), f"http://127.0.0.1:{web_port}/?api={api}", str(out)],
                           capture_output=True, text=True, encoding="utf-8", timeout=600)
        print(r.stdout[-6000:], r.stderr[-3000:])
        return r.returncode
    finally:
        for p in (chrome, backend, web):
            if p is not None:
                p.terminate()
                p.wait(15)
        shutil.rmtree(prof, ignore_errors=True)


def main_mock(out, tmp):
    mock, url = start_mock(tmp)
    try:
        code = run_flow(out, url, tmp)
        rep = {"exit": code, "ai": "mock", "mock_config": json.loads(urllib.request.urlopen(url + "/mock").read())["config"]}
        (out / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        print("exit", code, "(가짜 AI 서버) →", out)
    finally:
        mock.terminate()
        mock.wait(15)
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(code)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def wait_http(url, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            urllib.request.urlopen(url, timeout=2); return True
        except Exception:  # noqa: BLE001
            time.sleep(0.3)
    raise RuntimeError(f"응답 없음: {url}")


def start_mock(tmp):
    """가짜 AI 서버(ai/mock/mock_ai_server.py)를 따로 띄운다 — 팀원 PC와 같은 구성."""
    port = free_port()
    proc = subprocess.Popen([sys.executable, str(AI / "mock/mock_ai_server.py"), "--port", str(port), "--state", str(tmp / "mock_state"),
                             "--reset", "--latency-ms", "60"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    wait_http(url + "/mock", 60)
    return proc, url


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    out = Path(__file__).parent / time.strftime("out_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    tmp = Path(tempfile.mkdtemp(prefix="wn_e2e_"))
    if "--ai" in sys.argv and sys.argv[sys.argv.index("--ai") + 1] == "mock":
        return main_mock(out, tmp)
    store = Store(tmp / "store")
    store.import_skill_dir(AI / "server/data/store/skills" / LESSON)
    approve_skill(store, LESSON, criteria_confirmed=True)
    store.import_skill_dir(AI / "server/data/store/skills" / DRAFT)           # 전수자 초안 검토용 (승인 전)
    check = AlternatingCheck()
    from whatnext.target_match import ReferenceRegionMatcher
    app = WhatNextApp(store, check_service=check, target_matcher=ReferenceRegionMatcher(None), pipeline_factory=FailingPipeline)
    httpd = app.serve("127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    ai_url = f"http://127.0.0.1:{httpd.server_address[1]}"

    be_port = free_port()
    env = {**os.environ, "PORT": str(be_port), "HOST": "127.0.0.1", "AI_URL": ai_url, "DB_PATH": str(tmp / "be.db")}
    backend = subprocess.Popen(["node", "--disable-warning=ExperimentalWarning", str(ROOT / "backend/src/server.js")], env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    api = f"http://127.0.0.1:{be_port}"
    wait_http(api + "/api/v1/health")

    web_port = free_port()
    web = subprocess.Popen(["node", str(Path(__file__).parent / "static_server.mjs"), str(ROOT / "frontend/dist"), str(web_port)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_http(f"http://127.0.0.1:{web_port}/")
    app_url = f"http://127.0.0.1:{web_port}/?api={api}"

    mjpeg = out / "fake_camera.mjpeg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(store.skill_dir(LESSON) / "reference_frames" / "s01_before.jpg"),
                    "-t", "4", "-vf", "scale=640:-2", "-r", "10", "-f", "mjpeg", str(mjpeg)], check=True)
    exe = next(c for c in CHROME if Path(c).is_file())
    prof = tempfile.mkdtemp(prefix="wn_chrome_")
    dbg = free_port()
    chrome = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={dbg}", f"--user-data-dir={prof}",
                               "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                               f"--use-file-for-fake-video-capture={mjpeg}", "--autoplay-policy=no-user-gesture-required",
                               "--no-first-run", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    code = 1
    try:
        wait_http(f"http://127.0.0.1:{dbg}/json/version")
        r = subprocess.run(["node", str(Path(__file__).parent / "app_flow_cdp.mjs"), str(dbg), app_url, str(out)],
                           capture_output=True, text=True, encoding="utf-8", timeout=600)
        print(r.stdout[-6000:], r.stderr[-3000:])
        code = r.returncode
        rep = {"exit": code, "check_calls": check.calls,
               "baselines": [(x["step_id"], x["ok"]) for x in app.performer.check_log if x.get("type") == "baseline"],
               "lesson_actions": [x.get("action") for x in app.performer.check_log if x.get("type") == "user_action"],
               "requests": store.requests(), "draft_status": (store.read_json(DRAFT, "skill.json") or {}).get("status")}
        (out / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(json.dumps({k: rep[k] for k in ("check_calls", "baselines", "lesson_actions", "draft_status")}, ensure_ascii=False))
        print("requests:", [(q["question"], q["status"]) for q in rep["requests"]])
        print("exit", code, "→", out)
    finally:
        chrome.terminate(); chrome.wait(15)
        backend.terminate(); backend.wait(15)
        web.terminate(); web.wait(15)
        httpd.shutdown()
        shutil.rmtree(prof, ignore_errors=True)
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(code)


if __name__ == "__main__":
    main()
