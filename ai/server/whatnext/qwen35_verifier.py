"""Qwen3.5 EvidenceVerifier — local llama-server(OpenAI 호환 /v1/chat/completions) client.

Python V2 → localhost HTTP → llama-server (Qwen3.5 + mmproj) → evidence label 1개.
EvidenceVerifier interface의 한 구현체일 뿐이다. Procedure / Tracker / Router / label 의미에 관여하지 않는다.

- 서버 실행: server/scripts/qwen35_server.py (이 모듈은 서버를 띄우지 않는다)
- 서버가 없거나 load 중(503) → VerifierUnavailable, 시간 초과 → TimeoutError, 그 외 → 예외
- 출력은 앞뒤 whitespace만 제거하고 허용 label과 정확히 같아야 한다. 의미를 추측해 고치지 않는다.
  (InvalidModelOutput에 raw 출력을 담아 올린다 → benchmark에서 error로 기록)
- 표준 라이브러리만 쓴다. 이미지 전처리에만 Pillow(선택 import)를 쓴다.
"""

import base64
import http.client
import io
import json
import socket
import urllib.parse

from .benchmark import EvidenceResult, EvidenceVerifier, VerifierUnavailable

DEFAULT_URL = "http://127.0.0.1:8091"
TWO_CLASS = ("COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE")

# baseline prompt v1 — 결과를 보고 바꾸지 않는다. 바꾸면 PROMPT_VERSION을 올리고 별도 실험으로 기록한다.
PROMPT_VERSION = "evidence-2class-ko/1"
PROMPT_TEMPLATE = (
    "작업 단계: {instruction}\n"
    "완료 기준: {criterion}\n"
    "이 사진 한 장만 보고 완료 기준이 충족되었는지 판단하라.\n"
    "충족되었으면 COMPLETE_EVIDENCE, 충족되지 않았으면 INCOMPLETE_EVIDENCE를 출력하라.\n"
    "다른 말 없이 두 label 중 하나만 출력하라."
)


class InvalidModelOutput(ValueError):
    def __init__(self, raw):
        super().__init__(f"invalid model output: {raw!r}")
        self.raw = raw


def build_prompt(step):
    """현재 Step의 instruction과 completion criterion만 쓴다 (전체 Skill/영상 없음)."""
    return PROMPT_TEMPLATE.format(instruction=step.instruction, criterion=" / ".join(step.criteria.complete))


def parse_label(text, allowed=TWO_CLASS):
    """앞뒤 whitespace만 제거. 허용 label과 정확히 일치하지 않으면 InvalidModelOutput."""
    label = (text or "").strip()
    if label not in allowed:
        raise InvalidModelOutput(text)
    return label


def prepare_image(path, max_edge=768, quality=90):
    """EXIF 회전 적용 → 긴 변 max_edge로 축소 → JPEG base64 data URL. (llama.cpp 디코더는 EXIF 회전을 적용하지 않는다)"""
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((max_edge, max_edge))
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii"), im.size


CONNECT_TIMEOUT_S = 5.0  # Windows는 닫힌 localhost 포트 거부에 ~2초가 걸린다


def _http_transport(url, payload, timeout_s):
    """연결 단계 실패 → VerifierUnavailable (서버 없음), 응답 대기 초과 → TimeoutError (추론 지연)."""
    u = urllib.parse.urlsplit(url)
    if u.scheme == "https":                           # 원격 GPU 서버 (cloudflared 터널 등)
        conn = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=max(CONNECT_TIMEOUT_S, 5.0))
    else:
        conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=CONNECT_TIMEOUT_S)
    try:
        try:
            conn.connect()
        except OSError as exc:  # refused / connect timeout / unreachable
            raise VerifierUnavailable(f"llama-server 연결 불가: {exc}") from exc
        conn.sock.settimeout(timeout_s)
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        try:
            from .remote import auth_headers
            conn.request("GET" if data is None else "POST", (u.path or "/") + (f"?{u.query}" if u.query else ""), body=data,
                         headers={"Content-Type": "application/json", **auth_headers(url)})
            resp = conn.getresponse()
            raw = resp.read().decode("utf-8", "replace")
        except (socket.timeout, TimeoutError) as exc:
            raise TimeoutError(f"llama-server 응답 없음 ({timeout_s}s)") from exc
        except (ConnectionError, http.client.HTTPException) as exc:
            raise VerifierUnavailable(f"llama-server 연결 끊김: {exc}") from exc
        try:
            return resp.status, json.loads(raw)
        except ValueError:
            return resp.status, raw
    finally:
        conn.close()


class LlamaServerClient:
    def __init__(self, base_url=DEFAULT_URL, timeout_s=30.0, transport=_http_transport):
        self.base_url, self.timeout_s, self.transport = base_url.rstrip("/"), timeout_s, transport

    def health(self):
        """True = 요청 처리 가능. load 중(503)이나 연결 불가는 False."""
        try:
            status, body = self.transport(self.base_url + "/health", None, 5.0)
        except (VerifierUnavailable, TimeoutError):
            return False
        return status == 200 and isinstance(body, dict) and body.get("status") == "ok"

    def chat(self, payload):
        status, body = self.transport(self.base_url + "/v1/chat/completions", payload, self.timeout_s)
        if status == 503:
            raise VerifierUnavailable(f"llama-server 503 (model loading?): {body}")
        if status != 200:
            raise RuntimeError(f"llama-server HTTP {status}: {body}")
        return body


class Qwen35EvidenceVerifier(EvidenceVerifier):
    """closed 2-class (기본) evidence verifier. 결정적 설정: temperature 0, 짧은 max_tokens, reasoning은 서버에서 off."""

    def __init__(self, client=None, *, name="qwen3.5-2b-q4km", allowed=TWO_CLASS, max_edge=768, max_tokens=16):
        self.client = client or LlamaServerClient()
        self.name, self.allowed, self.max_edge, self.max_tokens = name, allowed, max_edge, max_tokens
        self.last_raw = None
        self.last_usage = None

    def request_payload(self, step, image_url):
        return {
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": image_url}},
                {"type": "text", "text": build_prompt(step)},
            ]}],
            "temperature": 0.0,          # llama.cpp: temperature 0 = greedy
            "max_tokens": self.max_tokens,
            "stream": False,
        }

    def assess(self, step, sample):
        image_url, _ = prepare_image(sample.image, self.max_edge)
        body = self.client.chat(self.request_payload(step, image_url))
        try:
            raw = body["choices"][0]["message"].get("content")
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"unexpected response shape: {body!r}") from exc
        self.last_raw, self.last_usage = raw, body.get("usage")
        return EvidenceResult(parse_label(raw, self.allowed), evidence=f"raw={raw!r}")
