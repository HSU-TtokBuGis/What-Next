"""레슨(튜토리얼) 화면 UI smoke (E27) — 헤드리스 Chrome(가짜 카메라)으로 /learn 흐름을 끝까지 조작한다.

  ai/.venv/Scripts/python server/scripts/learn_ui_smoke.py
홈 → 레슨 소개 → (Step마다) 배우기[클립] → 해보기[작업 전 화면 등록] → [다 했어요] → 통과 / 다시·직접 확인 → 완료 요약.
판정은 가짜(홀수 순서 Step = COMPLETE, 짝수 = UNKNOWN)라 두 경로를 모두 지난다. 클립은 실제 ffmpeg로 만들고 Range로 받는다.
결과: server/runs/learn_ui_smoke_<시각>/ (screenshot, report.json). JS 예외가 있으면 실패.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from branch_ui_smoke import CHROME  # noqa: E402
from whatnext.app import WhatNextApp  # noqa: E402
from whatnext.store import Store  # noqa: E402
from whatnext.verifiers.router import CheckResult, SpecRegistry  # noqa: E402

SID = "buds_auto"


class AlternatingCheck:
    """홀수 순서 Step은 COMPLETE, 짝수는 UNKNOWN (통과 화면과 '다시 해볼게요' 화면을 모두 지나가게)."""

    def __init__(self):
        self.registry, self._verifiers, self.detector, self.calls = SpecRegistry([]), {}, None, []

    def request_check(self, procedure_id, step, sample, *, spec_id=None):
        self.calls.append(step.step_id)
        if step.order % 2 == 1:
            return CheckResult(procedure_id, step.step_id, "fake", "COMPLETE_EVIDENCE", "check_complete", {"rule": "complete_choice"})
        return CheckResult(procedure_id, step.step_id, "fake", "UNKNOWN", "check_unknown", {"rule": "complete_low_probability"})


def main():
    out = AI / "server/runs" / time.strftime("learn_ui_smoke_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    store = Store(out / "store")
    from whatnext.expert.review import approve_skill
    store.import_skill_dir(AI / "server/data/store/skills" / SID)
    approve_skill(store, SID, criteria_confirmed=True)
    from whatnext.target_match import ReferenceRegionMatcher
    check = AlternatingCheck()
    from whatnext.fewshot import DinoEmbedder
    from whatnext.verifiers.selfcal import SelfCalibratedReference
    dino = DinoEmbedder(AI / "models/dinov2-base")                  # 서버와 같은 자기 보정 (작업 전 화면 등록 경로 확인)
    app = WhatNextApp(store, check_service=check, target_matcher=ReferenceRegionMatcher(dino.model),
                      selfcal=SelfCalibratedReference(dino))
    httpd = app.serve("127.0.0.1", 0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    # 클립: 실제 생성 + Range(206) 확인 (iPhone Safari 재생 조건)
    st0 = app.performer.get_skill(SID).steps[0]
    t0 = time.perf_counter()
    req = urllib.request.Request(base + st0.lesson_clip["url"], headers={"Range": "bytes=0-1023"})
    with urllib.request.urlopen(req, timeout=120) as r:
        clip = {"status": r.status, "content_range": r.headers.get("Content-Range"), "bytes": len(r.read()),
                "first_ms": round((time.perf_counter() - t0) * 1000)}
    mjpeg = out / "fake_camera.mjpeg"
    pan = "--pan" in sys.argv          # 카메라가 좌우로 천천히 움직이는 가짜 화면 ("여기" 상자 따라가기 확인)
    vf = ("scale=720:-2,crop=640:ih:40+40*sin(2*PI*t/8):0" if pan else "scale=640:-2")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(store.skill_dir(SID) / "reference_frames" / "s01_before.jpg"),
                    "-t", "8" if pan else "4", "-vf", vf, "-r", "10", "-f", "mjpeg", str(mjpeg)], check=True)
    exe = next(c for c in CHROME if Path(c).is_file())
    prof = tempfile.mkdtemp(prefix="wn_chrome_")
    dbg = 9334
    chrome = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={dbg}", f"--user-data-dir={prof}",
                               "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                               f"--use-file-for-fake-video-capture={mjpeg}", "--autoplay-policy=no-user-gesture-required",
                               "--no-first-run", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    code = 1
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{dbg}/json/version", timeout=1)
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.25)
        r = subprocess.run(["node", str(AI / "server/tests/js/learn_flow_cdp.js"), str(dbg), base, str(out), SID] + (["pan"] if pan else []),
                           capture_output=True, text=True, encoding="utf-8", timeout=300)
        print(r.stdout[-4000:], r.stderr[-2000:])
        code = r.returncode
        rep = {"clip": clip, "check_calls": check.calls, "exit": code,
               "baselines": [x for x in app.performer.check_log if x.get("type") == "baseline"],
               "lesson_actions": [x.get("action") for x in app.performer.check_log if x.get("type") == "user_action"]}
        (out / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({k: rep[k] for k in ("clip", "check_calls", "lesson_actions")}, ensure_ascii=False))
        print("baselines:", [(b["step_id"], b["ok"], b["reason"]) for b in rep["baselines"]])
        print("exit", code, "→", out)
    finally:
        chrome.terminate()
        chrome.wait(15)
        httpd.shutdown()
        shutil.rmtree(prof, ignore_errors=True)
    sys.exit(code)


if __name__ == "__main__":
    main()
