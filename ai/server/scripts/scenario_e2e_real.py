"""실제 모델 E2E (통합 서버 HTTP) — 전수자가 만든 Skill 승인 → 수행자 인식·안내·확인·질문 → 전수자 답변 → 지식 누적.

  ai/.venv/Scripts/python server/scripts/scenario_e2e_real.py --skill nespresso_auto
전제: expert_pipeline.py로 store에 skill 초안이 있다. d1-2B + Qwen3.5-2B를 띄운 whatnext_server를 이 스크립트가 직접 실행한다.
store를 임시 폴더로 복사해서 실행한다 (원본 초안은 승인되지 않은 상태로 남는다).
"""

import argparse
import base64
import json
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
PHOTOS = {"s01_complete": AI / "server/data/benchmark/static_spatial_v1/images/s01_complete_01.jpg",
          "s01_incomplete": AI / "server/data/benchmark/static_spatial_v1/images/s01_incomplete_01.jpg"}


def call(port, method, path, body=None, timeout=60):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def b64(p):
    return "data:image/jpeg;base64," + base64.b64encode(Path(p).read_bytes()).decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", default="nespresso_auto")
    ap.add_argument("--port", type=int, default=8811)
    a = ap.parse_args()
    out = AI / "server/runs" / time.strftime("scenario_e2e_real_%Y%m%d_%H%M%S")
    store = out / "store"
    (store / "skills").mkdir(parents=True)
    shutil.copytree(AI / "server/data/store/skills" / a.skill, store / "skills" / a.skill)
    log = open(out / "server.log", "w", encoding="utf-8")
    srv = subprocess.Popen([sys.executable, str(AI / "server/scripts/whatnext_server.py"), "--start-models", "--port", str(a.port),
                            "--store", str(store)], stdout=log, stderr=subprocess.STDOUT, cwd=str(AI))
    steps = []

    def rec(name, st, body, keep=("status", "result", "answer", "source", "ui", "latency_ms", "recognized", "skill_id",
                                  "title", "candidates", "within_deadline", "evidence", "reason", "answerability")):
        d = {k: body.get(k) for k in keep if isinstance(body, dict) and k in body}
        steps.append({"step": name, "http": st, **d})
        print(f"[{name}] {st} {json.dumps(d, ensure_ascii=False)[:300]}", flush=True)
    try:
        for _ in range(240):
            try:
                if call(a.port, "GET", "/api/skills", timeout=2)[0] == 200:
                    break
            except Exception:
                pass
            time.sleep(1)
        st, b = call(a.port, "GET", "/api/skills")
        rec("1 수행자 목록 (승인 전)", st, {"skill_id": [s["skill_id"] for s in b]})
        st, b = call(a.port, "POST", f"/api/expert/skills/{a.skill}/approve", {"criteria_confirmed": True})
        rec("2 전수자 승인", st, b)
        st, b = call(a.port, "POST", "/api/recognize", {"image_base64": b64(PHOTOS["s01_complete"])}, timeout=120)
        rec("3 장비 인식", st, b)
        st, v = call(a.port, "POST", "/api/sessions", {"skill_id": a.skill})
        sid = v["session_id"]
        rec("4 세션 시작", st, {"status": v["step"]["instruction"], "ui": v["step"]["capability"]})
        for name, p in (("5a 상태 확인 (컵 정상)", PHOTOS["s01_complete"]), ("5b 상태 확인 (컵 없음/어긋남)", PHOTOS["s01_incomplete"])):
            st, b = call(a.port, "POST", f"/api/sessions/{sid}/check", {"image_base64": b64(p), "meta": {"step_id": "s01"}})
            rec(name, st, b)
        for q in ("컵은 어디에 놓아요?", "캡슐 수거함은 얼마나 자주 비워요?"):
            st, b = call(a.port, "POST", f"/api/sessions/{sid}/ask", {"question": q})
            rec(f"6 질문: {q}", st, b)
        st, reqs = call(a.port, "GET", "/api/expert/requests")
        rid = next((r["request_id"] for r in reqs if "수거함" in r["question"]), None)
        st, b = call(a.port, "POST", f"/api/expert/requests/{rid}/answer", {"skill_id": a.skill, "answer": "캡슐이 10개쯤 차면 비워 주세요."})
        rec("7 전수자 답변", st, {"status": b.get("request", {}).get("status")})
        st, b = call(a.port, "GET", f"/api/sessions/{sid}/answers")
        rec("8 수행자 알림", st, {"answer": [x["answer"] for x in b["answers"]]})
        st, b = call(a.port, "POST", f"/api/sessions/{sid}/ask", {"question": "수거함 언제 비워야 해요?"})
        rec("9 같은 질문 다시", st, b)
    finally:
        srv.terminate()
        try:
            srv.wait(30)
        except Exception:
            srv.kill()
        subprocess.run(["taskkill", "/F", "/IM", "llama.exe"], capture_output=True)
        (out / "steps.json").write_text(json.dumps(steps, ensure_ascii=False, indent=1), encoding="utf-8")
        print("→", out)


if __name__ == "__main__":
    main()
