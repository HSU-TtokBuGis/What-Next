"""전수자–수행자 시나리오 E2E (실제 서버 HTTP + 실제 모델), Skill 4개 전부. E24.

  ai/.venv/Scripts/python server/scripts/scenario_e2e_all.py [--preset gpu8]

store를 임시 폴더로 복사해 whatnext_server(--start-models)를 띄우고, Skill마다:
  전수자  검토 화면 → 승인(자체 검사 자동)
  수행자  장비 인식 → 세션 → 모든 Step: 안내·참고/시작 전 장면 → 상태 확인(완료 장면 frame) 또는 직접 확인 → 다음
  질문    답 있는 질문 1 · 답 없는 질문 1 (→ 전수자 질문함) · 근거 영상 클립
  누적    전수자가 답변 → 같은 질문 다시 → 전수자 답변으로 즉시 답
  번들    온디바이스 번들
각 단계 통과/실패와 지연을 기록한다.
"""

import argparse
import base64
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp_multi_object import GT, match_steps  # noqa: E402
from whatnext.expert.media import frame_at  # noqa: E402

SKILLS = {"nespresso_auto": ("컵은 어디에 놓아요?", "물통은 어디에 있어요?"),
          "dyson_auto": ("온도 조절은 어떤 버튼이에요?", "필터 청소는 어떻게 해요?"),
          "buds_auto": ("빨간 불은 무슨 뜻이에요?", "완충까지 얼마나 걸려요?"),
          "printer_auto": ("전원선은 어디에 꽂아요?", "토너는 어떻게 교체해요?")}


def call(port, method, path, body=None, timeout=90, raw=False):
    # 이 PC는 앱 없이 순수 http.server로도 루프백 연결의 ~10%가 WinError 10054로 끊긴다 (환경 문제, E24) → GET만 재시도
    for attempt in range(4 if method == "GET" else 1):
        try:
            return _call(port, method, path, body, timeout, raw)
        except ConnectionResetError:
            if attempt == (3 if method == "GET" else 0):
                raise
            time.sleep(0.5)


def _call(port, method, path, body=None, timeout=90, raw=False):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
            return r.status, (data if raw else json.loads(data)), round((time.perf_counter() - t0) * 1000)
    except urllib.error.HTTPError as e:
        return e.code, (e.read() if raw else json.loads(e.read() or b"{}")), round((time.perf_counter() - t0) * 1000)


def b64(jpg):
    return "data:image/jpeg;base64," + base64.b64encode(jpg).decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8822)
    ap.add_argument("--preset", default="none")
    a = ap.parse_args()
    out = AI / "server/runs" / time.strftime(f"scenario_e2e_all_{a.preset}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    from whatnext.store import Store
    store = Path(tempfile.mkdtemp(prefix="wn_e24_"))
    st_obj = Store(store)
    for sid in SKILLS:                      # import_skill_dir: Skill 안의 경로를 새 store 기준으로 바꾼다
        st_obj.import_skill_dir(AI / "server/data/store/skills" / sid)
        sk = st_obj.read_json(sid, "skill.json")
        sk["status"] = "draft"
        sk.get("review", {}).pop("selftest", None)
        st_obj.write_json(sid, "skill.json", sk)
    log = open(out / "server.log", "w", encoding="utf-8")
    srv = subprocess.Popen([str(AI / ".venv/Scripts/python"), "-u", "-X", "utf8", "-X", "faulthandler", str(AI / "server/scripts/whatnext_server.py"),
                            "--start-models", "--port", str(a.port), "--store", str(store), "--preset", a.preset],
                           stdout=log, stderr=subprocess.STDOUT)
    report = {"preset": a.preset, "skills": {}}
    try:
        for _ in range(300):
            try:
                if call(a.port, "GET", "/api/skills", timeout=3)[0] == 200:
                    break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(2)
        else:
            raise SystemExit("서버가 뜨지 않음")
        for sid, (q_ok, q_no) in SKILLS.items():
            R = {"stages": {}}
            st = R["stages"]
            # ---- 전수자: 검토 → 승인 ----
            c, v, _ = call(a.port, "GET", f"/api/expert/skills/{sid}/review")
            st["expert_review"] = c == 200 and len(v.get("steps", [])) > 0
            # ---- 전수자: 설명서 제안 → 하나 승인 (승인 전 초안이어야 주의사항이 Step에 들어간다) ----
            c, ext, _ = call(a.port, "GET", f"/api/expert/skills/{sid}/external")
            sug = ext.get("suggestions") or [] if c == 200 else []
            R["manual"] = {"source": ext.get("source"), "model": ext.get("model"), "n_suggestions": len(sug),
                           "n_conflict": sum(s.get("status") == "conflict_warning" for s in sug)}
            st["manual_suggestions"] = len(sug) > 0
            pick = next((i for i, s in enumerate(sug) if s.get("status") == "suggested"), None)
            if pick is not None:
                c, r, _ = call(a.port, "POST", f"/api/expert/skills/{sid}/external/approve", {"indices": [pick]})
                R["manual"]["approved"] = {"kind": sug[pick]["kind"], "text": sug[pick]["text"][:60]}
                st["manual_approve"] = c == 200 and r.get("approved") == [pick]
            c, v, ms = call(a.port, "POST", f"/api/expert/skills/{sid}/approve", {"criteria_confirmed": True}, timeout=300)
            st["expert_approve"] = c == 200
            if c != 200:
                print("   approve 실패:", c, str(v)[:300], flush=True)
            R["selftest_vetoed"] = (v.get("selftest") or {}).get("vetoed") if c == 200 else v
            # ---- 수행자: 인식 ----
            video = AI / GT[sid]["video"]
            gts = GT[sid]["steps"]
            c, v, ms = call(a.port, "POST", "/api/recognize", {"image_base64": b64(frame_at(video, sum(gts[0]["t"]) / 2))})
            R["recognized_as"], R["recognize_ms"] = v.get("skill_id"), ms
            st["recognize"] = v.get("skill_id") == sid
            # ---- 세션: 모든 Step ----
            c, view, _ = call(a.port, "POST", "/api/sessions", {"skill_id": sid})
            if c != 200 or "session_id" not in view:
                print("   세션 실패:", c, str(view)[:300], flush=True)
                R["passed"], R["total"] = sum(bool(x) for x in st.values()), len(st) + 6
                report["skills"][sid] = R
                continue
            sess = view["session_id"]
            proc = json.loads((store / "skills" / sid / "procedure.json").read_text(encoding="utf-8"))
            gt_of = dict(zip([s["step_id"] for s in proc["steps"]], match_steps(proc["steps"], gts)))
            gt_by = {g["id"]: g for g in gts}
            steps, ok_all, loc_http = [], True, []
            for i in range(view["n_steps"]):
                s = view["step"]
                row = {"step": s["step_id"], "capability": s["capability"], "instruction": s["instruction"][:40]}
                for key in ("reference_image_url", "reference_before_url"):
                    if s.get(key):
                        row[key.split("_")[1]] = call(a.port, "GET", s[key], raw=True)[0] == 200
                g = gt_by.get(gt_of.get(s["step_id"]))
                if (s.get("target") or {}).get("locatable") and g:      # 작업 위치 영역 (9라운드): 시작 +1 s 화면에서
                    c, lr, _ = call(a.port, "POST", f"/api/sessions/{sess}/locate",
                                    {"image_base64": b64(frame_at(video, g["t"][0] + 1.0)), "meta": {"step_id": s["step_id"]}})
                    row["target"] = (lr.get("match") or {}).get("method") if (lr.get("guidance") or {}).get("target_region") else None
                    row["locate_ms"] = lr.get("latency_ms")
                    loc_http.append(c == 200 and not lr.get("error"))
                if s["capability"] in ("AUTO_VERIFY", "AI_ASSIST") and s.get("check_input") == "frame" and g:
                    c, r, ms = call(a.port, "POST", f"/api/sessions/{sess}/check", {"image_base64": b64(frame_at(video, g["complete_t"]))})
                    row.update(check=(r.get("ui") or {}).get("state") or r.get("status"), check_ms=r.get("latency_ms"), http=c)
                    ok_all &= c == 200
                if s.get("manual_allowed") and row.get("check") != "COMPLETE":
                    c, _, _ = call(a.port, "POST", f"/api/sessions/{sess}/manual_confirm")
                    row["manual_confirm"] = c == 200
                    ok_all &= c == 200
                steps.append(row)
                if i + 1 < view["n_steps"]:
                    c, view, _ = call(a.port, "POST", f"/api/sessions/{sess}/next")
                    ok_all &= c == 200 and view.get("moved", True)
            R["steps"] = steps
            st["walk_all_steps"] = ok_all and len(steps) == len(proc["steps"])
            st["target_locate"] = bool(loc_http) and all(loc_http)
            R["target_shown"] = f"{sum(1 for r in steps if r.get('target'))}/{len(loc_http)}"
            # ---- 질문 ----
            c, r1, ms1 = call(a.port, "POST", f"/api/sessions/{sess}/ask", {"question": q_ok})
            R["qa_answerable"] = {"q": q_ok, "status": r1.get("status"), "answer": (r1.get("answer") or "")[:90], "ms": r1.get("latency_ms"),
                                  "clip": bool(r1.get("clip"))}
            if r1.get("clip"):
                R["qa_answerable"]["clip_http"] = call(a.port, "GET", r1["clip"]["url"], raw=True, timeout=120)[0]
            c, r2, _ = call(a.port, "POST", f"/api/sessions/{sess}/ask", {"question": q_no})
            R["qa_unanswerable"] = {"q": q_no, "status": r2.get("status"), "request_id": r2.get("request_id")}
            st["qa_answer"] = r1.get("status") == "ANSWERED"
            st["qa_escalate"] = r2.get("status") == "NEEDS_EXPERT" and bool(r2.get("request_id"))
            # ---- 전수자 답변 → 누적 ----
            if r2.get("request_id"):
                c, _, _ = call(a.port, "POST", f"/api/expert/requests/{r2['request_id']}/answer",
                               {"skill_id": sid, "answer": f"(전수자 답변 테스트) {q_no}에 대한 현장 답변입니다."})
                c2, upd, _ = call(a.port, "GET", f"/api/sessions/{sess}/answers")
                c3, r3, _ = call(a.port, "POST", f"/api/sessions/{sess}/ask", {"question": q_no})
                st["expert_answer_loop"] = c == 200 and len(upd.get("answers", [])) >= 1 and r3.get("status") == "ANSWERED" \
                    and r3.get("source") == "expert_qna"
            # ---- 번들 ----
            c, bd, _ = call(a.port, "GET", f"/api/skills/{sid}/bundle")
            st["bundle"] = c == 200 and len(bd.get("steps", [])) == len(proc["steps"])
            R["passed"] = sum(bool(x) for x in st.values())
            R["total"] = len(st)
            report["skills"][sid] = R
            print(f"## {sid}: {R['passed']}/{R['total']} 통과  영역 표시 {R.get('target_shown')}  {st}", flush=True)
            for row in steps:
                print("   ", row, flush=True)
            print("   Q&A:", R["qa_answerable"], "|", R["qa_unanswerable"], flush=True)
    finally:
        srv.terminate()
        try:
            srv.wait(60)
        except Exception:  # noqa: BLE001
            srv.kill()
        log.close()
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-Process | Where-Object { $_.ProcessName -like 'llama*' } | Stop-Process -Force -ErrorAction SilentlyContinue"])
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("→", out)


if __name__ == "__main__":
    main()
