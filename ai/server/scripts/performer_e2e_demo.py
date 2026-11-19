"""Performer end-to-end 데모 — 실제 verifier(GDINO, d1)로 Approved Skill 한 흐름을 HTTP API를 통해 끝까지 실행한다.

  ai/.venv/Scripts/python server/scripts/performer_e2e_demo.py

- d1 llama-server와 Performer API 서버를 띄우고, 카메라 대신 기존 이미지 파일을 frame으로 보낸다(demo path).
- verifier는 mock하지 않는다. 결과는 server/runs/performer_e2e_<시각>/result.json.
- 이 데모는 통합 확인용이다. 정확도 평가가 아니며 결과를 보고 어떤 설정도 바꾸지 않는다.
"""

import base64
import json
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import d1_server  # noqa: E402
from performer_server import load_all  # noqa: E402
from smoke_qwen35 import VramPoller, avast_chest_snapshot  # noqa: E402
from whatnext.performer import PerformerService, build_real_check_service  # noqa: E402
from whatnext.performer_api import serve  # noqa: E402

IMG = "server/data/benchmark/static_spatial_v1/images/"
# Step별로 보낼 frame (전달 방식, 경로, 이미지 GT). s01·s04는 [상태 확인], s06은 manual. GT는 기록만 한다.
PLAN = {
    "s01": [("demo_image", IMG + "s01_complete_01.jpg", "COMPLETE"), ("demo_image", IMG + "s01_incomplete_01.jpg", "INCOMPLETE")],
    "s04": [("demo_image", IMG + "s04_complete_01.jpg", "COMPLETE"), ("image_base64", IMG + "s04_incomplete_04.jpg", "INCOMPLETE"),
            ("demo_image", IMG + "s04_incomplete_03.jpg", "INCOMPLETE")],
    "s06": [("demo_image", IMG + "s06_complete_01.jpg", "COMPLETE")],
}


def call(base, method, path, body=None):
    req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    out = AI / "server/runs" / time.strftime("performer_e2e_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    chest = avast_chest_snapshot()
    d1 = d1_server.start(out / "llama_server.log")
    log = {"steps": [], "navigation": []}
    try:
        log["d1_startup_s"] = round(d1_server.wait_ready(d1), 2)
        t0 = time.perf_counter()
        skills, registry = load_all()
        service = PerformerService(skills, build_real_check_service(registry))
        log["service_build_s"] = round(time.perf_counter() - t0, 2)
        httpd = serve(service, "127.0.0.1", 0)
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        poller = VramPoller()
        poller.start()
        log["skills"] = call(base, "GET", "/api/skills")
        v = call(base, "POST", "/api/sessions", {"skill_id": "nespresso_coffee"})
        sid = v["session_id"]
        warmed = set()
        while True:
            st = v["step"]
            entry = {"step_index": v["step_index"], "step_id": st["step_id"], "instruction": st["instruction"],
                     "visual_target": (st["visual_target"] or {}).get("name"), "check": st["visual_check"]["availability"],
                     "manual_notice": v["manual_notice"], "checks": []}
            for kind, rel, gt in PLAN.get(st["step_id"], []):
                body = {"demo_image": rel} if kind == "demo_image" else \
                       {"image_base64": base64.b64encode((AI / rel).read_bytes()).decode()}
                if st["visual_check"]["available"] and st["step_id"] not in warmed:   # verifier별 첫 호출 warmup (지표 제외)
                    call(base, "POST", f"/api/sessions/{sid}/check", body)
                    warmed.add(st["step_id"])
                before = call(base, "GET", f"/api/sessions/{sid}")["step_index"]
                tw = time.perf_counter()
                r = call(base, "POST", f"/api/sessions/{sid}/check", body)
                wall = round((time.perf_counter() - tw) * 1000, 1)
                after = call(base, "GET", f"/api/sessions/{sid}")["step_index"]
                entry["checks"].append({"frame": rel, "via": kind, "image_gt": gt, "status": r["status"], "reason": r["reason"],
                                        "verifier_type": r["verifier_type"], "latency_ms": r["latency_ms"], "http_wall_ms": wall,
                                        "auto_advance": r["auto_advance"], "step_index_unchanged": before == after,
                                        "ui": r["ui"], "evidence": r["evidence"], "error": r["error"]})
            log["steps"].append(entry)
            if v["is_last"]:
                break
            v = call(base, "POST", f"/api/sessions/{sid}/next")
            log["navigation"].append({"to": v["step"]["step_id"], "notice": v["notice"]})
        log["previous"] = call(base, "POST", f"/api/sessions/{sid}/previous")["step"]["step_id"]
        poller.stop()
        log["vram_peak_total_mib"] = poller.peak
        httpd.shutdown()
    finally:
        d1.terminate()
        try:
            d1.wait(15)
        except subprocess.TimeoutExpired:
            d1.kill()
        log["antivirus_unchanged"] = chest == avast_chest_snapshot()
        (out / "result.json").write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for s in log["steps"]:
        print(f"[{s['step_index'] + 1:2d}] {s['step_id']} {s['check']:<15} target={s['visual_target']}")
        for c in s["checks"]:
            print(f"      {Path(c['frame']).name:<24} -> {c['status']:<11} {c['latency_ms']:>7} ms  auto_advance={c['auto_advance']} "
                  f"index_unchanged={c['step_index_unchanged']}  {c['reason']}")
    print(out)


if __name__ == "__main__":
    main()
