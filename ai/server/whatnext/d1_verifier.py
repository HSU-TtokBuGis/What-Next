"""LiquidAI d1 EvidenceVerifier — llama-server의 native decision endpoint `/v1/systemone` client.

d1은 텍스트를 생성하지 않고 한 번의 forward pass로 typed answer + 확률을 돌려주는 decision model이다.
여기서는 `choice` 질문 하나(선택지 = evidence label 2개)를 보내고, 모델이 고른 `choice`를 그대로 label로 쓴다.
확률은 원본 그대로 기록만 하고 threshold로 prediction을 바꾸지 않는다.

- EvidenceVerifier interface의 구현체일 뿐이다. Procedure / Tracker / Router / label 의미에 관여하지 않는다.
- 이미지 전처리는 Qwen verifier와 동일 (EXIF 회전 + 긴 변 768): qwen35_verifier.prepare_image 재사용.
- 서버 없음/load 중 → VerifierUnavailable, 응답 대기 초과 → TimeoutError, 형식 위반 → InvalidDecision.
"""

import json

from .benchmark import EvidenceResult, EvidenceVerifier, VerifierUnavailable
from .qwen35_verifier import LlamaServerClient, prepare_image

DEFAULT_URL = "http://127.0.0.1:8092"
TWO_CLASS = ("COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE")
QUESTION = "step_evidence"

# baseline question v1 — 결과를 보고 바꾸지 않는다. 바꾸면 버전을 올리고 별도 실험으로 기록한다.
QUESTION_VERSION = "d1-choice-2class-ko/1"
STATE_TEMPLATE = "작업 단계: {instruction}\n완료 기준: {criterion}"
QUESTION_INSTRUCTIONS = "이 사진에서 작업 단계의 완료 기준이 충족되었는가?"
CHOICE_CRITERIA = {
    "COMPLETE_EVIDENCE": "완료 기준이 사진에서 충족되었다",
    "INCOMPLETE_EVIDENCE": "완료 기준이 사진에서 충족되지 않았다",
}


class InvalidDecision(ValueError):
    def __init__(self, reason, body):
        super().__init__(f"invalid d1 decision ({reason}): {body!r}"[:2000])
        self.reason, self.body = reason, body


def build_state(step):
    """현재 Step의 instruction과 completion criterion만 쓴다 (전체 Skill/영상 없음)."""
    return STATE_TEMPLATE.format(instruction=step.instruction, criterion=" / ".join(step.criteria.complete))


def build_questions(allowed=TWO_CLASS):
    return {QUESTION: {"type": "choice", "instructions": QUESTION_INSTRUCTIONS,
                       "criteria": {k: CHOICE_CRITERIA[k] for k in allowed}}}


def parse_decision(body, allowed=TWO_CLASS):
    """body["answers"][QUESTION] → (choice, confidence, probabilities). 의미를 추측해 고치지 않는다."""
    try:
        ans = body["answers"][QUESTION]
    except (KeyError, TypeError):
        raise InvalidDecision("missing answers.step_evidence", body) from None
    if not isinstance(ans, dict):
        raise InvalidDecision("answer is not an object", body)
    choice, probs, conf = ans.get("choice"), ans.get("probabilities"), ans.get("confidence")
    if choice not in allowed:
        raise InvalidDecision(f"choice not allowed: {choice!r}", body)
    if not isinstance(probs, dict) or set(probs) != set(allowed):
        raise InvalidDecision("probabilities must have exactly the allowed labels", body)
    for v in list(probs.values()) + ([conf] if conf is not None else []):
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0.0 <= float(v) <= 1.0:
            raise InvalidDecision(f"probability out of range: {v!r}", body)
    return choice, (None if conf is None else float(conf)), {k: float(v) for k, v in probs.items()}


def decision_record(choice, confidence, probs):
    """저장용: 원본 확률 + 선택 확률 + margin + choice가 argmax와 같은지."""
    ranked = sorted(probs.values(), reverse=True)
    return {"choice": choice, "confidence": confidence, "probabilities": probs,
            "p_complete": probs.get("COMPLETE_EVIDENCE"), "p_incomplete": probs.get("INCOMPLETE_EVIDENCE"),
            "selected_probability": probs[choice],
            "margin": round(ranked[0] - ranked[1], 6) if len(ranked) > 1 else None,
            "choice_matches_argmax": probs[choice] == ranked[0]}


class D1ServerClient(LlamaServerClient):
    def __init__(self, base_url=DEFAULT_URL, timeout_s=30.0, **kw):
        super().__init__(base_url, timeout_s, **kw)

    def systemone(self, payload):
        status, body = self.transport(self.base_url + "/v1/systemone", payload, self.timeout_s)
        if status == 503:
            raise VerifierUnavailable(f"llama-server 503 (model loading?): {body}")
        if status != 200:
            raise RuntimeError(f"llama-server HTTP {status}: {body}")
        return body


class D1EvidenceVerifier(EvidenceVerifier):
    """closed 2-class evidence decision. prediction = 모델의 choice (threshold 없음)."""

    def __init__(self, client=None, *, name="d1-2b-q8_0", allowed=TWO_CLASS, max_edge=768):
        self.client = client or D1ServerClient()
        self.name, self.allowed, self.max_edge = name, allowed, max_edge
        self.last_decision = None
        self.last_body = None

    def request_payload(self, step, image_url):
        return {"state": build_state(step), "images": [image_url], "questions": build_questions(self.allowed)}

    def assess(self, step, sample):
        self.last_decision = self.last_body = None
        image_url, _ = prepare_image(sample.image, self.max_edge)
        body = self.client.systemone(self.request_payload(step, image_url))
        self.last_body = body
        choice, conf, probs = parse_decision(body, self.allowed)
        self.last_decision = decision_record(choice, conf, probs)
        return EvidenceResult(choice, evidence=json.dumps(self.last_decision, ensure_ascii=False))
