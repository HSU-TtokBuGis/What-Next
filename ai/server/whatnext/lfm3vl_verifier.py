"""LiquidAI LFM3-VL EvidenceVerifier — llama-server `/v1/chat/completions` (thinking 기본 on) client.

d1-2B의 기반 VLM을 같은 benchmark에서 시험해, 실패가 vision backbone의 문제인지 decision formulation의 문제인지 가른다.

- prompt는 Qwen baseline과 **같은 텍스트** (`evidence-2class-ko/1`, 현재 Step instruction + completion criterion만).
- 이미지 전처리도 동일 (EXIF 회전 + 긴 변 768): qwen35_verifier.prepare_image 재사용.
- sampling은 공식 model card 권장값 그대로: temperature 0.1, top_p 1.0, top_k 50, min_p 0.0, repeat_penalty 1.1.
- thinking 기본 동작 유지. 서버(--reasoning-format 기본 auto)가 추론을 `reasoning_content`로 분리한다.
  최종 prediction은 final answer(`content`)만 쓴다. content에 `</think>`가 남아 있으면 마지막 `</think>` 뒤만 final로 본다
  (chat template과 같은 구조적 분리, 의미 추측 없음). final은 Qwen과 같은 strict parser로 읽는다.
"""

import json

from .benchmark import EvidenceResult, EvidenceVerifier
from .qwen35_verifier import (PROMPT_VERSION, TWO_CLASS, InvalidModelOutput, LlamaServerClient, build_prompt,
                              parse_label, prepare_image)

DEFAULT_URL = "http://127.0.0.1:8093"
SAMPLING = {"temperature": 0.1, "top_p": 1.0, "top_k": 50, "min_p": 0.0, "repeat_penalty": 1.1}  # model card 권장
MAX_TOKENS = 16384  # model card: reasoning can be long (transformers 예시 max_new_tokens=16384)
SEED = 42           # 재현성용 고정 seed (분포는 바꾸지 않음)


def split_final(content, reasoning=None):
    """(final_text, reasoning_text). 서버가 분리했으면 그대로, content에 think 블록이 남았으면 구조적으로 분리한다."""
    text = content or ""
    if "</think>" in text:
        head, final = text.rsplit("</think>", 1)
        reasoning = (reasoning or "") + head.replace("<think>", "")
        return final, reasoning
    if "<think>" in text:  # 열렸지만 닫히지 않음 = 추론 도중 끊김
        raise InvalidModelOutput(content)
    return text, reasoning


class LFM3VLServerClient(LlamaServerClient):
    def __init__(self, base_url=DEFAULT_URL, timeout_s=180.0, **kw):
        super().__init__(base_url, timeout_s, **kw)


class LFM3VLEvidenceVerifier(EvidenceVerifier):
    """closed 2-class evidence verifier (generative VLM + thinking)."""

    def __init__(self, client=None, *, name="lfm3-vl-2b-q8_0", allowed=TWO_CLASS, max_edge=768,
                 max_tokens=MAX_TOKENS, seed=SEED):
        self.client = client or LFM3VLServerClient()
        self.name, self.allowed, self.max_edge = name, allowed, max_edge
        self.max_tokens, self.seed = max_tokens, seed
        self.prompt_version = PROMPT_VERSION
        self.last = None

    def request_payload(self, step, image_url):
        return {
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": image_url}},
                {"type": "text", "text": build_prompt(step)},
            ]}],
            **SAMPLING, "max_tokens": self.max_tokens, "seed": self.seed, "stream": False,
        }

    def assess(self, step, sample):
        self.last = None
        image_url, _ = prepare_image(sample.image, self.max_edge)
        body = self.client.chat(self.request_payload(step, image_url))
        try:
            choice = body["choices"][0]
            msg = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"unexpected response shape: {body!r}"[:2000]) from exc
        content, reasoning = msg.get("content"), msg.get("reasoning_content")
        self.last = {"raw_content": content, "reasoning": reasoning, "finish_reason": choice.get("finish_reason"),
                     "usage": body.get("usage"), "timings": body.get("timings"), "final": None}
        if choice.get("finish_reason") == "length":  # max_tokens에서 잘림 → final answer 없음
            raise InvalidModelOutput(content)
        final, reasoning = split_final(content, reasoning)
        self.last.update(final=final, reasoning=reasoning)
        label = parse_label(final, self.allowed)
        return EvidenceResult(label, evidence=json.dumps({"final": final, "reasoning_chars": len(reasoning or "")},
                                                         ensure_ascii=False))
