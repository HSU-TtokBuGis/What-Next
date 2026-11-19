"""LLM/VLM provider 계층 — 전수자 파이프라인(관찰·구조화)과 Q&A가 같은 인터페이스를 쓴다.

  client.complete(messages, *, images=None, json_schema=None, max_tokens=..., temperature=0) -> str
  complete_json(client, prompt, schema, images=None) -> dict   (형식 위반이면 1회 재요청 후 LLMError)

Provider
- OpenAICompatClient : llama-server(/v1/chat/completions) 로컬 모델(Qwen3-VL-8B, Qwen3.5-2B …) 또는 OpenAI 호환 API.
                       json_schema가 있으면 response_format으로 보내 문법 제약 디코딩을 쓴다 (llama.cpp 지원).
- GeminiClient       : Google Gemini REST (SDK 없이 urllib). 영상 파일 업로드(File API) + generateContent.
                       API 키는 환경변수 GEMINI_API_KEY에서만 읽고 로그에 남기지 않는다.
- FakeClient         : 테스트용 (정해진 응답을 순서대로/함수로 돌려준다).

모델 선택 근거는 docs/model_review.md. 요점: 전수자 offline 분석은 video+audio native 강한 모델(Gemini)이 가장 정확했고(v1),
키가 없거나 데이터를 밖으로 보낼 수 없을 때는 STT(Whisper) + 로컬 VLM keyframe 관찰로 대체한다.
"""

import base64
import io
import json
import mimetypes
import os
import time
import urllib.error
import urllib.request
from pathlib import Path


class LLMError(RuntimeError):
    pass


class LLMUnavailable(LLMError):
    pass


def _post(url, payload, timeout, headers=None, raw=None, method="POST"):
    data = raw if raw is not None else json.dumps(payload).encode("utf-8")
    h = {"Content-Type": "application/json"} if raw is None else {}
    from .remote import auth_headers
    h.update(auth_headers(url))                       # 원격 GPU 서버(model_gateway)로 가는 요청에만 키
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            return r.status, dict(r.headers), body
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read()
    except (urllib.error.URLError, ConnectionError) as e:
        raise LLMUnavailable(f"연결 불가: {url.split('?')[0]} ({e})") from None
    except TimeoutError:
        raise LLMUnavailable(f"timeout {timeout}s: {url.split('?')[0]}") from None


def image_url(img, max_edge=768, quality=88):
    """PIL.Image | bytes(JPEG/PNG) | path → data URL."""
    from PIL import Image, ImageOps
    if isinstance(img, (bytes, bytearray)):
        img = Image.open(io.BytesIO(img))
    elif isinstance(img, (str, Path)):
        img = Image.open(img)
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((max_edge, max_edge))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def extract_json(text):
    """모델 출력에서 첫 JSON 값(object/array)을 꺼낸다 (```json 펜스, 앞뒤 설명 허용)."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t[3:]
        t = t.rsplit("```", 1)[0]
    starts = [i for i in (t.find("{"), t.find("[")) if i >= 0]
    if not starts:
        raise LLMError(f"JSON 없음: {text[:200]!r}")
    dec = json.JSONDecoder()
    obj, _ = dec.raw_decode(t[min(starts):])
    return obj


class OpenAICompatClient:
    """llama-server 또는 OpenAI 호환 /v1/chat/completions."""

    def __init__(self, base_url="http://127.0.0.1:8093", *, model="local", api_key=None, timeout_s=300.0,
                 image_max_edge=768, schema_mode="json_schema"):
        self.base_url, self.model, self.api_key = base_url.rstrip("/"), model, api_key
        self.timeout_s, self.image_max_edge, self.schema_mode = timeout_s, image_max_edge, schema_mode
        self.name = f"openai-compat:{model}"
        self.last_usage = None

    def health(self):
        try:
            st, _, body = _post(self.base_url + "/health", None, 5.0, raw=b"", method="GET")
            return st == 200
        except LLMUnavailable:
            return False

    def complete(self, messages, *, images=None, json_schema=None, max_tokens=2048, temperature=0.0):
        msgs = [dict(m) for m in messages]
        if images:
            last = msgs[-1]
            content = [{"type": "image_url", "image_url": {"url": image_url(im, self.image_max_edge)}} for im in images]
            content.append({"type": "text", "text": last["content"]})
            msgs[-1] = {"role": last["role"], "content": content}
        payload = {"model": self.model, "messages": msgs, "max_tokens": max_tokens, "temperature": temperature,
                   "stream": False}
        if json_schema is not None and self.schema_mode == "json_schema":
            payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "schema": json_schema}}
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        st, _, body = _post(self.base_url + "/v1/chat/completions", payload, self.timeout_s, headers)
        if st == 503:
            raise LLMUnavailable("모델 서버 준비 중 (503)")
        if st != 200:
            raise LLMError(f"HTTP {st}: {body[:300]!r}")
        d = json.loads(body)
        self.last_usage = d.get("usage")
        return d["choices"][0]["message"].get("content") or ""


def _dotenv_key(name):
    """ai/.env (git 제외)의 NAME=값. 키를 코드·로그에 남기지 않는다."""
    from .paths import AI_ROOT
    p = AI_ROOT / ".env"
    if not p.is_file():
        return None
    for line in p.read_text(encoding="utf-8").splitlines():
        k, _, v = line.partition("=")
        if k.strip() == name and v.strip():
            return v.strip().strip('"').strip("'")
    return None


class GeminiClient:
    """Gemini REST. complete()는 text/image, analyze_video()는 File API 업로드 후 영상+오디오 이해."""

    API = "https://generativelanguage.googleapis.com"

    def __init__(self, model="gemini-3.8-flash", *, api_key=None, timeout_s=600.0, transport=_post, min_interval_s=0.0,
                 retries=5):
        self.model, self.timeout_s, self.transport = model, timeout_s, transport
        self.min_interval_s, self.retries, self._last_call = min_interval_s, retries, 0.0   # 무료 등급 분당 한도 대응
        self._key = api_key or os.environ.get("GEMINI_API_KEY") or _dotenv_key("GEMINI_API_KEY")
        if not self._key:
            raise LLMUnavailable("GEMINI_API_KEY가 설정되어 있지 않다")
        self.name = f"gemini:{model}"
        self.last_usage = None

    def _gen(self, parts, json_schema, max_tokens, temperature):
        cfg = {"temperature": temperature, "maxOutputTokens": max_tokens}
        if json_schema is not None:
            cfg.update(responseMimeType="application/json", responseJsonSchema=json_schema)
        url = f"{self.API}/v1beta/models/{self.model}:generateContent"
        for attempt in range(self.retries + 1):
            wait = self.min_interval_s - (time.time() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.time()
            st, _, body = self.transport(url, {"contents": [{"role": "user", "parts": parts}], "generationConfig": cfg},
                                         self.timeout_s, {"x-goog-api-key": self._key})
            if st in (429, 500, 503) and attempt < self.retries:
                time.sleep(min(60, 4 * 2 ** attempt))           # 지수 backoff (분당 한도·일시 장애)
                continue
            break
        if st in (429, 500, 503):
            raise LLMUnavailable(f"Gemini HTTP {st}: {body[:200]!r}")
        if st != 200:
            raise LLMError(f"Gemini HTTP {st}: {body[:300]!r}")
        d = json.loads(body)
        self.last_usage = d.get("usageMetadata")
        cands = d.get("candidates") or []
        if not cands:
            raise LLMError(f"Gemini 응답에 candidate 없음: {str(d)[:300]}")
        return "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))

    def complete(self, messages, *, images=None, json_schema=None, max_tokens=8192, temperature=0.0):
        text = "\n\n".join(m["content"] for m in messages if isinstance(m.get("content"), str))
        parts = []
        for im in images or []:
            url = image_url(im)
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": url.split(",", 1)[1]}})
        parts.append({"text": text})
        return self._gen(parts, json_schema, max_tokens, temperature)

    def upload(self, path):
        """File API resumable upload → file uri (ACTIVE까지 대기)."""
        path = Path(path)
        mime = mimetypes.guess_type(path.name)[0] or "video/mp4"
        size = path.stat().st_size
        st, hdr, body = self.transport(
            f"{self.API}/upload/v1beta/files", {"file": {"display_name": path.name}}, 60,
            {"x-goog-api-key": self._key, "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
             "X-Goog-Upload-Header-Content-Length": str(size), "X-Goog-Upload-Header-Content-Type": mime})
        up = {k.lower(): v for k, v in hdr.items()}.get("x-goog-upload-url")
        if st != 200 or not up:
            raise LLMError(f"Gemini 업로드 시작 실패 HTTP {st}: {body[:200]!r}")
        st, _, body = self.transport(up, None, self.timeout_s,
                                     {"X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize",
                                      "Content-Length": str(size)}, raw=path.read_bytes())
        if st != 200:
            raise LLMError(f"Gemini 업로드 실패 HTTP {st}: {body[:200]!r}")
        f = json.loads(body)["file"]
        for _ in range(120):
            if f.get("state") in ("ACTIVE", None):
                return f["uri"], mime
            if f.get("state") == "FAILED":
                raise LLMError("Gemini 파일 처리 실패")
            time.sleep(2)
            st, _, body = self.transport(f"{self.API}/v1beta/{f['name']}", None, 30, {"x-goog-api-key": self._key},
                                         raw=b"", method="GET")
            f = json.loads(body)
        raise LLMError("Gemini 파일 처리 대기 초과")

    def analyze_video(self, video_path, prompt, json_schema, *, max_tokens=16384):
        uri, mime = self.upload(video_path)
        return self._gen([{"fileData": {"fileUri": uri, "mimeType": mime}}, {"text": prompt}], json_schema, max_tokens, 0.0)


class FakeClient:
    """테스트용. responses: 문자열 목록(순서대로) 또는 fn(messages, images, json_schema) -> str."""

    name = "fake"

    def __init__(self, responses):
        self.responses, self.calls = responses, []

    def complete(self, messages, *, images=None, json_schema=None, max_tokens=2048, temperature=0.0):
        self.calls.append({"messages": messages, "n_images": len(images or []), "schema": json_schema})
        if callable(self.responses):
            return self.responses(messages, images, json_schema)
        if not self.responses:
            raise LLMError("FakeClient 응답 소진")
        r = self.responses.pop(0)
        return r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)


def complete_json(client, prompt, schema, *, images=None, system=None, max_tokens=4096, retries=1):
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    last = None
    for _ in range(retries + 1):
        text = client.complete(msgs, images=images, json_schema=schema, max_tokens=max_tokens)
        try:
            return extract_json(text)
        except (LLMError, json.JSONDecodeError) as e:
            last = e
            msgs = msgs + [{"role": "assistant", "content": text[:2000]},
                           {"role": "user", "content": "형식이 잘못되었다. 설명 없이 스키마에 맞는 JSON만 다시 출력하라."}]
    raise LLMError(f"JSON 형식 위반: {last}")
