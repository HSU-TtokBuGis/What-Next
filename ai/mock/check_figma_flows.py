"""Figma 화면 흐름 점검 — 앱·백엔드 없이, AI API 가이드(ai/AI_API_GUIDE.md)에 적힌 요청만으로
Figma 화면마다 필요한 값이 AI 서버에서 실제로 오는지 확인한다. (가짜 AI 서버를 이 안에서 띄운다. GPU·네트워크 없음)

화면 규칙은 가이드 §6(상태 막대·결과 시트), §7(질문 출처 칩), §9(내 작업 진행률)를 그대로 옮겼다.
프론트·백엔드 팀이 앱을 만들 때 "이 응답이면 이 화면"을 확인하는 기준표로도 쓸 수 있다.

  ai/mock/.venv/Scripts/python ai/mock/check_figma_flows.py        (macOS: ai/mock/.venv/bin/python)
결과: 화면별 OK/FAIL 표. 하나라도 FAIL이면 종료 코드 1.
"""
import base64
import json
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mock_ai_server as M  # noqa: E402



def jpg(name="s01_before.jpg"):
    """수행자 카메라 사진 대신 쓰는 대체 JPEG (가짜 판정은 화면 내용을 보지 않는다)"""
    return "data:image/jpeg;base64," + base64.b64encode(M.placeholder_jpeg(name)).decode()


# ---------- 가이드 §6·§7·§9 규칙 (앱이 구현할 규칙 그대로) ----------
def meter(r):
    """§6-1 상태 알약: 위에서부터 처음 맞는 줄 → (문구, 막대 %)"""
    ev = r.get("evidence") or {}
    rule, sc = ev.get("rule") or "", ev.get("selfcal") or {}
    if r.get("assist"):
        if r["assist"].get("similar"):
            return "AI가 보기에 완료 장면과 비슷해요", 85
        return "AI가 완료 장면과 비교하는 중", 10 if sc.get("rule") == "selfcal_no_change" else 40
    if rule in ("no_target", "target_outside_zone"):
        return "대상이 화면 안에 보이게 해 주세요", 10
    if r.get("status") == "COMPLETE":
        return "거의 됐어요! 그대로 잠깐만요", 90
    if rule.startswith("complete_low"):
        return "거의 됐어요", 70
    if ev.get("choice") == "in_progress":
        return "진행 중이에요", 45
    if sc.get("rule") == "selfcal_no_change":
        return "아직 시작 전이에요", 12
    return "AI가 지켜보고 있어요", 25


def sheet(r, failed=False):
    """§6-2 [다 했어요] 결과 시트"""
    if failed:
        return "다시 확인·문제"
    if r.get("confirmed") is True:
        return "통과"
    if r.get("status") == "MANUAL":
        return "직접 확인·바뀐 게 없음" if r.get("hint") else "직접 확인·완료 장면과 같나요"
    return "다시 확인·hint" if r.get("hint") else "다시 확인·다른 부분"


def chip(r):
    """§7-1 질문 출처 칩"""
    if r.get("status") == "NEEDS_EXPERT":
        return "전수자에게 전달됨"
    src = r.get("source")
    if src == "expert_qna":
        return "전수자 답변"
    if src == "fast_path":
        return "레슨 안내" if r.get("intent") in ("how", "done", "mistake", "current", "caution") else "작업 순서 안내"
    kinds = [s.get("kind") for s in r.get("sources") or []]
    if src == "expert_video" and kinds and all(k in ("manual", "external") for k in kinds):
        return "설명서"
    return "전수자 영상" if src == "expert_video" else src


STAGE_PCT = {"queued": 2, "stt": 5, "activity": 15, "observe": 20, "structure": 60, "validate": 72, "references": 76,
             "recognition": 80, "refine": 85, "capability": 90, "targets": 95, "done": 100}      # §9 진행률 표


def work_chip(job=None, skill=None):
    """§9 전수자 '내 작업' 상태 칩 (job 또는 skill 하나로)"""
    if job is not None:
        if job["status"] == "failed":
            return "분석 실패", None
        if job["status"] in ("queued", "running"):
            return "AI 분석 중", STAGE_PCT.get(job.get("stage") or job["status"], 2)
    return ("승인됨" if skill["status"] == "approved" else "검토 대기"), None


# ---------- HTTP ----------
class Client:
    def __init__(self, base):
        self.base = base

    def call(self, method, path, body=None, *, raw=None, ctype="application/json", headers=None, timeout=30):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={"Content-Type": ctype, **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                buf, ct, st, h = r.read(), r.headers.get("Content-Type", ""), r.status, dict(r.headers)
        except urllib.error.HTTPError as e:
            buf, ct, st, h = e.read(), e.headers.get("Content-Type", ""), e.code, dict(e.headers)
        return st, (json.loads(buf) if "json" in ct and buf else buf), h

    def ok(self, method, path, body=None, **k):
        st, j, _ = self.call(method, path, body, **k)
        if st >= 400:
            raise AssertionError(f"{method} {path} → {st} {j}")
        return j


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    tmp = Path(tempfile.mkdtemp(prefix="wn_figma_"))
    app = M.build(tmp / "state", reset=True, latency_ms=0, analysis_seconds=2.0)
    httpd = app.serve("127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    A = Client(f"http://127.0.0.1:{httpd.server_address[1]}")
    rows = []

    def check(screen, got, want):
        rows.append((screen, got == want if not callable(want) else bool(want(got)), got))

    def cfg(**k):
        A.ok("POST", "/mock/config", {"check": "normal", "pass_after": 4, "locate": "box", "recognize": "auto",
                                      "analysis": "normal", "clips": "on", "latency_ms": 0, **k})

    def chk(sid, step_id, claim=False, frames=None):
        body = {"meta": {"step_id": step_id, "trigger_reason": "user_claim" if claim else "stream",
                         "check_mode": "LESSON_CLAIM" if claim else "LESSON_AUTO"}}
        if frames:
            body["frames"] = frames
        else:
            body["image_base64"] = jpg()
        return A.ok("POST", f"/api/sessions/{sid}/check", body)

    try:
        # ── 연동 기본 (가이드 §2) ──
        st, _, h = A.call("OPTIONS", "/api/sessions", headers={"Origin": "http://localhost:8081", "Access-Control-Request-Method": "POST"})
        check("브라우저(Expo 웹) 사전 요청 CORS", (st, h.get("Access-Control-Allow-Origin")), (204, "*"))
        st, skills, h = A.call("GET", "/api/skills", headers={"Origin": "http://localhost:8081"})
        check("일반 응답 CORS 헤더", h.get("Access-Control-Allow-Origin"), "*")

        # ── 장비 선택 · 인식 (§5-1, §5-2) ──
        check("장비 선택 · 레슨 목록", sorted(s["skill_id"] for s in skills), sorted(M.APPROVED))
        check("장비 선택 · 장비 이름(묶음용)", all(s.get("equipment") for s in skills), True)
        r = A.ok("POST", "/api/recognize", {"image_base64": jpg()})
        check("카메라 인식 · 인식됨", (r["contract"], r["recognized"], r["skill_id"]), ("skill_recognition/1", True, "buds_auto"))
        cfg(recognize="ambiguous")
        r = A.ok("POST", "/api/recognize", {"image_base64": jpg()})
        check("카메라 인식 · 후보가 비슷함(목록에서 고르기)", (r["recognized"], r["ambiguous"], len(r["candidates"]) >= 2), (False, True, True))
        cfg(recognize="none")
        check("카메라 인식 · 실패", A.ok("POST", "/api/recognize", {"image_base64": jpg()})["recognized"], False)
        cfg()

        # ── 레슨 · 배우기 (§5-3) ──
        v = A.ok("POST", "/api/sessions", {"skill_id": "buds_auto"})
        sid, st0 = v["session_id"], v["step"]
        check("레슨 소개 · 단계 수·제목", (v["n_steps"], bool(v.get("skill_title"))), (5, True))
        check("배우기 · 영상 (lesson_clip)", bool(st0.get("lesson_clip") and st0["lesson_clip"].get("url")), True)
        stc, clip, hh = A.call("GET", st0["lesson_clip"]["url"], headers={"Range": "bytes=0-1023"})
        check("배우기 · 영상 부분 재생(Range 206)", (stc, len(clip), "bytes 0-1023/" in (hh.get("Content-Range") or "")), (206, 1024, True))
        check("배우기 · 이렇게 되면 완료(기준·완료 장면)", bool(st0["completion_criteria"] and st0["reference_image_url"]), True)
        sti, img, _ = A.call("GET", st0["reference_image_url"])
        check("배우기 · 완료 장면 사진", (sti, img[:2]), (200, b"\xff\xd8"))
        check("배우기 · 전수자 설명", bool(st0.get("expert_speech")), True)
        cfg(clips="off")
        v_nc = A.ok("POST", "/api/sessions", {"skill_id": "buds_auto"})["step"]
        check("배우기 · 사진 대체 (영상 없음 → 시작 전/완료 사진)", (v_nc["lesson_clip"], bool(v_nc["reference_before_url"])), (None, True))
        cfg()

        # ── 해보기 · 상태 막대 (§6-1) ──
        check("해보기 · AI 확인 단계인가", (st0["visual_check"]["available"], st0["capability"]), (True, "AI_ASSIST"))
        bl = A.ok("POST", f"/api/sessions/{sid}/baseline", {"image_base64": jpg()})
        check("해보기 · 작업 전 화면 등록", bl["baseline"], True)
        cfg(pass_after=6)
        seq = [chk(sid, "s01") for _ in range(7)]
        for r, (name, pct) in zip(seq, [("시작 전", 12), ("관찰", 25), ("관찰(계속)", 25), ("진행", 45), ("거의", 70), ("유지", 90), ("유지·확정", 90)]):
            check(f"해보기 · {name} {pct}%", meter(r)[1], pct)
        check("해보기 · 완료 1번째는 아직 통과 아님", seq[5]["confirmed"], False)
        check("결과 · 통과 바텀시트 · AI (연속 완료)", sheet(seq[6]), "통과")
        cfg()
        loc = A.ok("POST", f"/api/sessions/{sid}/locate", {"image_base64": jpg(), "meta": {"step_id": "s01"}})
        tr = (loc.get("guidance") or {}).get("target_region") or {}
        check("해보기 · \"여기\" 상자 (0~1 좌표)", all(0 <= tr.get(k, -1) <= 1 for k in ("x", "y", "width", "height")), True)
        cfg(locate="none")
        loc = A.ok("POST", f"/api/sessions/{sid}/locate", {"image_base64": jpg(), "meta": {"step_id": "s01"}})
        check("해보기 · 시야 주의 (\"여기\" 못 찾음 → null)", (loc.get("guidance") or {}).get("target_region"), None)
        cfg()
        st_stale, j, _ = A.call("POST", f"/api/sessions/{sid}/check", {"image_base64": jpg(), "meta": {"step_id": "s03"}})
        check("단계가 바뀐 뒤 도착한 판정 → 409 stale (무시)", (st_stale, j.get("stale")), (409, True))

        # ── [다 했어요] 결과 시트 (§6-2) ──
        v2 = A.ok("POST", f"/api/sessions/{sid}/next")
        s2 = v2["step"]["step_id"]
        A.ok("POST", f"/api/sessions/{sid}/baseline", {"image_base64": jpg()})
        r = chk(sid, s2, claim=True)
        check("결과 · 다시 확인 · 시작 전 (hint NO_CHANGE)", (sheet(r), (r.get("hint") or {}).get("code")), ("다시 확인·hint", "NO_CHANGE"))
        cfg(check="never")
        chk(sid, s2), chk(sid, s2)
        check("결과 · 다시 확인 · 미확인", sheet(chk(sid, s2, claim=True)), "다시 확인·다른 부분")
        cfg(check="error")
        r = chk(sid, s2)
        check("판정 오류 → 통과 아님 (CHECK_ERROR)", (r["status"], r["confirmed"]), ("CHECK_ERROR", False))
        cfg(check="pass")
        check("결과 · 통과 · [다 했어요]", sheet(chk(sid, s2, claim=True)), "통과")
        cfg()
        check("[맞게 했어요] 버튼 보이기 (manual_allowed)", v2["step"]["manual_allowed"], True)
        mc = A.ok("POST", f"/api/sessions/{sid}/manual_confirm", {"step_id": s2})
        check("결과 · 통과 · 직접 확인 (manual_confirm)", mc.get("manual_confirmed", mc.get("view", {}).get("manual_confirmed")) in (True, None), True)

        # 직접 확인 단계 · 시간 상태 단계 · 마지막 단계
        vn = A.ok("POST", "/api/sessions", {"skill_id": "nespresso_auto"})
        nsid = vn["session_id"]
        while vn["step"]["capability"] != "ASSISTED_MANUAL":
            vn = A.ok("POST", f"/api/sessions/{nsid}/next")
        sm = vn["step"]
        check("직접 확인 단계 · AI 참고 의견 가능 (§3-1)", (sm["visual_check"]["available"], bool(sm["reference_image_url"])), (False, True))
        A.ok("POST", f"/api/sessions/{nsid}/baseline", {"image_base64": jpg()})
        rs = [chk(nsid, sm["step_id"]) for _ in range(3)]
        check("해보기 · 직접 확인 (비교 중)", meter(rs[0])[1], 10)
        check("해보기 · 직접 확인 85% (비슷해요)", meter(rs[2])[1], 85)
        check("결과 · 다시 확인 · 직접 (완료 장면과 같나요)", sheet(chk(nsid, sm["step_id"], claim=True)), "직접 확인·완료 장면과 같나요")
        vw = A.ok("POST", "/api/sessions", {"skill_id": "nespresso_auto"})
        wsid = vw["session_id"]
        while vw["step"]["check_input"] != "window" and not vw["is_last"]:
            vw = A.ok("POST", f"/api/sessions/{wsid}/next")
        if vw["step"]["check_input"] == "window":
            n = min(40, max(4, round((vw["step"]["window"] or {}).get("seconds", 3) * 4)))
            cfg(check="pass")
            rw = chk(wsid, vw["step"]["step_id"], frames=[jpg()] * n)
            check(f"기다리는 단계 · 사진 {n}장 묶음 판정", rw["status"], "COMPLETE")
            cfg()
        vl = A.ok("POST", "/api/sessions", {"skill_id": "printer_auto"})
        while not vl["is_last"]:
            vl = A.ok("POST", f"/api/sessions/{vl['session_id']}/next")
        check("결과 · 통과 · 마지막 단계 (is_last)", vl["is_last"], True)
        vp = A.ok("POST", f"/api/sessions/{vl['session_id']}/previous")
        check("이전 단계로 (previous)", vp["is_last"], False)

        # ── 질문 시트 (§7) ──
        q = A.ok("POST", "/api/sessions", {"skill_id": "buds_auto"})
        qsid = q["session_id"]

        def ask(text):
            return A.ok("POST", f"/api/sessions/{qsid}/ask", {"question": text})
        r = ask("이거 어떻게 해요?")
        check("질문 시트 · 레슨 안내", chip(r), "레슨 안내")
        check("질문 답 · 전수자 영상 보기 버튼(clip)", bool((r.get("clip") or {}).get("url")), True)
        check("질문 시트 · 작업 순서 안내", chip(ask("다음 단계는 뭐예요?")), "작업 순서 안내")
        check("질문 시트 · 전수자 영상", chip(ask("케이스 뚜껑은 어떻게 열어요?")), "전수자 영상")
        check("질문 시트 · 설명서", chip(ask("충전 케이스 표시등이 빨간색이면 무슨 뜻이에요?")), "설명서")
        un = ask("보증기간은 얼마나 돼요?")
        check("질문 시트 · 전수자에게 전달됨", (chip(un), bool(un.get("request_id"))), ("전수자에게 전달됨", True))
        esc = A.ok("POST", f"/api/sessions/{qsid}/escalate", {"question": "케이스가 안 닫혀요"})
        check("[도움 요청] 직접 보내기", (esc["status"], bool(esc.get("request_id"))), ("NEEDS_EXPERT", True))
        open_reqs = A.ok("GET", "/api/expert/requests")
        check("전수자 · 받은 도움 요청 목록", any(x["request_id"] == un["request_id"] for x in open_reqs), True)
        A.ok("POST", f"/api/expert/requests/{un['request_id']}/answer", {"skill_id": "buds_auto", "answer": "구입 후 1년이에요."})
        ans = A.ok("GET", f"/api/sessions/{qsid}/answers")["answers"]
        check("수행자 · 전수자 답 도착 (GET /answers)", any(a["answer"] == "구입 후 1년이에요." for a in ans), True)
        allr = A.ok("GET", "/api/expert/requests/all")
        check("보낸 도움 요청 상태 맞추기 (requests/all → answered)",
              next(x["status"] for x in allr if x["request_id"] == un["request_id"]), "answered")
        check("질문 시트 · 전수자 답변 (같은 질문 다시)", chip(ask("보증기간은 얼마나 돼요?")), "전수자 답변")

        # ── 전수자 (§8, §9) ──
        ex = {s["skill_id"]: s for s in A.ok("GET", "/api/expert/skills")}
        check("내 작업 · 승인됨", work_chip(skill=ex["buds_auto"])[0], "승인됨")
        check("내 작업 · 검토 대기", work_chip(skill=ex["dyson_auto"])[0], "검토 대기")
        video = M.PLACEHOLDER_CLIP.read_bytes()
        up = A.ok("POST", "/api/expert/videos?skill_id=figma_check&title=" + quote("새 작업") + "&equipment=" + quote("테스트"),
                  raw=video, ctype="video/mp4")
        time.sleep(0.4)
        job = A.ok("GET", f"/api/expert/jobs/{up['job_id']}")
        label, pct = work_chip(job=job)
        check("영상 업로드 → AI 분석 중 (진행률 %)", (label, isinstance(pct, int)), ("AI 분석 중", True))
        check("분석 중 · 단계 문구 (progress[].message)", bool(job["progress"] and job["progress"][-1].get("message")), True)
        for _ in range(60):
            job = A.ok("GET", f"/api/expert/jobs/{up['job_id']}")
            if job["status"] in ("done", "failed"):
                break
            time.sleep(0.2)
        check("분석 끝 → 검토 대기 (result.skill_id)", (job["status"], (job.get("result") or {}).get("skill_id")), ("done", "figma_check"))
        cfg(analysis="fail")
        jf = A.ok("POST", "/api/expert/videos?skill_id=figma_fail&title=x&equipment=x", raw=video, ctype="video/mp4")
        for _ in range(60):
            jf = A.ok("GET", f"/api/expert/jobs/{jf['job_id']}")
            if jf["status"] in ("done", "failed"):
                break
            time.sleep(0.2)
        check("내 작업 · 분석 실패 (error 문구)", (work_chip(job=jf)[0], bool(jf.get("error"))), ("분석 실패", True))
        cfg()
        rj = A.ok("POST", f"/api/expert/jobs/{jf['job_id']}/retry")
        check("다시 분석 (retry → 새 job)", bool(rj.get("job_id")) and rj["job_id"] != jf["job_id"], True)
        stb, big, _ = A.call("POST", "/api/expert/videos?skill_id=figma_empty&title=x&equipment=x", raw=b"", ctype="video/mp4")
        check("빈 영상 올리기 → 400 + 이유", (stb, "비어" in (big or {}).get("error", "")), (400, True))
        # 큰 영상 나눠 올리기 (가이드 §8-1-1): 시작 → 조각 → 완료 → 같은 job
        up = A.ok("POST", "/api/expert/uploads", {"skill_id": "figma_split", "title": "큰 영상", "equipment": "x"})
        ps = 2000
        for i in range(0, len(video), ps):
            A.ok("POST", f"/api/expert/uploads/{up['upload_id']}/parts/{i // ps}", raw=video[i:i + ps], ctype="application/octet-stream")
        n_parts = (len(video) + ps - 1) // ps
        stat = A.ok("GET", f"/api/expert/uploads/{up['upload_id']}")
        check("큰 영상 나눠 올리기 · 받은 조각 확인", (len(stat["received"]), stat["bytes"]), (n_parts, len(video)))
        js = A.ok("POST", f"/api/expert/uploads/{up['upload_id']}/complete", {"parts": n_parts})
        for _ in range(60):
            js = A.ok("GET", f"/api/expert/jobs/{js['job_id']}")
            if js["status"] in ("done", "failed"):
                break
            time.sleep(0.2)
        check("큰 영상 나눠 올리기 · 완료 → 분석 → 검토 대기", js["status"], "done")

        rv = A.ok("GET", "/api/expert/skills/dyson_auto/review")
        codes = {l["code"] for s in rv["steps"] for l in s.get("lint", [])}
        check("초안 검토 · 완료 기준 경고 · 촬영 방향 (VIEWPOINT)", "VIEWPOINT" in codes, True)
        check("초안 검토 · 완료 기준 경고 · 여러 조건 (MULTI)", "MULTI" in codes, True)
        sti, img, _ = A.call("GET", f"/api/expert/skills/dyson_auto/steps/{rv['steps'][0]['step_id']}/reference.jpg")
        check("초안 검토 · 참고 장면 사진", (sti, img[:2]), (200, b"\xff\xd8"))
        bad = [s for s in rv["steps"] if s.get("lint")]
        rv2 = A.ok("POST", "/api/expert/skills/dyson_auto/edits",
                   {"steps": {s["step_id"]: {"instruction": s["instruction"], "complete": ["스위치가 켜짐 쪽에 있다."]} for s in bad}})
        check("초안 수정 → 경고 다시 계산 (사라짐)", any(s.get("lint") for s in rv2["steps"]), False)
        ap = A.ok("POST", "/api/expert/skills/dyson_auto/approve", {"criteria_confirmed": True}, timeout=120)
        check("승인 → approved", ap["status"], "approved")
        check("승인 → 수행자 목록에 바로 나옴", "dyson_auto" in {s["skill_id"] for s in A.ok("GET", "/api/skills")}, True)
        sta, ja, _ = A.call("POST", "/api/expert/skills/dyson_auto/edits", {"steps": {"s01": {"instruction": "x"}}})
        check("승인된 레슨 고치기 → 400 (읽기 전용)", sta, 400)

        # ── 오류 (§2-1, §10) ──
        st404, j404, _ = A.call("POST", "/api/sessions/s999/check", {"image_base64": jpg()})
        check("세션 없음 (AI 서버 재시작) → 404", st404, 404)
        st400, j400, _ = A.call("POST", f"/api/sessions/{qsid}/check", {"meta": {"step_id": "s01"}})
        check("사진 빠짐 → 400 + 무엇이 틀렸는지", (st400, "image_base64" in j400.get("error", "")), (400, True))
    finally:
        httpd.shutdown()
        httpd.server_close()
        shutil.rmtree(tmp, ignore_errors=True)

    fails = 0
    print(f"\n{'Figma 화면 / 연동 항목':<48} 결과")
    for screen, good, got in rows:
        fails += not good
        print(f"{screen:<48} {'OK' if good else 'FAIL  ' + json.dumps(got, ensure_ascii=False, default=str)[:90]}")
    print(f"\n{len(rows) - fails}/{len(rows)} OK")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
