"""원격 GPU 서버 연결 — 모델(llama-server)을 이 PC가 아니라 다른 GPU 서버에서 돌린다.

GPU 서버에서는 `server/scripts/model_gateway.py`가 모델들을 띄우고 주소 하나로 묶는다:
    https://<GPU 서버>/<모델 이름>/...   →   그 서버 안의 llama-server (예: /qwen3-vl-8b/v1/chat/completions)
이 PC의 AI 서버는 `whatnext_server.py --remote-gpu <주소> --remote-key <키> --remote-models analysis|all|이름,…`로 붙는다.

- analysis (권장): 전수자 영상 분석 모델(Qwen3-VL-8B)만 원격 → 이 PC GPU는 실시간 판정만 → 분석 중에도 판정이 멈추지 않는다.
- all: 모든 llama-server 모델을 원격으로. (Grounding DINO·DINOv2·Whisper는 계속 이 PC에서 돈다)

키는 원격 주소로 가는 요청에만 `Authorization: Bearer <키>`로 붙는다 (로컬 모델 요청에는 붙지 않는다).
"""

_CFG = {"base": None, "key": None, "names": frozenset()}

ANALYSIS_MODELS = ("qwen3-vl-8b",)


def configure(base=None, key=None, names=()):
    """base: 'https://…' (끝 / 없이). names: 원격으로 돌릴 모델 이름들."""
    _CFG.update(base=(base or "").rstrip("/") or None, key=key or None, names=frozenset(names or ()))


def is_remote(name):
    return bool(_CFG["base"]) and name in _CFG["names"]


def model_url(name, local_port):
    return f"{_CFG['base']}/{name}" if is_remote(name) else f"http://127.0.0.1:{local_port}"


def auth_headers(url):
    """원격 GPU 서버로 가는 요청에만 키를 붙인다."""
    if _CFG["base"] and _CFG["key"] and str(url).startswith(_CFG["base"] + "/"):
        return {"Authorization": f"Bearer {_CFG['key']}"}
    return {}


def describe():
    if not _CFG["base"]:
        return "원격 GPU 없음 (모든 모델을 이 PC에서)"
    return f"원격 GPU {_CFG['base']} · 원격 모델: {', '.join(sorted(_CFG['names'])) or '없음'}"
