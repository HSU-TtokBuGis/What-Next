"""두 번째 의견 VLM (두 모델 합의, E15) — criteria_choice에서 d1이 확신하지 못했지만 1순위가 '완료'일 때만 묻는다.

E15 (네스프레소 iPhone 104장, 독립): d1-2B 단독 coverage 20/48·FC 0, LFM3-VL-2B 단독 39/48·FC 3,
합의(LFM3 완료 & d1 1순위 완료) 39/48·FC 1 — 남은 FC 1장은 기준에 '추출구 아래'가 빠진 사진(컵이 받침대 옆쪽).
실패·시간 초과는 '의견 없음' (판정을 바꾸지 않는다). 기본 꺼짐: 서버 --second-opinion lfm3.
"""

from ..llm import complete_json

SCHEMA = {"type": "object", "properties": {"state": {"type": "string", "enum": ["complete", "not_complete", "unsure"]},
                                           "confidence": {"type": "number"}}, "required": ["state", "confidence"]}
PROMPT = """작업 지시: {instruction}
완료 기준: {criteria}

사진은 수행자의 휴대폰 카메라 화면이다. 지금 이 사진에서 완료 기준이 이미 충족된 상태인가?
- 기준의 모든 조건이 사진에서 분명히 보일 때만 complete.
- 작업 전이거나 조건 중 하나라도 보이지 않으면 not_complete. 판단할 수 없으면 unsure.
confidence는 그 판단의 확신(0~1). JSON만: {{"state": "...", "confidence": 0.0}}"""


class SecondOpinionVLM:
    def __init__(self, client, *, min_conf=0.8, name="lfm3-vl-2b"):
        self.client, self.min_conf, self.name = client, min_conf, name

    def judge(self, image, step):
        try:
            d = complete_json(self.client, PROMPT.format(instruction=step.instruction, criteria=" / ".join(step.criteria.complete)),
                              SCHEMA, images=[image], max_tokens=60, retries=0)
            return {"model": self.name, "state": d.get("state"), "confidence": float(d.get("confidence") or 0)}
        except Exception as e:  # noqa: BLE001 — 두 번째 의견이 없으면 d1 판정 그대로
            return {"model": self.name, "state": "error", "confidence": 0.0, "error": f"{type(e).__name__}: {e}"[:120]}
