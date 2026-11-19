"""가짜 AI 서버 단위 테스트 — 시나리오가 문서(ai/mock/README.md §4)대로 동작하는지 HTTP로 확인한다.

  ai/mock/.venv/Scripts/python -m unittest ai/mock/test_mock.py      (GPU·모델 없이)
"""

import base64
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mock_ai_server as M  # noqa: E402



def jpg(name="s01_before.jpg"):
    """수행자 카메라 사진 대신 쓰는 대체 JPEG (가짜 판정은 화면 내용을 보지 않는다)"""
    return "data:image/jpeg;base64," + base64.b64encode(M.placeholder_jpeg(name)).decode()


class MockServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="wn_mocktest_"))
        cls.app = M.build(cls.tmp / "state", reset=True, latency_ms=0, analysis_seconds=1.0)
        cls.httpd = cls.app.serve("127.0.0.1", 0)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.call("POST", "/mock/config", {"check": "normal", "pass_after": 4, "locate": "box", "recognize": "auto", "analysis": "normal",
                                           "clips": "on", "latency_ms": 0})

    def call(self, method, path, body=None, *, raw=None, ctype="application/json", headers=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={"Content-Type": ctype, **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                buf, ct, st = r.read(), r.headers.get("Content-Type", ""), r.status
        except urllib.error.HTTPError as e:
            buf, ct, st = e.read(), e.headers.get("Content-Type", ""), e.code
        return st, (json.loads(buf) if "json" in ct else buf)

    def session(self, skill="buds_auto"):
        return self.call("POST", "/api/sessions", {"skill_id": skill})[1]

    def check(self, sid, step, claim=False, image=None):
        meta = {"step_id": step, "check_mode": "LESSON_CLAIM" if claim else "LESSON_AUTO", "trigger_reason": "user_claim" if claim else "stream"}
        return self.call("POST", f"/api/sessions/{sid}/check", {"image_base64": image or jpg(), "meta": meta})[1]

    # ---------- 수행자 ----------
    def test_skills_and_drafts(self):
        st, skills = self.call("GET", "/api/skills")
        self.assertEqual(st, 200)
        self.assertEqual({s["skill_id"] for s in skills}, set(M.APPROVED))
        ex = {s["skill_id"]: s["status"] for s in self.call("GET", "/api/expert/skills")[1]}
        self.assertEqual(ex["dyson_auto"], "draft")

    def test_auto_check_confirms_after_pass_after(self):
        v = self.session()
        sid = v["session_id"]
        self.call("POST", f"/api/sessions/{sid}/baseline", {"image_base64": jpg()})
        out = [self.check(sid, "s01") for _ in range(5)]
        self.assertEqual([r["status"] for r in out[:2]], ["INCOMPLETE", "INCOMPLETE"])
        self.assertFalse(any(r["confirmed"] for r in out[:3]))
        self.assertTrue(out[4]["confirmed"])                              # 연속 완료 2번 → 서버가 통과 확정
        self.assertEqual(out[0]["contract"], "step_check_result/1")
        self.assertIn(out[0]["ui"]["state"], ("INCOMPLETE", "NOT_CONFIRMED"))
        # 앱 화면 '거의 됐어요'(Figma 거의 70%): 3번째는 '1순위 완료·확신 부족'으로 남아야 한다 (자기 보정이 완료로 올리지 않음)
        self.assertEqual((out[2]["status"], out[2]["evidence"]["rule"]), ("UNKNOWN", "complete_low_probability"))
        self.assertEqual(out[1]["evidence"]["choice"], "in_progress")     # '진행 중이에요'(45%)

    def test_early_claim_gets_no_change_hint_then_pass(self):
        sid = self.session()["session_id"]
        self.call("POST", f"/api/sessions/{sid}/baseline", {"image_base64": jpg()})
        r = self.check(sid, "s01", claim=True)
        self.assertFalse(r["confirmed"])
        self.assertEqual(r["hint"]["code"], "NO_CHANGE")                  # 너무 일찍 [다 했어요]
        for _ in range(3):
            self.check(sid, "s01")
        self.assertTrue(self.check(sid, "s01", claim=True)["confirmed"])

    def test_modes_pass_never_error(self):
        self.call("POST", "/mock/config", {"check": "pass"})
        sid = self.session()["session_id"]
        self.assertTrue(self.check(sid, "s01", claim=True)["confirmed"])
        self.call("POST", "/mock/config", {"check": "never"})
        sid = self.session()["session_id"]
        self.assertFalse(any(self.check(sid, "s01")["confirmed"] for _ in range(6)))
        self.call("POST", "/mock/config", {"check": "error"})
        r = self.check(self.session()["session_id"], "s01")
        self.assertEqual(r["status"], "CHECK_ERROR")
        st, e = self.call("POST", "/mock/config", {"check": "maybe"})
        self.assertEqual(st, 400)

    def test_manual_step_assist(self):
        v = self.session("nespresso_auto")
        sid = v["session_id"]
        while v["step"]["capability"] != "ASSISTED_MANUAL":
            v = self.call("POST", f"/api/sessions/{sid}/next")[1]
        st = v["step"]["step_id"]
        rs = [self.check(sid, st) for _ in range(3)]
        self.assertEqual({r["status"] for r in rs}, {"MANUAL"})
        self.assertEqual([r["assist"]["similar"] for r in rs], [False, False, True])
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/manual_confirm", {})[0], 200)

    def test_clips_off_and_ask_latency(self):
        """clips=off → lesson_clip 없음(앱 '배우기 · 사진 대체'), on이면 다시 생김. latency_ms는 질문에도 붙는다."""
        self.call("POST", "/mock/config", {"clips": "off"})
        v = self.session()
        self.assertIsNone(v["step"]["lesson_clip"])
        self.assertTrue(v["step"]["reference_before_url"] and v["step"]["reference_image_url"])
        self.call("POST", "/mock/config", {"clips": "on", "latency_ms": 400})
        v = self.session()
        self.assertTrue(v["step"]["lesson_clip"]["url"])
        t0 = time.perf_counter()
        self.call("POST", f"/api/sessions/{v['session_id']}/ask", {"question": "이거 어떻게 해요?"})
        self.assertGreater(time.perf_counter() - t0, 0.25)
        self.call("POST", "/mock/config", {"latency_ms": 0})

    def test_http_compat_for_native_clients(self):
        """Android·iOS·Flutter·Spring 등이 보내는 방식: chunked 본문, HEAD, CORS, 연결 재사용, 오류 뒤 Connection: close."""
        import http.client
        from urllib.parse import urlparse
        u = urlparse(self.base)

        def raw(method, path, body=None, headers=None):
            c = http.client.HTTPConnection(u.hostname, u.port, timeout=20)
            c.putrequest(method, path)
            for k, v in (headers or {}).items():
                c.putheader(k, v)
            if body is not None:
                c.putheader("Transfer-Encoding", "chunked")
            c.endheaders()
            if body is not None:
                for i in range(0, len(body), 7):                   # 일부러 잘게 나눈 chunked 본문
                    part = body[i:i + 7]
                    c.send(b"%x\r\n%s\r\n" % (len(part), part))
                c.send(b"0\r\n\r\n")
            r = c.getresponse()
            return r.status, dict(r.getheaders()), r.read()
        st, _, b = raw("POST", "/api/sessions", json.dumps({"skill_id": "buds_auto"}).encode(), {"Content-Type": "application/json"})
        self.assertEqual((st, json.loads(b)["skill_id"]), (200, "buds_auto"))
        vid = M.PLACEHOLDER_CLIP.read_bytes()                       # 대체 영상 (실제 조각은 git에 없음)
        st, _, b = raw("POST", "/api/expert/videos?skill_id=chunked_up&title=%EC%83%88+%EC%9E%91%EC%97%85", vid, {"Content-Type": "video/mp4"})
        self.assertEqual((st, json.loads(b)["payload"]["title"]), (200, "새 작업"))   # '+'는 공백
        clip = self.session()["step"]["lesson_clip"]["url"]
        st, h, b = raw("HEAD", clip)
        self.assertEqual((st, b, h.get("Accept-Ranges")), (200, b"", "bytes"))
        self.assertGreater(int(h["Content-Length"]), 1000)
        st, h, _ = raw("OPTIONS", "/api/sessions", headers={"Origin": "http://localhost:8081"})
        self.assertEqual((st, h.get("Access-Control-Allow-Origin")), (204, "*"))
        c = http.client.HTTPConnection(u.hostname, u.port, timeout=20)  # 정상 요청은 같은 연결 재사용
        for _ in range(3):
            c.request("GET", "/api/skills")
            r = c.getresponse()
            r.read()
            self.assertEqual(r.status, 200)
        c.request("POST", "/api/sessions/s999/check", body=b"{}", headers={"Content-Type": "application/json"})
        r = c.getresponse()
        r.read()
        self.assertEqual((r.status, r.getheader("Connection")), (404, "close"))

    def test_split_upload_big_video(self):
        """큰 영상 나눠 올리기 (무료 터널은 요청 하나에 약 500 MB까지): 시작 → 조각 → (다시 보내기) → 완료 → 분석 job.
        한도를 넘으면 본문을 끝까지 읽고 413 JSON (안 읽고 끊으면 터널이 502 HTML을 보낸다)."""
        import whatnext.app as A
        vid = M.PLACEHOLDER_CLIP.read_bytes()
        st, up = self.call("POST", "/api/expert/uploads", {"skill_id": "split_up", "title": "큰 영상", "equipment": "x"})
        self.assertEqual(st, 200)
        self.assertTrue(up["upload_id"].startswith("u-") and up["part_size"] <= up["max_part_size"])
        parts = [vid[i:i + 1500] for i in range(0, len(vid), 1500)]
        for i in reversed(range(len(parts))):                       # 순서와 상관없이
            st, r = self.call("POST", f"/api/expert/uploads/{up['upload_id']}/parts/{i}", raw=parts[i], ctype="application/octet-stream")
            self.assertEqual(st, 200)
        st, r = self.call("POST", f"/api/expert/uploads/{up['upload_id']}/parts/0", raw=parts[0], ctype="application/octet-stream")
        self.assertEqual((st, len(r["received"]), r["bytes"]), (200, len(parts), len(vid)))   # 같은 조각 다시 보내기
        st, e = self.call("POST", f"/api/expert/uploads/{up['upload_id']}/complete", {"parts": len(parts) + 1})
        self.assertEqual(st, 400)
        st, job = self.call("POST", f"/api/expert/uploads/{up['upload_id']}/complete", {"parts": len(parts)})
        self.assertEqual((st, job["payload"]["title"]), (200, "큰 영상"))
        self.assertEqual(self._wait(job["job_id"])["status"], "done")
        self.assertEqual(self.call("GET", f"/api/expert/uploads/{up['upload_id']}")[0], 404)   # 완료 뒤 조각 정리
        old = A.UPLOAD_PART_MAX
        A.UPLOAD_PART_MAX = 1000                                   # 한도 초과 → 413 JSON
        try:
            st2, up2 = self.call("POST", "/api/expert/uploads", {"skill_id": "split_big"})
            st, e = self.call("POST", f"/api/expert/uploads/{up2['upload_id']}/parts/0", raw=vid, ctype="application/octet-stream")
            self.assertEqual((st, "너무 큽니다" in e["error"]), (413, True))
        finally:
            A.UPLOAD_PART_MAX = old
        self.call("POST", "/mock/reset")

    def test_locate_box_and_none(self):
        sid = self.session()["session_id"]
        r = self.call("POST", f"/api/sessions/{sid}/locate", {"image_base64": jpg("s01.jpg"), "meta": {"step_id": "s01"}})[1]
        tr = r["guidance"]["target_region"]
        self.assertEqual(r["contract"], "target_locate/1")
        self.assertTrue(0 <= tr["x"] <= 1 and 0 < tr["width"] <= 1)
        self.call("POST", "/mock/config", {"locate": "none"})
        r = self.call("POST", f"/api/sessions/{sid}/locate", {"image_base64": jpg("s01.jpg"), "meta": {"step_id": "s01"}})[1]
        self.assertIsNone(r["guidance"]["target_region"])

    def test_recognize_modes(self):
        r = self.call("POST", "/api/recognize", {"image_base64": jpg()})[1]
        self.assertEqual((r["recognized"], r["skill_id"]), (True, "buds_auto"))
        self.call("POST", "/mock/config", {"recognize": "none"})
        self.assertFalse(self.call("POST", "/api/recognize", {"image_base64": jpg()})[1]["recognized"])
        self.call("POST", "/mock/config", {"recognize": "ambiguous"})
        r = self.call("POST", "/api/recognize", {"image_base64": jpg()})[1]
        self.assertTrue(r["ambiguous"] and not r["recognized"])
        self.call("POST", "/mock/config", {"recognize": "printer_auto"})
        self.assertEqual(self.call("POST", "/api/recognize", {"image_base64": jpg()})[1]["skill_id"], "printer_auto")

    def test_media_clip_range_and_images(self):
        v = self.session()
        st, img = self.call("GET", v["step"]["reference_image_url"])
        self.assertEqual((st, img[:2]), (200, b"\xff\xd8"))
        st, part = self.call("GET", v["step"]["lesson_clip"]["url"], headers={"Range": "bytes=0-99"})
        self.assertEqual((st, len(part)), (206, 100))

    def test_qa_escalate_answer_loop(self):
        sid = self.session()["session_id"]
        r = self.call("POST", f"/api/sessions/{sid}/ask", {"question": "이거 어떻게 해요?"})[1]
        self.assertEqual((r["status"], r["intent"]), ("ANSWERED", "how"))
        e = self.call("POST", f"/api/sessions/{sid}/escalate", {"question": "케이스 색이 달라요"})[1]
        self.assertEqual(e["status"], "NEEDS_EXPERT")
        self.call("POST", f"/api/expert/requests/{e['request_id']}/answer", {"skill_id": "buds_auto", "answer": "색은 달라도 괜찮아요."})
        ans = self.call("GET", f"/api/sessions/{sid}/answers")[1]["answers"]
        self.assertEqual(ans[0]["answer"], "색은 달라도 괜찮아요.")

    def test_manual_answer_and_caution(self):
        """승인된 설명서: 질문 답 출처 '설명서'(sources가 manual), 배우기 화면 '주의 · 설명서'(cautions origin=manual)."""
        sid = self.session()["session_id"]
        r = self.call("POST", f"/api/sessions/{sid}/ask", {"question": "충전 케이스 표시등이 빨간색이면 무슨 뜻이에요?"})[1]
        self.assertEqual(r["status"], "ANSWERED")
        self.assertTrue(r["sources"] and all(s["kind"] in ("manual", "external") for s in r["sources"]))
        origins = set()
        for skill in M.APPROVED:
            v = self.session(skill)
            while True:
                origins |= {c.get("origin") for c in v["step"].get("cautions") or []}
                if v["is_last"]:
                    break
                v = self.call("POST", f"/api/sessions/{v['session_id']}/next")[1]
        self.assertIn("manual", origins)

    # ---------- 전수자 ----------
    def test_review_draft_has_figma_warnings(self):
        """검토 대기 초안에 Figma '완료 기준 경고' 두 가지가 보이고, 고치면 사라진다."""
        rv = self.call("GET", "/api/expert/skills/dyson_auto/review")[1]
        codes = {l["code"] for s in rv["steps"] for l in s.get("lint", [])}
        self.assertEqual(codes, {"VIEWPOINT", "MULTI"})
        bad = [s for s in rv["steps"] if s.get("lint")]
        rv2 = self.call("POST", "/api/expert/skills/dyson_auto/edits",
                        {"steps": {s["step_id"]: {"complete": ["스위치가 켜짐 쪽에 있다."]} for s in bad}})[1]
        self.assertFalse(any(s.get("lint") for s in rv2["steps"]))
        self.call("POST", "/mock/reset")                                 # 다른 테스트를 위해 초안을 되돌린다

    def test_approve_without_original_video(self):
        """팀원 PC에는 전수자 원본 영상(ai/test/inputs)이 없다 → 그래도 초안 승인(자체 검사 포함)이 돼야 한다."""
        import whatnext.expert.media as media
        self.assertEqual(media.frame_at(Path("없는_영상.mp4"), 1.0)[:2], bytes([0xFF, 0xD8]))   # JPEG 시작
        rv = self.call("GET", "/api/expert/skills/dyson_auto/review")[1]
        bad = [s for s in rv["steps"] if s.get("lint")]
        self.call("POST", "/api/expert/skills/dyson_auto/edits", {"steps": {s["step_id"]: {"complete": ["스위치가 켜짐 쪽에 있다."]} for s in bad}})
        st, r = self.call("POST", "/api/expert/skills/dyson_auto/approve", {"criteria_confirmed": True})
        self.assertEqual((st, r["status"]), (200, "approved"))
        self.assertEqual(r["selftest"]["vetoed"], [])                      # 가짜 판정: '시작 전' 장면을 완료로 보지 않음
        time.sleep(1.0)                                                    # 승인 직후 서버의 백그라운드 준비가 끝난 뒤 되돌린다
        self.call("POST", "/mock/reset")

    def _upload(self, skill_id):
        vid = M.PLACEHOLDER_CLIP.read_bytes()                       # 대체 영상 (실제 조각은 git에 없음)
        return self.call("POST", f"/api/expert/videos?skill_id={skill_id}&title=%ED%85%8C%EC%8A%A4%ED%8A%B8&equipment=x", raw=vid, ctype="video/mp4")[1]

    def _wait(self, job_id):
        for _ in range(100):
            j = self.call("GET", f"/api/expert/jobs/{job_id}")[1]
            if j["status"] in ("done", "failed"):
                return j
            time.sleep(0.1)
        self.fail("분석이 끝나지 않음")

    def test_upload_analysis_makes_draft(self):
        job = self._upload("mock_test_ok")
        j = self._wait(job["job_id"])
        self.assertEqual(j["status"], "done")
        self.assertEqual([p["stage"] for p in j["progress"]][-1], "done")
        ex = {s["skill_id"]: s for s in self.call("GET", "/api/expert/skills")[1]}
        self.assertEqual((ex["mock_test_ok"]["status"], ex["mock_test_ok"]["title"]), ("draft", "테스트"))
        rv = self.call("GET", "/api/expert/skills/mock_test_ok/review")[1]
        self.assertTrue(rv["steps"] and all("lint" in s for s in rv["steps"]))
        self.assertEqual(self._upload("mock_test_ok").get("error") is not None, True)          # 같은 skill_id는 409

    def test_upload_fail_then_retry(self):
        self.call("POST", "/mock/config", {"analysis": "fail"})
        j = self._wait(self._upload("mock_test_fail")["job_id"])
        self.assertEqual(j["status"], "failed")
        self.assertIn("분석 실패", j["error"])
        self.call("POST", "/mock/config", {"analysis": "normal"})
        again = self.call("POST", f"/api/expert/jobs/{j['job_id']}/retry", {})[1]
        self.assertEqual(self._wait(again["job_id"])["status"], "done")

    def test_reset(self):
        sid = self.session()["session_id"]
        self.call("POST", f"/api/sessions/{sid}/escalate", {"question": "리셋 전 질문"})
        self.assertTrue(self.call("GET", "/api/expert/requests")[1])
        self.call("POST", "/mock/reset", {})
        self.assertEqual(self.call("GET", "/api/expert/requests")[1], [])
        self.assertEqual({s["skill_id"] for s in self.call("GET", "/api/skills")[1]}, set(M.APPROVED))


if __name__ == "__main__":
    unittest.main()
