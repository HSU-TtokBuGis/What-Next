"""AI 서버 API 계약 점검 — 앱·백엔드가 쓰는 요청을 정해진 순서로 보내고 응답을 기록한다.

같은 순서를 진짜 AI 서버와 가짜 AI 서버에 보내 '응답 모양'(키·값 종류)을 비교하는 데 쓴다 (compare_contract.py).
기록은 팀 API 문서(docs/AI_API_GUIDE.md)의 응답 예시로도 쓴다.

  python ai/mock/contract_probe.py http://127.0.0.1:8800 out.json [--key 접속키] [--no-upload]

이미지: Skill의 전수자 장면(작업 전 before.jpg / 완료 reference.jpg)을 수행자 화면처럼 보낸다.
주의: 질문 전달·초안 수정·승인을 실제로 하므로 '버려도 되는 store'로 띄운 서버에만 쓴다.
"""

import base64
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent / "server/data/store/skills"
TINY_MP4 = HERE / "clips"                      # 업로드 시험용으로 클립 하나를 '전수자 영상'처럼 보낸다


class Probe:
    def __init__(self, base, key=None):
        self.base, self.key, self.rows = base.rstrip("/"), key, []

    def call(self, name, method, path, body=None, *, raw=None, ctype="application/json", headers=None, timeout=120):
        h = {"Content-Type": ctype, **(headers or {})}
        if self.key:
            h["X-Access-Key"] = self.key
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                status, ct, buf = r.status, r.headers.get("Content-Type", ""), r.read()
                extra = {k: r.headers.get(k) for k in ("Content-Range", "Accept-Ranges") if r.headers.get(k)}
        except urllib.error.HTTPError as e:
            status, ct, buf, extra = e.code, e.headers.get("Content-Type", ""), e.read(), {}
        ms = round((time.perf_counter() - t0) * 1000)
        row = {"name": name, "method": method, "path": path, "status": status, "content_type": ct.split(";")[0], "ms": ms}
        if body is not None:
            row["request"] = _shorten(body)
        if raw is not None:
            row["request_bytes"] = len(raw)
        if extra:
            row["headers"] = extra
        if "json" in ct:
            row["response"] = json.loads(buf.decode("utf-8"))
        else:
            row["response_bytes"] = len(buf)
        self.rows.append(row)
        print(f"{status} {ms:5d}ms  {name}", flush=True)
        return row.get("response")


def _shorten(v):
    """기록에서 base64 이미지는 줄인다 (문서 예시용)."""
    if isinstance(v, dict):
        return {k: _shorten(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_shorten(x) for x in v[:2]] + (["…"] if len(v) > 2 else [])
    if isinstance(v, str) and len(v) > 200 and (v.startswith("data:image") or v[:20].isalnum()):
        return v[:40] + f"…(base64 {len(v)}자)"
    return v


def img(skill, step, kind):
    p = SKILLS / skill / "reference_frames" / (f"{step}_before.jpg" if kind == "before" else f"{step}.jpg")
    return "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode()


def run(base, out, key=None, upload=True):
    P = Probe(base, key)
    c = P.call
    # ---------------- 수행자: 장비·레슨 목록 ----------------
    c("skills.list", "GET", "/api/skills")
    c("skills.get", "GET", "/api/skills/buds_auto")
    c("skills.step", "GET", "/api/skills/buds_auto/steps/s01")
    c("recognize", "POST", "/api/recognize", {"image_base64": img("buds_auto", "s01", "before")})
    # ---------------- 레슨 세션 (버즈: AI 확인 Step) ----------------
    v = c("sessions.start", "POST", "/api/sessions", {"skill_id": "buds_auto"})
    sid = v["session_id"]
    c("sessions.get", "GET", f"/api/sessions/{sid}")
    c("events", "POST", f"/api/sessions/{sid}/events", {"type": "user_action", "client_ts": int(time.time() * 1000), "action": "lesson_try", "step_id": "s01"})
    c("baseline", "POST", f"/api/sessions/{sid}/baseline", {"image_base64": img("buds_auto", "s01", "before")})
    meta = {"step_id": "s01", "check_mode": "LESSON_AUTO", "trigger_reason": "stream"}
    c("check.claim_too_early", "POST", f"/api/sessions/{sid}/check",
      {"image_base64": img("buds_auto", "s01", "before"), "meta": {**meta, "check_mode": "LESSON_CLAIM", "trigger_reason": "user_claim"}})
    c("check.stream_before", "POST", f"/api/sessions/{sid}/check", {"image_base64": img("buds_auto", "s01", "before"), "meta": meta})
    for i in range(4):
        c(f"check.stream_done_{i + 1}", "POST", f"/api/sessions/{sid}/check", {"image_base64": img("buds_auto", "s01", "complete"), "meta": meta})
    c("check.claim_done", "POST", f"/api/sessions/{sid}/check",
      {"image_base64": img("buds_auto", "s01", "complete"), "meta": {**meta, "check_mode": "LESSON_CLAIM", "trigger_reason": "user_claim"}})
    c("locate", "POST", f"/api/sessions/{sid}/locate", {"image_base64": img("buds_auto", "s01", "complete"), "meta": {"step_id": "s01"}})
    c("check.stale_step", "POST", f"/api/sessions/{sid}/check", {"image_base64": img("buds_auto", "s01", "complete"), "meta": {**meta, "step_id": "s03"}})
    c("check.no_image", "POST", f"/api/sessions/{sid}/check", {"meta": meta})
    c("media.reference", "GET", "/api/skills/buds_auto/steps/s01/reference.jpg")
    c("media.before", "GET", "/api/skills/buds_auto/steps/s01/before.jpg")
    clip = v["step"]["lesson_clip"]["url"]
    c("media.lesson_clip_range", "GET", clip, headers={"Range": "bytes=0-1023"})
    c("sessions.next", "POST", f"/api/sessions/{sid}/next")
    c("sessions.previous", "POST", f"/api/sessions/{sid}/previous")
    c("sessions.next_again", "POST", f"/api/sessions/{sid}/next")
    # ---------------- 질문 ----------------
    c("ask.fast_next", "POST", f"/api/sessions/{sid}/ask", {"question": "다음 단계는 뭐예요?"})
    c("ask.fast_how", "POST", f"/api/sessions/{sid}/ask", {"question": "이거 어떻게 해요?"})
    c("ask.fast_done", "POST", f"/api/sessions/{sid}/ask", {"question": "다 됐는지 어떻게 알아요?"})
    c("ask.grounded", "POST", f"/api/sessions/{sid}/ask", {"question": "잘못하면 어떻게 돼요?"})
    r = c("ask.escalated", "POST", f"/api/sessions/{sid}/ask", {"question": "이 제품 보증기간이 얼마나 돼요?"})
    c("ask.safety", "POST", f"/api/sessions/{sid}/ask", {"question": "케이스에서 탄내가 나요"})
    e = c("escalate", "POST", f"/api/sessions/{sid}/escalate", {"question": "이어폰 좌우는 어떻게 구분해요?"})
    c("answers.before", "GET", f"/api/sessions/{sid}/answers")
    # ---------------- 직접 확인 Step (네스프레소 s06: AI 참고 의견) ----------------
    v2 = c("sessions.start_nespresso", "POST", "/api/sessions", {"skill_id": "nespresso_auto"})
    sid2 = v2["session_id"]
    while v2["step"]["capability"] != "ASSISTED_MANUAL" and not v2["is_last"]:
        v2 = P.call("sessions.next(move)", "POST", f"/api/sessions/{sid2}/next")
    st2 = v2["step"]["step_id"]
    P.rows[-1]["name"] = "sessions.next_to_manual_step"
    m2 = {"step_id": st2, "check_mode": "LESSON_AUTO", "trigger_reason": "stream"}
    for i in range(3):
        c(f"check.manual_step_{i + 1}", "POST", f"/api/sessions/{sid2}/check", {"image_base64": img("nespresso_auto", st2, "complete"), "meta": m2})
    c("manual_confirm", "POST", f"/api/sessions/{sid2}/manual_confirm", {})
    # ---------------- 전수자 ----------------
    c("expert.skills", "GET", "/api/expert/skills")
    rv = c("expert.review", "GET", "/api/expert/skills/dyson_auto/review")
    s0 = rv["steps"][0]["step_id"]
    c("expert.edits_bad", "POST", "/api/expert/skills/dyson_auto/edits",
      {"steps": {s0: {"instruction": rv["steps"][0]["instruction"], "complete": ["레버가 위쪽으로 올라가며 화면 기준으로 왼쪽을 향하고 있습니다."]}}})
    c("expert.edits_good", "POST", "/api/expert/skills/dyson_auto/edits",
      {"steps": {s0: {"instruction": rv["steps"][0]["instruction"], "complete": ["전원 레버가 위로 올라가 있다."]}}})
    c("expert.draft_reference", "GET", f"/api/expert/skills/dyson_auto/steps/{s0}/reference.jpg")
    c("expert.requests_open", "GET", "/api/expert/requests")
    c("expert.requests_all", "GET", "/api/expert/requests/all")
    c("expert.answer", "POST", f"/api/expert/requests/{e['request_id']}/answer",
      {"skill_id": "buds_auto", "answer": "이어폰 안쪽에 L·R 표시가 있어요."})
    c("answers.after", "GET", f"/api/sessions/{sid}/answers")
    c("ask.after_expert_answer", "POST", f"/api/sessions/{sid}/ask", {"question": "이어폰 좌우는 어떻게 구분해요?"})
    c("expert.approve", "POST", "/api/expert/skills/dyson_auto/approve", {"criteria_confirmed": True})
    c("skills.list_after_approve", "GET", "/api/skills")
    if upload:
        vid = sorted(TINY_MP4.glob("printer_auto_*.mp4"))[0].read_bytes()
        job = c("expert.upload_video", "POST", "/api/expert/videos?skill_id=probe_job_01&title=%ED%94%84%EB%A6%B0%ED%84%B0%20%EC%A1%B0%EB%A6%BD&equipment=%ED%94%84%EB%A6%B0%ED%84%B0",
                raw=vid, ctype="video/mp4")
        c("expert.job_running", "GET", f"/api/expert/jobs/{job['job_id']}")
        for _ in range(1200):                          # 진짜 분석은 몇 분 걸린다
            j = P.call("expert.job_poll", "GET", f"/api/expert/jobs/{job['job_id']}")
            P.rows.pop()
            if j["status"] in ("done", "failed"):
                break
            time.sleep(1)
        c("expert.job_finished", "GET", f"/api/expert/jobs/{job['job_id']}")
    c("error.unknown_skill", "GET", "/api/skills/no_such_skill")
    c("error.unknown_session", "POST", "/api/sessions/nope/next")
    Path(out).write_text(json.dumps({"base": base, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "rows": P.rows}, ensure_ascii=False, indent=1),
                         encoding="utf-8")
    return P.rows


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    key = sys.argv[sys.argv.index("--key") + 1] if "--key" in sys.argv else None
    if key in args:
        args.remove(key)
    run(args[0], args[1], key=key, upload="--no-upload" not in sys.argv)
