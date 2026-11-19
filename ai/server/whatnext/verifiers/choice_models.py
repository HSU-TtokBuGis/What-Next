"""Choice model provider — FocusAreaChoiceVerifier가 쓰는 '닫힌 선택지 결정' 인터페이스.

  model.decide(image, state, instructions, choices) -> {"choice", "probabilities", "confidence"}
    image   : PIL.Image (이미 crop·축소됨)
    choices : {choice_id: description}
  반환 choice는 choices의 id 중 하나, probabilities는 정확히 그 id들. 형식 위반은 InvalidChoice.

D1ChoiceModel: LiquidAI d1 llama-server의 `/v1/systemone` choice 질문 (텍스트 생성 없음, 한 번의 forward pass).
"""

import base64
import io

QUESTION_KEY = "step_check"


class InvalidChoice(ValueError):
    def __init__(self, reason, body):
        super().__init__(f"invalid choice decision ({reason}): {body!r}"[:2000])
        self.reason, self.body = reason, body


def image_data_url(image, quality=90):
    buf = io.BytesIO()
    image.convert("RGB").save(buf, format="JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def parse_choice(body, ids, key=QUESTION_KEY):
    try:
        ans = body["answers"][key]
    except (KeyError, TypeError):
        raise InvalidChoice(f"missing answers.{key}", body) from None
    if not isinstance(ans, dict):
        raise InvalidChoice("answer is not an object", body)
    choice, probs, conf = ans.get("choice"), ans.get("probabilities"), ans.get("confidence")
    if choice not in ids:
        raise InvalidChoice(f"choice not allowed: {choice!r}", body)
    if not isinstance(probs, dict) or set(probs) != set(ids):
        raise InvalidChoice("probabilities must have exactly the choice ids", body)
    for v in list(probs.values()) + ([conf] if conf is not None else []):
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0.0 <= float(v) <= 1.0:
            raise InvalidChoice(f"probability out of range: {v!r}", body)
    return {"choice": choice, "probabilities": {k: float(v) for k, v in probs.items()},
            "confidence": None if conf is None else float(conf)}


class D1ChoiceModel:
    provider = "d1"

    def __init__(self, client=None, *, name="d1-2b-q8_0"):
        if client is None:
            from ..d1_verifier import D1ServerClient
            client = D1ServerClient()
        self.client, self.name = client, name
        self.last_body = None

    def payload(self, image, state, instructions, choices):
        images = image if isinstance(image, (list, tuple)) else [image]   # reference_compare: 여러 장 (기준 → 현재 순)
        return {"state": state, "images": [image_data_url(im) for im in images],
                "questions": {QUESTION_KEY: {"type": "choice", "instructions": instructions, "criteria": dict(choices)}}}

    def decide(self, image, state, instructions, choices):
        self.last_body = None
        body = self.client.systemone(self.payload(image, state, instructions, choices))
        self.last_body = body
        return parse_choice(body, list(choices))
