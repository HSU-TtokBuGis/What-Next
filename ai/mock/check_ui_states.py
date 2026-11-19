"""Figma 화면 상태 점검 — 앱 → 백엔드 → 가짜 AI 서버 경로로, 화면 상태마다 서버 응답을 실제로 만들어 본다.

각 응답을 **앱의 화면 규칙 그대로**(frontend/src/logic/lesson.js · works.js, node로 실행) 넣어서
Figma 화면(해보기 상태 막대, 통과·다시 확인 시트, 질문 출처 칩, 내 작업 칩, 초안 경고 …)이 기대대로 나오는지 확인한다.
즉 "서버가 화면에 필요한 값을 주는가"와 "앱 규칙이 그 값을 올바른 화면으로 바꾸는가"를 한 번에 본다.

  python ai/mock/check_ui_states.py          (ai/mock/.venv의 python, node 필요. GPU·네트워크 없음)
결과: 화면 상태별 OK/FAIL 표. 하나라도 FAIL이면 종료 코드 1.
"""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import mock_ai_server as M  # noqa: E402

IMG = HERE.parent / "server/data/store/skills/buds_auto/reference_frames"
LOGIC = ROOT / "frontend/src/logic"


def jpg(name="s01_before.jpg"):
    return "data:image/jpeg;base64," + base64.b64encode((IMG / name).read_bytes()).decode()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Client:
    def __init__(self, base):
        self.base, self.user = base, None

    def call(self, method, path, body=None, *, raw=None, ctype="application/json", timeout=30):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        h = {"Content-Type": ctype}
        if self.user:
            h["X-User-Id"] = self.user
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                buf, ct, st = r.read(), r.headers.get("Content-Type", ""), r.status
        except urllib.error.HTTPError as e:
            buf, ct, st = e.read(), e.headers.get("Content-Type", ""), e.code
        return st, (json.loads(buf) if "json" in ct and buf else buf)

    def ok(self, method, path, body=None, **k):
        st, j = self.call(method, path, body, **k)
        if st >= 400:
            raise AssertionError(f"{method} {path} → {st} {j}")
        return j


# ---------- 앱 화면 규칙 실행 (node) ----------
JS = r"""
import * as L from "%LESSON%";
import * as W from "%WORKS%";
const cases = JSON.parse(require_stdin());
function require_stdin() { return __INPUT__; }
const out = cases.map(c => {
  try {
    switch (c.rule) {
      case "meter": return L.meterFromResult(c.r);
      case "initial": return L.initialMeter(c.st, c.phase);
      case "claim": return L.claimOutcome(c.st, c.r, c.err);
      case "confirmed": return { confirmed: L.isConfirmed(c.r, { claim: !!c.claim, consec: 0 }) };
      case "pass": return L.passSheet(c.view, c.kind, c.next);
      case "chip": return L.sourceChip(c.r);
      case "clip": return L.answerClip(c.r);
      case "work": return W.workChip(c.w);
      case "lint": return { lines: W.lintLines(c.step) };
      case "footer": return W.reviewFooter(c.steps);
      case "group": return W.groupByEquipment(c.skills).map(g => g.equipment);
      case "flags": return { checkable: L.checkable(c.st), assistable: L.assistable(c.st), baseline: L.needsBaseline(c.st), frames: L.windowFrames(c.st) };
      case "notes": return L.learnNotes(c.st).map(n => n.label);
    }
  } catch (e) { return { error: String(e) }; }
});
console.log(JSON.stringify(out));
"""


def run_rules(cases):
    url = lambda p: (LOGIC / p).resolve().as_uri()  # noqa: E731
    code = JS.replace("%LESSON%", url("lesson.js")).replace("%WORKS%", url("works.js"))
    code = code.replace("__INPUT__", json.dumps(json.dumps(cases, ensure_ascii=False)))
    tmp = Path(tempfile.mkdtemp(prefix="wn_uirules_")) / "rules.mjs"
    tmp.write_text(code, encoding="utf-8")
    try:
        r = subprocess.run(["node", str(tmp)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        if r.returncode:
            raise RuntimeError(r.stderr)
        return json.loads(r.stdout)
    finally:
        shutil.rmtree(tmp.parent, ignore_errors=True)


# ---------- 시나리오 ----------
def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    tmp = Path(tempfile.mkdtemp(prefix="wn_uistates_"))
    app = M.build(tmp / "state", reset=True, latency_ms=0, analysis_seconds=2.0)
    httpd = app.serve("127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    ai = f"http://127.0.0.1:{httpd.server_address[1]}"
    bport = free_port()
    env = {**os.environ, "PORT": str(bport), "HOST": "127.0.0.1", "AI_URL": ai, "DB_PATH": str(tmp / "backend.db")}
    backend = subprocess.Popen(["node", "--disable-warning=ExperimentalWarning", str(ROOT / "backend/src/server.js")],
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    B = Client(f"http://127.0.0.1:{bport}")
    mock = Client(ai)
    cases, labels, raw = [], [], {}

    def add(figma, rule, expect, **c):
        """figma: 화면 이름, expect: 결과 dict에서 확인할 값들 (부분 일치)"""
        cases.append({"rule": rule, **c})
        labels.append((figma, expect))

    def cfg(**k):
        mock.ok("POST", "/mock/config", {"check": "normal", "pass_after": 4, "locate": "box", "recognize": "auto",
                                         "analysis": "normal", "clips": "on", "latency_ms": 0, **k})

    try:
        for _ in range(60):
            try:
                if B.call("GET", "/api/v1/health")[1].get("ai"):
                    break
            except Exception:
                pass
            time.sleep(0.25)
        # ── 앱 시작 · 역할 ──
        h = B.ok("GET", "/api/v1/health")
        assert h["ok"] and h["ai"], h
        B.user = B.ok("POST", "/api/v1/users", {"role": "performer"})["user_id"]

        # ── 장비 선택 · 인식 ──
        skills = B.ok("GET", "/api/skills")
        add("장비 선택 · 장비별 묶음", "group", {"_len": len({s.get('equipment') or '기타 장비' for s in skills})}, skills=skills)
        raw["recognize_auto"] = B.ok("POST", "/api/recognize", {"image_base64": jpg()})
        cfg(recognize="ambiguous")
        raw["recognize_amb"] = B.ok("POST", "/api/recognize", {"image_base64": jpg()})
        cfg(recognize="none")
        raw["recognize_none"] = B.ok("POST", "/api/recognize", {"image_base64": jpg()})
        cfg()

        # ── 레슨: 버즈 s01 (AI 확인 Step) ──
        v = B.ok("POST", "/api/v1/sessions", {"skill_id": "buds_auto"})
        sid, st = v["session_id"], v["step"]
        add("배우기 · 영상 (lesson_clip 있음)", "flags", {"checkable": True, "baseline": True}, st=st)
        assert st.get("lesson_clip") and st["lesson_clip"].get("url"), "lesson_clip 없음"
        clip = B.call("GET", st["lesson_clip"]["url"])
        assert clip[0] == 200 and isinstance(clip[1], bytes) and len(clip[1]) > 1000, "시연 영상 재생 실패"
        add("배우기 · 보조 정보(주의·설명서·팁·전수자 설명)", "notes", {}, st=st)
        cfg(clips="off")
        st_nc = B.ok("POST", "/api/v1/sessions", {"skill_id": "buds_auto"})["step"]
        assert st_nc["lesson_clip"] is None and st_nc["reference_before_url"] and st_nc["reference_image_url"], st_nc
        add("배우기 · 사진 대체 (lesson_clip 없음 → 전/후 사진)", "flags", {"checkable": True}, st=st_nc)
        cfg()
        add("해보기 · 준비 (카메라 준비 중)", "initial", {"text": "카메라 준비 중"}, st=st, phase="camera")
        add("해보기 · 첫 상태 (AI가 지켜보고 있어요)", "initial", {"level": 0.25}, st=st, phase="try")
        bl = B.ok("POST", f"/api/sessions/{sid}/baseline", {"image_base64": jpg()})
        assert bl["baseline"] is True, bl
        cfg(pass_after=6)

        def check(step_id, claim=False, frames=None):
            body = {"meta": {"step_id": step_id, "trigger_reason": "user_claim" if claim else "stream",
                             "check_mode": "LESSON_CLAIM" if claim else "LESSON_AUTO", "capture_ms": 300, "frame_age_ms": 80}}
            if frames:
                body["frames"] = frames
            else:
                body["image_base64"] = jpg()
            return B.ok("POST", f"/api/sessions/{sid}/check", body)

        seq = [check("s01") for _ in range(7)]
        raw["stream"] = seq
        exp = [("해보기 · 시작 전 12%", {"level": 0.12}), ("해보기 · 관찰 25%", {"level": 0.25}), ("해보기 · 관찰 25% (계속)", {"level": 0.25}),
               ("해보기 · 진행 45%", {"level": 0.45}), ("해보기 · 거의 70%", {"level": 0.7}), ("해보기 · 유지 90%", {"level": 0.9}),
               ("해보기 · 유지 90% (확정)", {"level": 0.9})]
        for r, (name, e) in zip(seq, exp):
            add(name, "meter", e, r=r)
        add("자동 확인 1번째 완료는 아직 통과 아님", "confirmed", {"confirmed": False}, r=seq[5])
        add("결과 · 통과 바텀시트 · AI (연속 완료)", "confirmed", {"confirmed": True}, r=seq[6])
        add("결과 · 통과 바텀시트 · AI 문구", "pass", {"badge": "✓ AI가 확인했어요", "button": "다음 단계"}, view=v, kind="ai", next="이어폰 꽂기")
        loc = B.ok("POST", f"/api/sessions/{sid}/locate", {"image_base64": jpg(), "meta": {"step_id": "s01"}})
        raw["locate"] = loc
        tr = (loc.get("guidance") or {}).get("target_region")
        assert tr and 0 <= tr["x"] <= 1, loc
        cfg(locate="none")
        loc2 = B.ok("POST", f"/api/sessions/{sid}/locate", {"image_base64": jpg(), "meta": {"step_id": "s01"}})
        assert not (loc2.get("guidance") or {}).get("target_region"), loc2          # 못 찾으면 그리지 않는다 → 4번 연속이면 앱이 '시야 주의'
        cfg()

        # 다음 Step: [다 했어요]를 바로 누름 → 작업 전과 같음
        v2 = B.ok("POST", f"/api/sessions/{sid}/next")
        st2 = v2["step"]
        B.ok("POST", f"/api/sessions/{sid}/baseline", {"image_base64": jpg()})
        early = check(st2["step_id"], claim=True)
        raw["claim_early"] = early
        add("결과 · 다시 확인 바텀시트 · 시작 전 (NO_CHANGE)", "claim", {"kind": "retry", "variant": "nochange"}, st=st2, r=early)
        # 몇 번 비춘 뒤 [다 했어요] (판정은 아직) → 미확인
        cfg(check="never")
        check(st2["step_id"]); check(st2["step_id"])
        late = check(st2["step_id"], claim=True)
        add("결과 · 다시 확인 바텀시트 · 미확인", "claim", {"kind": "retry", "variant": "unconfirmed"}, st=st2, r=late)
        cfg(check="error")
        err = check(st2["step_id"])
        raw["check_error"] = err
        add("판정 오류여도 통과 아님 (CHECK_ERROR)", "confirmed", {"confirmed": False}, r=err)
        add("판정 오류 → 다시 확인 · 미확인", "claim", {"kind": "retry", "variant": "unconfirmed"}, st=st2, r=err)
        cfg(check="pass")
        ok_claim = check(st2["step_id"], claim=True)
        add("[다 했어요] → 통과 (AI)", "claim", {"kind": "pass"}, st=st2, r=ok_claim)
        mc = B.ok("POST", f"/api/sessions/{sid}/manual_confirm", {"step_id": st2["step_id"]})
        add("결과 · 통과 바텀시트 · 직접", "pass", {"badge": "✓ 직접 확인"}, view=v2, kind="self", next=None)
        cfg()

        # 직접 확인 Step(ASSISTED_MANUAL)·시간 상태 Step(window)을 레슨 4개에서 찾는다
        found = {"assist": None, "window": None, "manual_only": None}
        for skill in [s["skill_id"] for s in skills]:
            vv = B.ok("POST", f"/api/v1/sessions", {"skill_id": skill})
            for _ in range(vv["n_steps"]):
                s_ = vv["step"]
                if s_["capability"] == "ASSISTED_MANUAL" and s_.get("reference_image_url") and not found["assist"]:
                    found["assist"] = (vv["session_id"], s_, vv)
                if s_["check_input"] == "window" and not found["window"]:
                    found["window"] = (vv["session_id"], s_, vv)
                if s_["capability"] == "MANUAL_ONLY" and not found["manual_only"]:
                    found["manual_only"] = (vv["session_id"], s_, vv)
                if vv["is_last"]:
                    break
                vv = B.ok("POST", f"/api/sessions/{vv['session_id']}/next")
        raw["found"] = {k: (v_[1]["step_id"], v_[2]["skill_id"]) if v_ else None for k, v_ in found.items()}
        if found["assist"]:
            _, sa, va = found["assist"]
            sid = B.ok("POST", "/api/v1/sessions", {"skill_id": va["skill_id"], "start_step_id": sa["step_id"]})["session_id"]
            add("직접 확인 Step 판별 (AI 참고 의견)", "flags", {"checkable": False, "assistable": True, "baseline": True}, st=sa)
            B.ok("POST", f"/api/sessions/{sid}/baseline", {"image_base64": jpg()})
            a1 = check(sa["step_id"]); a2 = check(sa["step_id"]); a3 = check(sa["step_id"])
            raw["assist"] = [a1, a2, a3]
            add("해보기 · 직접 확인 (비교 중)", "meter", {"level": 0.1}, r=a1)
            add("해보기 · 직접 확인 85% (비슷해요)", "meter", {"level": 0.85}, r=a3)
            cl = check(sa["step_id"], claim=True)
            add("결과 · 다시 확인 바텀시트 · 직접 (전수자 완료 장면과 같나요?)", "claim", {"kind": "self", "variant": "direct"}, st=sa, r=cl)
        if found["window"]:
            _, sw, vw = found["window"]
            sid = B.ok("POST", "/api/v1/sessions", {"skill_id": vw["skill_id"], "start_step_id": sw["step_id"]})["session_id"]
            add("시간 상태 Step: 사진 묶음 수", "flags", {"checkable": True}, st=sw)
            cfg(check="pass")
            wr = check(sw["step_id"], frames=[jpg()] * 4)
            raw["window"] = wr
            add("시간 상태 Step 판정 응답", "meter", {"level": 0.9}, r=wr)
            cfg()
        # 마지막 Step 통과 시트
        vl = B.ok("POST", "/api/v1/sessions", {"skill_id": "printer_auto"})
        while not vl["is_last"]:
            vl = B.ok("POST", f"/api/sessions/{vl['session_id']}/next")
        add("결과 · 통과 바텀시트 · 마지막", "pass", {"title": "마지막 단계도 해냈어요!", "button": "결과 보기"}, view=vl, kind="ai", next=None)
        run = B.ok("POST", "/api/v1/me/lesson-runs", {"skill_id": "printer_auto", "duration_sec": 95,
                                                       "records": [{"step_id": "s01", "kind": "ai"}, {"step_id": "s02", "kind": "self"}]})
        assert B.ok("GET", "/api/v1/me/lesson-runs"), "레슨 완료 기록 없음"

        # 북마크(이어 하기) · 저장한 답변
        bm = B.ok("POST", "/api/v1/me/bookmarks", {"skill_id": "buds_auto", "step_id": "s03", "step_index": 2, "instruction": "x"})
        vb = B.ok("POST", "/api/v1/sessions", {"skill_id": "buds_auto", "start_step_id": "s03"})
        assert vb["step"]["step_id"] == "s03", "북마크 단계부터 이어 하기 실패"
        B.ok("DELETE", f"/api/v1/me/bookmarks/{bm['id']}")

        # ── 질문 시트 ──
        vq = B.ok("POST", "/api/v1/sessions", {"skill_id": "buds_auto"})
        qs = vq["session_id"]

        def ask(q):
            return B.ok("POST", f"/api/sessions/{qs}/ask", {"question": q, "step_id": vq["step"]["step_id"]}, timeout=60)
        r_how = ask("이거 어떻게 해요?")
        add("질문 시트 · 레슨 안내 (추천 질문)", "chip", {"label": "레슨 안내"}, r=r_how)
        add("질문 답에 시연 영상", "clip", {"_notnull": True}, r=r_how)
        r_next = ask("다음 단계는 뭐예요?")
        add("질문 시트 · 작업 순서 안내", "chip", {"label": "작업 순서 안내"}, r=r_next)
        r_vid = ask("케이스 뚜껑은 어떻게 열어요?")
        raw["ask_video"] = r_vid
        add("질문 시트 · 전수자 영상 (또는 레슨 안내/전달)", "chip", {"_any_label": ["전수자 영상", "레슨 안내", "전수자에게 전달됨", "작업 순서 안내"]}, r=r_vid)
        r_man = ask("충전 케이스 표시등이 빨간색이면 무슨 뜻이에요?")
        raw["ask_manual"] = r_man
        add("질문 시트 · 설명서", "chip", {"label": "설명서"}, r=r_man)
        # 배우기 화면 '주의 · 설명서' (승인된 설명서 주의가 Step에 붙는다)
        man_step = None
        for skill in ("buds_auto", "nespresso_auto", "printer_auto"):
            vv = B.ok("POST", "/api/v1/sessions", {"skill_id": skill})
            while man_step is None:
                if any(c.get("origin") == "manual" for c in vv["step"].get("cautions") or []):
                    man_step = vv["step"]
                    break
                if vv["is_last"]:
                    break
                vv = B.ok("POST", f"/api/sessions/{vv['session_id']}/next")
            if man_step:
                break
        assert man_step, "설명서 주의가 붙은 Step이 없음"
        add("배우기 · 주의 · 설명서", "notes", {"_has": "주의 · 설명서"}, st=man_step)
        r_unk = ask("보증기간은 얼마나 돼요?")
        raw["ask_unknown"] = r_unk
        add("질문 시트 · 전수자에게 전달됨", "chip", {"label": "전수자에게 전달됨"}, r=r_unk)
        esc = B.ok("POST", f"/api/sessions/{qs}/escalate", {"question": "케이스가 안 닫혀요", "step_id": "s01"})
        mine = B.ok("GET", "/api/v1/me/requests")
        assert any(m.get("question") == "보증기간은 얼마나 돼요?" for m in mine), "보낸 도움 요청 목록에 없음"
        sa_ = B.ok("POST", "/api/v1/me/saved-answers", {"skill_id": "buds_auto", "step_id": "s01", "question": "이거 어떻게 해요?",
                                                        "answer": r_how.get("answer"), "source": r_how.get("source")})
        assert B.ok("GET", "/api/v1/me/saved-answers"), "저장한 답변 없음"

        # ── 전수자 ──
        P = B.user
        B.user = B.ok("POST", "/api/v1/users", {"role": "expert"})["user_id"]
        reqs = B.ok("GET", "/api/expert/requests")
        rid = next(q["request_id"] for q in reqs if q["question"] == "보증기간은 얼마나 돼요?")
        B.ok("POST", f"/api/expert/requests/{rid}/answer", {"skill_id": "buds_auto", "answer": "구입 후 1년이에요."})
        B.user = P
        ans = B.ok("GET", f"/api/sessions/{qs}/answers")
        assert any(a.get("answer") == "구입 후 1년이에요." for a in (ans.get("answers") if isinstance(ans, dict) else ans)), ans
        mine = B.ok("GET", "/api/v1/me/requests")
        assert any(m.get("status") == "answered" for m in mine), "보낸 요청이 '답변 완료'로 안 바뀜"
        r_again = ask("보증기간은 얼마나 돼요?")
        add("질문 시트 · 전수자 답변 (같은 질문 다시)", "chip", {"label": "전수자 답변"}, r=r_again)

        B.user = B.ok("POST", "/api/v1/users", {"role": "expert"})["user_id"]
        works = B.ok("GET", "/api/v1/works")
        items = works["items"] if isinstance(works, dict) else works
        for status, figma in (("approved", "내 작업 · 승인됨"), ("review", "내 작업 · 검토 대기")):
            w = next((x for x in items if x["status"] == status), None)
            assert w, f"내 작업에 {status} 없음"
            add(figma, "work", {"label": figma.split(" · ")[1]}, w=w)
        video = next((HERE / "clips").glob("*.mp4")).read_bytes()
        up = B.ok("POST", "/api/expert/videos?skill_id=ui_check_job&title=" + quote("UI 점검") + "&equipment=" + quote("테스트"), raw=video, ctype="video/mp4")
        job = up["job_id"]
        time.sleep(0.5)
        w = _work(B, "ui_check_job")
        add("내 작업 · AI 분석 중 (진행률 %)", "work", {"label": "AI 분석 중"}, w=w)
        assert w.get("progress") is not None, w
        for _ in range(40):
            w = _work(B, "ui_check_job")
            if w["status"] != "analyzing":
                break
            time.sleep(0.25)
        add("분석 끝 → 검토 대기", "work", {"label": "검토 대기"}, w=w)
        cfg(analysis="fail")
        jb = B.ok("POST", "/api/expert/videos?skill_id=ui_check_fail&title=fail&equipment=x", raw=video, ctype="video/mp4")["job_id"]
        for _ in range(40):
            w = _work(B, "ui_check_fail")
            if w["status"] != "analyzing":
                break
            time.sleep(0.25)
        add("내 작업 · 분석 실패 (다시 분석)", "work", {"label": "분석 실패"}, w=w)
        cfg()
        B.ok("POST", f"/api/v1/works/{jb}/retry")

        rv = B.ok("GET", "/api/expert/skills/dyson_auto/review")
        steps = rv["steps"]
        raw["lint"] = [(s["step_id"], [l["code"] for l in s.get("lint", [])]) for s in steps]
        for code, figma in (("VIEWPOINT", "초안 검토 · 완료 기준 경고 · 촬영 방향"), ("MULTI", "초안 검토 · 완료 기준 경고 · 여러 조건")):
            s_ = next((s for s in steps if any(l["code"] == code for l in s.get("lint", []))), None)
            assert s_, f"검토 초안에 {code} 경고 없음"
            add(figma, "lint", {"_nonempty": True}, step=s_)
        add("초안 검토 · 하단 '완료 기준 N개를 수정해 주세요'", "footer", {"needsFix": True}, steps=steps)
        ref = B.call("GET", f"/api/expert/skills/dyson_auto/steps/{steps[0]['step_id']}/reference.jpg")
        assert ref[0] == 200 and len(ref[1]) > 1000, "초안 참고 장면 이미지 실패"
        # 앱과 같은 형식으로 고치면 경고가 다시 계산되어 사라진다
        fix = {s["step_id"]: {"instruction": s["instruction"], "complete": ["스위치가 켜짐 쪽으로 밀려 있다."]} for s in steps if s.get("lint")}
        rv2 = B.ok("POST", "/api/expert/skills/dyson_auto/edits", {"steps": fix})
        add("초안 검토 · 고친 뒤 경고 사라짐", "footer", {"needsFix": False}, steps=rv2["steps"])
        st_a, ap = B.call("POST", "/api/expert/skills/dyson_auto/approve", {})
        raw["approve_without_confirm"] = (st_a, (ap or {}).get("error", "")[:80] if isinstance(ap, dict) else ap)
        ap = B.ok("POST", "/api/expert/skills/dyson_auto/approve", {"criteria_confirmed": True})
        raw["approve"] = {k: ap.get(k) for k in ("status", "warnings")}
        assert "dyson_auto" in {s["skill_id"] for s in B.ok("GET", "/api/skills")}, "승인 후 수행자 목록에 없음"
        # 방금 업로드로 만든 초안도 검토·승인까지
        rvj = B.ok("GET", "/api/expert/skills/ui_check_job/review")
        assert rvj["steps"] and rvj.get("title") == "UI 점검", rvj.get("title")
        B.ok("POST", "/api/expert/skills/ui_check_job/approve", {"criteria_confirmed": True})
        assert "ui_check_job" in {s["skill_id"] for s in B.ok("GET", "/api/skills")}, "업로드 초안 승인 후 목록에 없음"
    finally:
        backend.terminate()
        httpd.shutdown()
        httpd.server_close()
        shutil.rmtree(tmp, ignore_errors=True)

    results = run_rules(cases)
    fails = 0
    print(f"\n{'Figma 화면 / 상태':<52} 결과   앱 규칙 출력")
    for (name, expect), res in zip(labels, results):
        good = isinstance(res, dict) and "error" not in res or isinstance(res, list)
        for k, want in expect.items():
            if k == "_len":
                good = good and isinstance(res, list) and len(res) == want
            elif k == "_notnull":
                good = good and res is not None
            elif k == "_nonempty":
                good = good and bool(res.get("lines"))
            elif k == "_has":
                good = good and isinstance(res, list) and want in res
            elif k == "_any_label":
                good = good and res and res.get("label") in want
            else:
                good = good and res is not None and res.get(k) == want
        fails += not good
        short = json.dumps(res, ensure_ascii=False)
        print(f"{name:<52} {'OK  ' if good else 'FAIL'}   {short[:110]}")
    print("\n참고 (응답 원문 일부):")
    for k in ("found", "lint", "approve_without_confirm", "approve"):
        print(f"  {k}: {json.dumps(raw.get(k), ensure_ascii=False)[:300]}")
    for k in ("ask_video", "ask_manual"):
        r = raw.get(k) or {}
        print(f"  {k}: status={r.get('status')} source={r.get('source')} intent={r.get('intent')} answer={str(r.get('answer'))[:60]}")
    print(f"  recognize: auto={raw['recognize_auto'].get('recognized')} ambiguous={raw['recognize_amb'].get('ambiguous')} none={raw['recognize_none'].get('recognized')}")
    print(f"\n{len(labels) - fails}/{len(labels)} OK")
    return 1 if fails else 0


def _work(B, skill_id):
    items = _items(B)
    w = next((x for x in items if x.get("skill_id") == skill_id), None)
    assert w, f"내 작업에 {skill_id} 없음: {[(x.get('skill_id'), x.get('status')) for x in items]}"
    return w


def _items(B):
    w = B.ok("GET", "/api/v1/works")
    return w["items"] if isinstance(w, dict) else w


if __name__ == "__main__":
    sys.exit(main())
