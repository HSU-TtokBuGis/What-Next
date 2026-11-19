"""Stage D2 — 완료 기준을 '전수자가 실제로 끝낸 화면'으로 정제 (말하지 않은 조건 채우기).

E7: 전수자는 "컵을 받침대 위에 올려놔 주고"라고만 말했고, AI 초안 기준도 "받침대 위"였다 → 컵이 옆으로 벗어나도 COMPLETE.
그런데 전수자가 실제로 놓은 화면에는 "추출구 바로 아래"가 보인다. 기준은 말이 아니라 **행동의 결과**에서 와야 한다.

  입력: Step 지시문·발화, 초안 기준, 시작 전 장면(before), 손 없는 완료 장면(complete)  (Stage D가 고른 frame)
  출력: 한 문장 완료 기준 — 고정 부품 기준 위치 관계 + 결과 상태. 발화의 행동 의미는 바꾸지 않는다.
  검증: 정제 결과가 발화 핵심어를 잃거나 행동 묘사(손·누른다)면 초안을 유지한다.
"""

import re

from ..llm import complete_json

SCHEMA = {"type": "object", "properties": {
    "complete": {"type": "string"},
    "landmarks": {"type": "array", "items": {"type": "string"}},
    "changed": {"type": "boolean"}}, "required": ["complete", "landmarks", "changed"]}

PROMPT = """사진 2장은 같은 장비의 작업 전(첫 번째)과 작업 직후(두 번째) 장면이다. 전수자가 시연한 것이다.
작업 지시: {instruction}
전수자 발화: "{speech}"
초안 완료 기준: {draft}

두 번째 사진에서 이 작업의 '결과 상태'를 한 문장의 완료 기준으로 다시 쓴다.
- 작업 대상이 장비의 **움직이지 않는 부품**(예: 추출구, 받침대, 홀더, 버튼, 본체 앞면)을 기준으로 어디에 어떤 상태로 있는지 쓴다.
  전수자가 말하지 않았어도 두 번째 사진에서 분명히 보이는 위치 조건은 넣는다.
- 첫 번째 사진과 달라진 점이 기준의 핵심이다. 손·누르는 동작·작업 중 모습은 쓰지 않는다.
- 회전은 '시계/반시계' 대신 화면 기준 위치(예: 레버 손잡이가 화면 왼쪽을 향한다)로 쓴다.
- 두 번째 사진에서 확인할 수 없는 내용은 쓰지 않는다. 초안이 맞으면 그대로 두고 changed=false.
JSON만 출력한다."""

ACTION = re.compile(r"(손(?!잡이)|누르는|누른다|돌리는|넣는 중|잡고)")   # "레버 손잡이"는 부품 이름


def _keywords(text):
    return {w[:2] for w in re.sub(r"[^가-힣 ]", " ", text).split() if len(w) >= 2}


def refine_criteria(client, step, before_jpeg, complete_jpeg):
    draft = " / ".join(step["criteria"]["complete"]) or "(없음)"
    d = complete_json(client, PROMPT.format(instruction=step["instruction"], speech=step["evidence"].get("source_speech") or "-",
                                            draft=draft), SCHEMA, images=[before_jpeg, complete_jpeg], max_tokens=300)
    new = (d.get("complete") or "").strip()
    rep = {"draft": step["criteria"]["complete"], "proposed": new, "landmarks": d.get("landmarks", []), "changed": d.get("changed")}
    norm = lambda x: re.sub(r"(습니다|입니다|다)\.?$", "", re.sub(r"\s+", "", x))  # noqa: E731
    if not new or norm(new) == norm(draft):          # 모델의 changed 자기 신고는 믿지 않는다 (E2'': 바꾸고도 false)
        return step["criteria"]["complete"], {**rep, "applied": False, "why": "변경 없음"}
    if ACTION.search(new):
        return step["criteria"]["complete"], {**rep, "applied": False, "why": "행동·손 묘사"}
    target = step["visual_target"].get("name") or ""
    if target and not (_keywords(target) & _keywords(new)):
        return step["criteria"]["complete"], {**rep, "applied": False, "why": f"작업 대상 '{target}'이 빠짐"}
    return [new], {**rep, "applied": True}
