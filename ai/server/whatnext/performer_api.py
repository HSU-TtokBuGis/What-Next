"""Performer prototype HTTP API (표준 라이브러리 http.server, 새 package 없음). backend가 아직 없어 최소 endpoint만 둔다.

  GET  /api/skills                         → [{skill_id, title, n_steps, steps[{step_id, order, title, check_availability}]}]
  GET  /api/skills/{skill_id}              → skill summary
  GET  /api/skills/{skill_id}/steps/{step} → Step 상세 (instruction, cautions, visual_target, visual_check …)
  POST /api/sessions          {skill_id}   → session view (Step 1)
  GET  /api/sessions/{sid}                 → 현재 Step view + last_check_result
  POST /api/sessions/{sid}/next            → 사용자 [다음] (AI 결과와 무관)
  POST /api/sessions/{sid}/previous        → 사용자 [이전]
  POST /api/sessions/{sid}/events {events:[…]} → 실험 로그 (check_outcome APPLIED/STALE, user_action, trial 라벨)
  POST /api/sessions/{sid}/manual_confirm  → ASSISTED_MANUAL [완료 기준 확인] / MANUAL_ONLY [확인했어요] (AI 판정 아님, AUTO_VERIFY면 400)
  GET  /api/skills/{skill_id}/steps/{step}/reference.jpg → 전수자 완료 장면 (파일이 있을 때만)
  GET  /api/skills/{skill_id}/steps/{step}/before.jpg    → 전수자 시점 시작 전 장면 (카메라 각도 맞추기용 PiP)
  POST /api/sessions/{sid}/check {image_base64 | demo_image, meta?} → step_check_result/1 (+ guidance/1, check_id)
                                           409 = frame의 Step과 현재 Step이 다름 (stale, 결과 폐기)
  POST /api/sessions/{sid}/locate {image_base64, meta?} → target_locate/1: 검증 없이 Step의 승인된 target 영역만
                                           (reference 검출 + 승인 상대 영역. verdict 없음)
  GET  /                                   → Performer UI (static/performer_demo.html, Live Camera)
  GET  /static/{name}.js                   → UI 스크립트 (static/ 안 .js만)

- 요청별 thread 서버. GPU check만 engine_lock으로 직렬 (Step 이동은 inference 중에도 즉시).
- demo_image는 허용된 dev/benchmark 이미지 폴더 안의 상대 경로만 받는다.
"""

import base64
import hmac
import binascii
import json
import re
import sys
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .paths import AI_ROOT
from .performer import StaleStepError

STATIC = Path(__file__).resolve().parent / "static"
DEMO_IMAGE_ROOTS = ("server/data/benchmark/static_spatial_v1/images", "server/data/dev")
MAX_BODY = 25 * 2**20


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def resolve_demo_image(rel, root=AI_ROOT):
    p = (Path(root) / rel).resolve()
    allowed = [(Path(root) / r).resolve() for r in DEMO_IMAGE_ROOTS]
    if not any(a == p or a in p.parents for a in allowed) or p.suffix.lower() not in (".jpg", ".jpeg", ".png"):
        raise ApiError(400, f"demo_image는 {DEMO_IMAGE_ROOTS} 안의 jpg/png만 허용: {rel}")
    if not p.is_file():
        raise ApiError(404, f"demo_image 없음: {rel}")
    return p


def make_handler(service, *, root=AI_ROOT, extra_routes=(), pages=None, raw_routes=(), access_key=None):
    """extra_routes: [(method, regex, fn(m, body))] JSON API 추가 (app.py: 전수자·Q&A·인식).
    pages: {"/expert": "expert.html"} 정적 페이지. raw_routes: [(method, regex, fn(m, handler))] 업로드처럼 본문을 직접 읽는 경로.
    access_key: 팀 공용 AI 서버(터널로 공개)용 접속 키. 설정하면 모든 요청에 헤더 X-Access-Key(또는 ?key=)가 맞아야 한다."""
    pages = {"/": "performer_demo.html", "/index.html": "performer_demo.html", **(pages or {})}
    routes = list(extra_routes) + [
        ("GET", r"/api/skills", lambda m, b: service.list_skills()),
        ("GET", r"/api/skills/([^/]+)", lambda m, b: service.get_skill(m[1]).summary()),
        ("GET", r"/api/skills/([^/]+)/steps/([^/]+)", lambda m, b: _step(service, m[1], m[2])),
        ("POST", r"/api/sessions", lambda m, b: service.start_session(_need(b, "skill_id")).view()),
        ("GET", r"/api/sessions/([^/]+)", lambda m, b: service.session(m[1]).view()),
        ("POST", r"/api/sessions/([^/]+)/next", lambda m, b: service.session(m[1]).next()),
        ("POST", r"/api/sessions/([^/]+)/previous", lambda m, b: service.session(m[1]).previous()),
        ("POST", r"/api/sessions/([^/]+)/check",
         lambda m, b: service.session(m[1]).request_check(_frame(b, root), b.get("meta") if isinstance(b.get("meta"), dict) else None)),
        ("POST", r"/api/sessions/([^/]+)/locate",
         lambda m, b: service.session(m[1]).locate(_frame(b, root), b.get("meta") if isinstance(b.get("meta"), dict) else None)),
        ("POST", r"/api/sessions/([^/]+)/baseline", lambda m, b: service.session(m[1]).set_baseline(_frame(b, root))),
        ("POST", r"/api/sessions/([^/]+)/events", lambda m, b: _events(service, m[1], b)),
        ("POST", r"/api/sessions/([^/]+)/manual_confirm", lambda m, b: _manual_confirm(service.session(m[1]), b)),
        ("POST", r"/api/sessions/([^/]+)/observe", lambda m, b: service.session(m[1]).observe(_b64(_need(b, "image_base64")))),
    ]

    class Handler(BaseHTTPRequestHandler):
        server_version = "WhatNextPerformer/0.1"
        # HTTP/1.1: 'Expect: 100-continue'에 바로 답하고(.NET·curl 등 1초 지연 방지) 연결을 다시 쓴다.
        # 모든 응답에 Content-Length를 붙이고, 오류 응답 뒤에는 연결을 닫는다(읽지 않은 본문이 다음 요청에 섞이지 않게).
        protocol_version = "HTTP/1.1"
        _head = False

        def log_message(self, fmt, *args):  # 정상 요청은 조용히 (오류만 _send에서 한 줄씩 남긴다)
            pass

        def _log_error(self, status, payload):
            """오류 응답을 서버 창에 한 줄로 남긴다 — 팀원이 잘못 부른 요청을 AI 담당이 바로 볼 수 있게.
            409 stale(단계가 바뀐 뒤 도착한 판정)은 정상 흐름이라 남기지 않는다."""
            if isinstance(payload, dict) and payload.get("stale"):
                return
            msg = payload.get("error") if isinstance(payload, dict) else ""
            print(f"[{time.strftime('%H:%M:%S')}] {status} {self.command} {self.path.split('?')[0]} — {msg}", file=sys.stderr, flush=True)

        def _send(self, status, payload, ctype="application/json; charset=utf-8"):
            body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if status >= 400:
                self._log_error(status, payload)
                self.close_connection = True
            extra = {}
            if status == 200 and ctype.startswith("video/"):
                # iPhone Safari는 mp4를 Range 요청(206)으로만 재생한다 (튜토리얼 모드 Step 클립)
                extra = {"Accept-Ranges": "bytes", "Cache-Control": "private, max-age=3600"}
                rng = re.fullmatch(r"bytes=(\d*)-(\d*)", (self.headers.get("Range") or "").strip())
                if rng and (rng[1] or rng[2]):
                    n = len(body)
                    a, b = (int(rng[1]), int(rng[2]) if rng[2] else n - 1) if rng[1] else (max(0, n - int(rng[2])), n - 1)
                    b = min(b, n - 1)
                    if a > b:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{n}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    status, extra["Content-Range"], body = 206, f"bytes {a}-{b}/{n}", body[a:b + 1]
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in extra.items():
                self.send_header(k, v)
            if "Cache-Control" not in extra:
                self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self._head:                              # HEAD: 헤더(크기·종류)만, 본문 없음
                return
            # 32 KB씩 나눠 쓴다 (E24: 이 PC에서 64 KB 넘는 응답을 한 번에 쓰면 루프백 연결의 10~20%가 끊기거나 5 s 멈춤 —
            # 순수 http.server로도 재현. 나눠 쓰면 15/15, 0.1 s). 클립·참고 이미지·수행자 화면(66 KB)이 해당.
            for i in range(0, len(body), 32768):
                self.wfile.write(body[i:i + 32768])

        def _key_ok(self):
            if not access_key:
                return True
            got = self.headers.get("X-Access-Key") or ""
            if not got and "?" in self.path:
                from urllib.parse import parse_qs
                got = (parse_qs(self.path.split("?", 1)[1]).get("key") or [""])[0]
            return hmac.compare_digest(got.encode("utf-8"), access_key.encode("utf-8"))

        def _dispatch(self, method):
            path = self.path.split("?")[0].rstrip("/") or "/"
            if not self._key_ok():
                # 본문을 읽지 않고 답하면 Windows에서 연결이 끊겨(10054) 상대가 401 대신 '연결 끊김'을 본다 → 읽고 버린다
                n = int(self.headers.get("Content-Length") or 0)
                if 0 < n <= MAX_BODY:
                    self.rfile.read(n)
                elif n or "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
                    self.close_connection = True
                return self._send(401, {"error": "접속 키가 맞지 않습니다 (X-Access-Key)", "code": "ACCESS_KEY"})
            if method == "GET" and path in pages:
                return self._send(200, (STATIC / pages[path]).read_bytes(), "text/html; charset=utf-8")
            for meth, pat, fn in raw_routes:
                m = re.fullmatch(pat, path)
                if meth == method and m:
                    try:
                        out = fn(m, self)
                        return self._send(200, *out) if isinstance(out, tuple) else self._send(200, out)
                    except ApiError as e:
                        return self._send(e.status, {"error": str(e)})
                    except (KeyError, FileNotFoundError) as e:
                        return self._send(404, {"error": str(e).strip("'\"")})
                    except ValueError as e:
                        return self._send(400, {"error": str(e)})
                    except Exception as e:
                        traceback.print_exc()
                        return self._send(500, {"error": f"{type(e).__name__}: {e}"[:300]})
            m = re.fullmatch(r"/static/([A-Za-z0-9_\-]+\.js)", path)
            if method == "GET" and m and (STATIC / m[1]).is_file():
                return self._send(200, (STATIC / m[1]).read_bytes(), "text/javascript; charset=utf-8")
            m = re.fullmatch(r"/api/skills/([^/]+)/steps/([^/]+)/(reference|before)\.jpg", path)
            if method == "GET" and m:
                try:
                    img = _reference_image(service, m[1], m[2], kind=m[3])
                except KeyError as e:
                    return self._send(404, {"error": str(e).strip("'\"")})
                return self._send(200, img, "image/jpeg")
            try:
                body = {}
                if method == "POST":
                    raw = b"".join(read_body(self, MAX_BODY))
                    body = json.loads(raw.decode("utf-8")) if raw else {}
                    if not isinstance(body, dict):
                        raise ApiError(400, "JSON 본문은 객체({...})여야 합니다")
                for meth, pat, fn in routes:
                    m = re.fullmatch(pat, path)
                    if meth == method and m:
                        return self._send(200, fn(m, body))
                raise ApiError(404, f"없는 경로: {method} {path}")
            except StaleStepError as e:                 # Step이 바뀐 뒤 도착한 check → 결과 폐기
                self._send(409, {"error": str(e), "stale": True})
            except PermissionError as e:
                self._send(403, {"error": str(e)})
            except ApiError as e:
                self._send(e.status, {"error": str(e)})
            except KeyError as e:
                self._send(404, {"error": str(e).strip("'\"")})
            except json.JSONDecodeError:
                self._send(400, {"error": "JSON 본문이 아닙니다"})
            except Exception as e:  # 서버는 죽지 않는다 (원인은 서버 창에 traceback으로 남긴다)
                traceback.print_exc()
                self._send(500, {"error": f"{type(e).__name__}: {e}"[:300]})

        # CORS: 브라우저(Expo 웹 등)에서 AI 서버를 바로 불러도 막히지 않게. 휴대폰 앱(네이티브)은 원래 상관없다.
        # 공용 서버도 접속 키(X-Access-Key)가 있어야 하므로 출처를 열어도 키 검사는 그대로다.
        def end_headers(self):
            if self.close_connection:                   # 오류 뒤 연결을 닫는다고 알려야 클라이언트가 같은 연결을 다시 쓰다 끊기지 않는다
                self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Expose-Headers", "Content-Range, Accept-Ranges, Content-Length")
            super().end_headers()

        def do_OPTIONS(self):                       # 브라우저 사전 요청 — 키를 싣지 않으므로 키 검사 전에 답한다
            self.send_response(204)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Access-Key, Range")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            self._head = False
            self._dispatch("GET")

        def do_HEAD(self):                          # 일부 영상·다운로드 라이브러리가 먼저 크기를 묻는다
            self._head = True
            self._dispatch("GET")

        def do_POST(self):
            self._head = False
            self._dispatch("POST")

    return Handler


def _manual_confirm(session, body=None):
    try:
        img = (body or {}).get("image_base64")
        return session.manual_confirm(_b64(img) if img else None)
    except ValueError as e:
        raise ApiError(400, str(e)) from None


def _reference_image(service, skill_id, step_id, kind="reference"):
    """reference = 전수자 완료 장면, before = 전수자 시점 시작 전 장면."""
    st = next((s for s in service.get_skill(skill_id).steps if s.step_id == step_id), None)
    path = None if st is None else (st.reference_before if kind == "before" else st.reference_image)
    if not path:
        raise KeyError(f"참고 장면 없음: {skill_id}/{step_id}/{kind}")
    return Path(path).read_bytes()


DRAIN_MAX = 8 * 2**30          # 한도를 넘은 본문도 이만큼까지는 읽어 버리고 413을 보낸다 (그보다 크면 연결을 끊는다)


def read_body(handler, limit, too_big="요청이 너무 큽니다"):
    """요청 본문을 조각으로 준다. Content-Length와 Transfer-Encoding: chunked 둘 다 받는다.
    (Expo·Node는 길이를 미리 보내지만, Flutter 스트리밍 요청·Spring WebClient 등은 chunked로 보낼 수 있다)
    한도를 넘으면 본문을 끝까지 읽어 버린 뒤 413을 낸다 — 안 읽고 끊으면 cloudflared 터널·프록시가 우리 JSON 대신 502 HTML을 보낸다."""
    def drain(n):
        while n > 0:
            c = handler.rfile.read(min(n, 1 << 20))
            if not c:
                return
            n -= len(c)

    if "chunked" in (handler.headers.get("Transfer-Encoding") or "").lower():
        total, over = 0, False
        while True:
            line = handler.rfile.readline(65537)
            if not line:
                raise ApiError(400, "본문이 중간에 끊겼습니다")
            size = int(line.split(b";", 1)[0].strip() or b"0", 16)
            if size == 0:
                while handler.rfile.readline(65537) not in (b"\r\n", b"\n", b""):
                    pass                                   # trailer
                if over:
                    raise ApiError(413, too_big)
                return
            total += size
            if total > limit or over:
                over = True
                if total > DRAIN_MAX:
                    raise ApiError(413, too_big)
                drain(size)
                handler.rfile.readline()
                continue
            left = size
            while left:
                chunk = handler.rfile.read(min(left, 1 << 20))
                if not chunk:
                    raise ApiError(400, "본문이 중간에 끊겼습니다")
                left -= len(chunk)
                yield chunk
            handler.rfile.readline()                      # 조각 끝 CRLF
    else:
        n = int(handler.headers.get("Content-Length") or 0)
        if n > limit:
            if n <= DRAIN_MAX:
                drain(n)
            raise ApiError(413, too_big)
        left = n
        while left:
            chunk = handler.rfile.read(min(left, 1 << 20))
            if not chunk:
                raise ApiError(400, "본문이 중간에 끊겼습니다")
            left -= len(chunk)
            yield chunk


def _need(body, key):
    if not body.get(key):
        raise ApiError(400, f"{key} 필요")
    return body[key]


def _step(service, skill_id, step_id):
    skill = service.get_skill(skill_id)
    st = next((s for s in skill.steps if s.step_id == step_id), None)
    if st is None:
        raise KeyError(f"step 없음: {step_id}")
    return st.to_dict()


def _events(service, sid, body):
    try:
        return service.record_events(sid, body.get("events", body))
    except ValueError as e:
        raise ApiError(400, str(e)) from None


def _b64(data):
    if data.startswith("data:"):
        data = data.split(",", 1)[1]
    try:
        return base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(400, "base64 디코딩 실패") from None


def _frame(body, root):
    if body.get("frames"):                       # 시간 상태 Step: 최근 N초 frame 묶음 (시간 순)
        fr = body["frames"]
        if not isinstance(fr, list) or not 4 <= len(fr) <= 40:
            raise ApiError(400, "frames는 4~40장의 base64 목록")
        return [_b64(f) for f in fr]
    if body.get("image_base64"):
        data = body["image_base64"]
        if not isinstance(data, str):
            raise ApiError(400, "image_base64는 문자열(JPEG base64)이어야 합니다")
        if data.startswith("data:"):
            data = data.split(",", 1)[1]
        try:
            return base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError):
            raise ApiError(400, "image_base64 디코딩 실패") from None
    if body.get("demo_image"):
        return str(resolve_demo_image(body["demo_image"], root))
    raise ApiError(400, "image_base64 또는 demo_image 필요")


def serve(service, host="127.0.0.1", port=8800, **handler_kw):
    """요청별 thread. check(GPU)는 PerformerService.engine_lock으로 직렬, Step 이동·manual 확인은 그동안에도 처리된다."""
    httpd = ThreadingHTTPServer((host, port), make_handler(service, **handler_kw))
    httpd.daemon_threads = True
    return httpd
