"""Stage B — 구조화. 관찰(Stage A) → v2 Procedure 초안 (Step = 수행자가 바로 할 수 있는 행동 1개).

  draft = LLMStructurer(client).structure(observations, transcript, meta)    # LLM: 문구·criteria·verification 유형
  draft = RuleStructurer().structure(observations, transcript, meta)         # LLM 없이 (발화 절 단위 + wait 관찰)
  proc  = to_procedure(draft, observations, meta)                           # 코드가 시각·sampling·timeout을 채운다

원칙 (v1·v2에서 배운 것)
- LLM은 '말'만 만든다. 시각(evidence)·sampling·timeout·검증 가능 여부의 숫자는 코드가 관찰에서 계산한다.
- complete criteria = 행동이 아니라 결과 상태 (v1 Step 3·8 실패). temporal Step은 '2초 이상 유지' 같은 시간 조건.
- 모델이 제안한 mistake는 origin=proposed (전수자 검토 필수). 영상에 없는 Step을 만들지 않는다.
"""

import re

from ..llm import complete_json
from ..procedure import BANNED_CRITERIA_WORDS

VTYPES = ("static_state", "spatial_relation", "temporal_state", "procedural_action", "non_visual")
STEP_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "equipment": {"type": "string", "description": "장비 이름 (한국어)"},
        "equipment_en": {"type": "string", "description": "장비의 짧은 영어 이름 (물체 검출용, 예: coffee machine)"},
        "steps": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "instruction": {"type": "string"},
                "target": {"type": "string"}, "target_en": {"type": "string"}, "where": {"type": "string"},
                "complete": {"type": "array", "items": {"type": "string"}},
                "in_progress": {"type": "array", "items": {"type": "string"}},
                "mistakes": {"type": "array", "items": {"type": "object", "properties": {
                    "description": {"type": "string"}, "correction": {"type": "string"},
                    "severity": {"type": "string", "enum": ["critical", "minor"]}},
                    "required": ["description", "correction", "severity"]}},
                "verification_type": {"type": "string", "enum": list(VTYPES)},
                "temporal_type": {"type": "string", "enum": ["instant", "durative", "wait"]},
                "observation_ids": {"type": "array", "items": {"type": "integer"}},
                "source_speech": {"type": "string"},
                "tip": {"type": "string"},
            },
            "required": ["instruction", "target", "target_en", "where", "complete", "in_progress", "mistakes",
                         "verification_type", "temporal_type", "observation_ids", "source_speech", "tip"]}},
    },
    "required": ["title", "equipment", "equipment_en", "steps"],
}

STRUCTURE_PROMPT = """너는 인수인계 매뉴얼 작성자다. 아래는 전수자 시연 영상의 관찰 기록이다 (시각은 초).
{obs}

관찰을 수행자용 Step 목록으로 만든다. 규칙:
1. Step 하나 = 수행자가 읽고 바로 할 수 있는 행동 하나. 독립된 행동은 나눈다 (열기+넣기, 닫기+잠그기, 누르기+기다리기).
2. 기다리는 구간(예열, 추출 등 말 없이 화면만 변하는 관찰)도 독립 Step으로 만든다 (temporal_type=wait, verification_type=temporal_state).
3. complete: 그 Step을 끝낸 뒤 카메라로 보이는 '결과 상태' 한 문장. 행동("누른다", "돌리는 중")을 쓰지 않는다.
   정지 상태 Step에는 시간 조건을 붙이지 않는다 (형식: "<대상>이 <위치/방향>으로 <열려·닫혀·꽂혀> 있다").
   시간 상태(temporal_state) Step에만 "…이 2초 이상 계속된다"처럼 시간 조건을 쓴다.
   지시문이 만드는 변화 **하나만** 쓴다. 다른 물체의 위치·부수 상황("~하며 이어폰이 보인다")을 덧붙이지 않는다.
   '화면 왼쪽/오른쪽/위' 같은 촬영 시점 표현을 쓰지 않는다 (수행자는 다른 방향에서 비춘다). 회전·방향은 부품 기준(열림·잠금 위치, 표시 쪽)으로 쓴다.
4. in_progress: 진행 중인 모습. mistakes: 흔히 생길 실수와 짧은 교정 문구 (없으면 빈 배열). 추측으로 위험한 지시를 만들지 않는다.
5. verification_type: 정지 상태=static_state, 위치 관계=spatial_relation, 시간 변화=temporal_state,
   순간 행동(결과가 남지 않음)=procedural_action, 카메라로 볼 수 없음=non_visual.
6. observation_ids: 근거 관찰 id. source_speech: 근거 발화 원문 그대로 (없으면 빈 문자열). 관찰에 없는 Step을 만들지 않는다.
7. target_en/equipment_en은 물체 검출기에 넣을 짧은 영어 명사구.
JSON만 출력한다."""


def format_observations(observations):
    lines = []
    for o in observations:
        g = lambda k: o.get(k) or "-"  # noqa: E731
        lines.append(f"[id {o['id']}] {o['t_start']:.1f}-{o['t_end']:.1f}s ({o['kind']}) 발화: \"{g('speech')}\" | "
                     f"대상: {g('target')} | 행동: {g('action')} | 전: {g('before')} | "
                     f"후: {g('after')} | 시간변화: {g('temporal_change')} | 화면확인: {o.get('visible')}")
    return "\n".join(lines)


class LLMStructurer:
    name = "llm"

    def __init__(self, client):
        self.client = client

    def structure(self, observations, transcript=None, meta=None):
        d = complete_json(self.client, STRUCTURE_PROMPT.format(obs=format_observations(observations)), STEP_SCHEMA,
                          max_tokens=8192)
        d["structurer"] = getattr(self.client, "name", "llm")
        return d


_CLAUSE = re.compile(r"(?<=주고)\s+|(?<=고)\s+(?=[가-힣])|(?<=후에)\s+|(?<=니다\.)\s*|(?<=[.!?])\s+")
_FILLER = ("사용 설명", "설명입니다", "설명하겠습니다", "안녕하세요", "소개합니다", "시작하겠습니다")   # 인사·소개 문장 (장비 이름은 넣지 않는다)


class RuleStructurer:
    """LLM 없는 fallback. 발화 문장을 연결어미(…주고, …후에) 기준 절로 쪼개 Step으로, 화면 변화가 있는 wait 관찰을 대기 Step으로.
    criteria는 관찰의 after를 그대로 쓴다 (없으면 검토 필요). 품질은 LLM보다 낮다 — 전수자 검토가 필수다."""

    name = "rule"

    def structure(self, observations, transcript=None, meta=None):
        steps = []
        for o in observations:
            if o["kind"] == "wait":
                if not (o.get("temporal_change") or o.get("after")):
                    continue
                prev = steps[-1] if steps else None
                if prev and prev["temporal_type"] == "wait" and prev["target"] == o["target"]:   # 연속 대기 관찰은 한 Step
                    prev["observation_ids"].append(o["id"])
                    prev["complete"] = [o["after"]] if o["after"] else prev["complete"]
                    continue
                steps.append({"instruction": f"{o['target'] or '화면'} 상태가 바뀔 때까지 기다린다.", "target": o["target"],
                              "target_en": o.get("target_en", ""), "where": "", "complete": [o["after"]] if o["after"] else [],
                              "in_progress": [o["temporal_change"]] if o.get("temporal_change") else [], "mistakes": [],
                              "verification_type": "temporal_state", "temporal_type": "wait", "observation_ids": [o["id"]],
                              "source_speech": "", "tip": ""})
                continue
            clauses = [c.strip() for c in _CLAUSE.split(o["speech"]) if c and c.strip()]
            clauses = [c for c in clauses if not any(f in c for f in _FILLER)]
            for c in clauses:
                steps.append({"instruction": _imperative(c), "target": o["target"], "target_en": o.get("target_en", ""),
                              "where": "", "complete": [o["after"]] if (o["after"] and o["visible"]) else [],
                              "in_progress": [], "mistakes": [],
                              "verification_type": "static_state" if o["visible"] else "non_visual",
                              "temporal_type": "instant", "observation_ids": [o["id"]], "source_speech": c, "tip": ""})
        return {"title": (meta or {}).get("title") or "작업 절차", "equipment": (meta or {}).get("equipment", ""),
                "equipment_en": (meta or {}).get("equipment_en", ""), "steps": steps, "structurer": "rule"}


def _imperative(c):
    c = c.strip().rstrip(".")
    for a, b in (("주고", "준다"), ("줍니다", "준다"), ("후에", ""), ("합니다", "한다"), ("주면 완성입니다", "준다")):
        if c.endswith(a):
            c = c[: -len(a)] + b
    return c.strip() + "."


CONJ = {"그리고", "그다음", "그다음에", "그러면", "그럼", "이제", "먼저", "다음으로"}
_END = re.compile(r"(주고|주시고|하고|후에|다음에|니다\.?|세요\.?|요\.?|다\.?|[.!?])$")


def clauses(text):
    """한국어 지시 발화 → 절. 연결 어미(…주고/…후에/…니다.)에서 자른다. '~고 있'(진행형)·'그리고'(접속사)에서는 자르지 않는다."""
    words, out, cur = text.split(), [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if w in CONJ:
            continue
        if _END.search(w) and not (w.endswith("고") and nxt.startswith(("있", "계"))):
            out.append(" ".join(cur))
            cur = []
    if cur:
        out.append(" ".join(cur))
    return out


def _complete_clause(c):
    w = c.split()[-1] if c.split() else ""
    return bool(_END.search(w)) or w.endswith(("서", "면", "고"))


def skeleton(observations):
    """Step 골격 = 발화 절(지시 단위) + 무발화 대기 구간. 순서는 영상 시간. LLM은 이 골격을 늘리거나 줄이지 못한다.
    STT 문장 경계에서 끊긴 미완성 절(조사로 끝남: '여기 보이시는 불빛이')은 다음 절과 합친다."""
    items, pending = [], None
    for o in observations:
        if o["kind"] == "wait":
            items.append({"kind": "wait", "observation_id": o["id"], "observation_ids": [o["id"]], "text": "", "t": [o["t_start"], o["t_end"]],
                          "activity_rel": o.get("activity_rel")})
            continue
        for c in clauses(o["speech"]):
            if pending:
                c, oids, t0 = pending["text"] + " " + c, pending["observation_ids"] + [o["id"]], pending["t"][0]
                pending = None
            else:
                oids, t0 = [o["id"]], o["t_start"]
            if any(f in c for f in _FILLER) or c.strip() in CONJ:
                continue
            it = {"kind": "clause", "observation_id": oids[0], "observation_ids": sorted(set(oids)), "text": c, "t": [t0, o["t_end"]]}
            if not _complete_clause(c):
                pending = it
                continue
            items.append(it)
    if pending:
        items.append(pending)
    for k, it in enumerate(items):
        it["k"] = k
    return items


ANCHORED_ITEM = {
    "type": "object",
    "properties": {
        "k": {"type": "integer"},
        "skip": {"type": "boolean", "description": "해설·인사처럼 수행자가 할 행동이 아니면 true (대기 구간은 앞 Step의 대기와 같으면 true)"},
        "skip_reason": {"type": "string"},
        **{k: v for k, v in STEP_SCHEMA["properties"]["steps"]["items"]["properties"].items()
           if k not in ("observation_ids", "source_speech")},
    },
    "required": ["k", "skip", "skip_reason", "instruction", "target", "target_en", "where", "complete", "in_progress",
                 "mistakes", "verification_type", "temporal_type", "tip"],
}
ANCHORED_SCHEMA = {"type": "object", "properties": {
    "title": {"type": "string"}, "equipment": {"type": "string"}, "equipment_en": {"type": "string"},
    "items": {"type": "array", "items": ANCHORED_ITEM}}, "required": ["title", "equipment", "equipment_en", "items"]}

ANCHORED_PROMPT = """너는 인수인계 매뉴얼 작성자다. 전수자가 장비 사용법을 말하며 시연한 영상이다.
아래 '골격'은 확정된 Step 목록이다 (전수자 발화의 지시 절 + 대기 구간). 항목마다 정확히 하나의 결과를 k 순서대로 낸다. Step을 추가·삭제하지 않는다 (skip=false).

골격:
{items}

영상 관찰 (화면에서 실제로 보인 것):
{obs}

규칙
1. 각 절(clause)은 그 절이 말한 행동 하나의 Step이다. instruction은 그 절의 행동을 수행자에게 시키는 문장으로 쓴다.
   절에 없는 행동을 만들지 않는다 (관찰에 다른 행동이 보여도 절의 행동만 쓴다).
2. 대기 항목: 무엇이 바뀔 때까지 기다리는지 관찰(해당 시간대의 전/후·시간변화)을 보고 instruction을 쓴다 (예: "커피 추출이 끝날 때까지 기다린다").
   complete는 기다림이 끝난 상태 + "2초 이상 계속된다" (형식: "<변화하던 것>이 2초 이상 <멈춰·꺼져> 있다").
3. complete: 그 Step을 끝낸 뒤 카메라에 남는 결과 상태 한 문장. '전수자가 말한 결과'가 있으면 그것을 가장 우선한다
   (예: "녹색 불이 들어온다", "받침대가 손잡이와 함께 부착되어 있다"). **어디에 무엇이 어떤 상태인지** 기준 물체와 함께 쓴다
   (형식: "<대상>이 <기준 부품>의 <위치>에 <상태>" — 대상·부품·위치는 반드시 이 영상의 발화·관찰에 나온 것만 쓴다. 예시 단어를 쓰지 않는다).
   관찰의 '후' 상태를 근거로 한다. 행동·손을 쓰지 않는다.
   지시문이 만드는 변화 **하나만** 쓴다 (부수 상황·다른 물체 덧붙이기 금지). '화면 왼쪽/오른쪽' 같은 촬영 시점 표현 금지 —
   수행자는 다른 방향에서 비춘다. 방향은 부품 기준(열림·잠금 위치)으로 쓴다.
   버튼을 누르는 동안만 유지되는 기능(누르고 있으면 냉풍)이나 소리처럼 결과가 화면에 남지 않으면 verification_type=procedural_action.
   정지 상태에는 시간 조건을 붙이지 않는다. 대기 Step에만 "…이 2초 이상 계속된다". 회전은 화면 기준 위치로.
4. verification_type: 정지 상태=static_state, 위치 관계=spatial_relation, 시간 변화=temporal_state,
   순간 행동(결과가 남지 않음)=procedural_action, 카메라로 볼 수 없음=non_visual.
5. target_en / equipment_en: 물체 검출기에 넣을 짧은 영어 명사 (예: cup, lever, cable, button, earbuds case, printer, hair dryer).
   대기 Step의 target_en은 변화가 보이는 물체 (예: 흐름이면 그것을 받는 그릇 cup).
6. mistakes: 흔한 실수와 짧은 교정. 확실하지 않으면 빈 배열.
JSON만 출력한다."""


ACTION_RE = re.compile(r"(주|세요|십시오|하고|하면|합니다|해요|넣|돌|누르|눌러|닫|열|놓|올려|버려|기다|빼|꽂|끼|당기|밀|켜|끄|채우|붓|따르)")  # v2 (네스프레소 과적합, E11) — 호환용
WAIT_RE = re.compile(r"기다리|기다려|될 때까지|멈출 때까지|끝날 때까지")

# ---- 발화 절 역할 분류 (E11: 다이슨·버즈·프린터에서 ACTION_RE가 설명 문장을 Step으로, '내려줍니다'를 해설로 분류) ----
# action  : 수행자가 할 행동 ("손잡이를 내려줍니다", "레버를 올리면 전원이 켜진 상태입니다", "링을 부착시킬 수가 있습니다")
# result  : 앞 행동의 결과·확인 ("잘 꽂히게 되면 녹색 불이 들어오게 됩니다") → 앞 Step의 '전수자가 말한 결과' = 완료 기준 근거
# info    : 부품·조건·상태 설명 ("구멍 2개가 있습니다", "빨간색이면 충전이 필요하다는 표시") → Q&A 지식
# intro   : 인사·제목 → 버림
ACT_STEM = ("넣", "꽂", "끼우", "끼워", "돌리", "돌려", "누르", "눌러", "누른", "닫", "열어", "열고", "열면", "올리", "올려", "내리",
            "내려", "놓", "빼", "뽑", "당기", "당겨", "밀어", "켜", "끄", "꺼", "채우", "채워", "붓", "부어", "따르", "따라", "버리",
            "버려", "기다리", "기다려", "붙이", "붙여", "부착", "떼", "분리", "연결", "장착", "조립", "설치", "교체", "맞춰", "맞추",
            "담", "꺼내", "잡", "뒤집", "펴", "접", "감아", "풀", "조이", "조여", "바꾸", "바꿔", "터치", "선택", "시작", "조절", "작동",
            "비우", "비워", "씻", "닦", "흔들", "세워", "세우", "충전")
_STEM_RE = "(" + "|".join(sorted(ACT_STEM, key=len, reverse=True)) + ")"
INTRO_RE = re.compile(r"(방법입니다|사용\s?방법|사용법|안녕하세요|소개합니다|설명하겠습니다|시작하겠습니다|알려\s?드리겠습니다)")
PASSIVE_RE = re.compile(r"\S*(꽂히|꽂아진|꽂아지|꽂지지|열리|닫히|켜진|켜지|꺼진|꺼지|붙은|부착이|되면|된|돼)\S*")
NEG_RE = re.compile(r"(지 않|지 못|않았|않을|않습|안 들어|안 되|않으면)")
EXIST_RE = re.compile(r"\S*(이|가|게|들이)\s+(있습니다|있고요|있죠|있어요|있는데요?|있고)\.?$")
CONFIRM_RE = re.compile(r"(확인하실 수|확인할 수|보실 수|알 수 있)")
RESULT_RE = re.compile(r"(게 됩니다|게 되면|들어옵니다|들어오게|나옵니다|완료가? ?됩니다|완료됩니다|됩니다\.?$|켜집니다|꺼집니다|상태가 됩니다)")
OBJ_ACT_RE = re.compile(r"[을를](\s+\S+){0,5}?\s*\S*" + _STEM_RE)
BENEFACTIVE_RE = re.compile(r"(줍니다|주고|주세요|주시고|주면|줘요|주십시오|주시면|하세요|하십시오)\.?$")
COND_ACT_RE = re.compile(_STEM_RE + r"\S*(으면|면서|면|기만 하면|고 나서)(\s|$)|" + _STEM_RE + r"\S*(고|서)\.?$")
CONNECTIVE_ONLY = re.compile(r"^(그\s?이후에?|이후에?|그다음에?|그리고|그러면|그럼|이제|먼저|다음으로|그\s?후에?)\.?$")


def clause_role(text):
    """규칙 역할 분류 (LLM 없음). LLM 분류기가 없거나 빠뜨린 절의 기본값이다."""
    t = text.strip()
    if not t or CONNECTIVE_ONLY.match(t) or (INTRO_RE.search(t) and not OBJ_ACT_RE.search(t)):
        return "intro"
    if WAIT_RE.search(t):
        return "action"
    if (EXIST_RE.search(t) and not re.search(r"수가?\s+있(습니다|어요|고)\.?$", t)) or NEG_RE.search(t):
        return "info"
    if CONFIRM_RE.search(t):
        return "result"
    active = PASSIVE_RE.sub(" ", t)
    if OBJ_ACT_RE.search(active) or COND_ACT_RE.search(active) or (BENEFACTIVE_RE.search(t) and re.search(_STEM_RE, active)):
        return "action"
    if RESULT_RE.search(t):
        return "result"
    return "info"


ROLE_SCHEMA = {"type": "object", "properties": {"roles": {"type": "array", "items": {"type": "object", "properties": {
    "k": {"type": "integer"}, "role": {"type": "string", "enum": ["action", "result", "info", "intro"]}},
    "required": ["k", "role"]}}}, "required": ["roles"]}

ROLE_PROMPT = """전수자가 장비 사용법을 말로 설명하며 시연한 영상의 발화를 절 단위로 나눈 것이다. 각 절의 역할을 하나로 분류한다.

- action : 듣는 사람(수행자)이 직접 해야 하는 행동을 말한다. 명령·안내 어미(~주세요, ~합니다, ~해 주고, ~하시면 됩니다)뿐 아니라
           "~을 올리면 켜진 상태입니다", "~을 부착시킬 수 있습니다"처럼 행동 방법을 알려 주는 절도 action이다. 기다리라는 절도 action.
- result : 바로 앞 행동을 한 뒤에 보이는 결과·확인 방법이다 ("잘 꽂히면 녹색 불이 들어옵니다", "~된 것을 확인할 수 있습니다").
- info   : 부품의 위치·이름·의미, 조건, 주의, 상태 설명이다 ("뒤쪽에 구멍이 2개 있습니다", "빨간색이면 충전이 필요하다는 뜻입니다",
           "~하면 안 됩니다"). 행동 동사가 들어 있어도 수행자가 할 일을 시키지 않으면 info.
- intro  : 제목·인사·준비물 소개, 또는 의미 없는 연결어("그 이후에").

절:
{items}

모든 k에 대해 하나씩 JSON으로만 답한다."""


class ClauseRoleLabeler:
    """절 역할을 LLM이 분류한다 (E11: 동사 목록 규칙은 다른 장비 문장에서 recall 0.69로 일반화 실패).
    Step 목록을 만드는 것은 여전히 코드(plan_steps)다. LLM이 빠뜨린 절은 규칙(clause_role)으로 채운다."""

    def __init__(self, client):
        self.client = client

    def label(self, texts):
        if not texts:
            return []
        lines = "\n".join(f"[k {i}] {t}" for i, t in enumerate(texts))
        d = complete_json(self.client, ROLE_PROMPT.format(items=lines), ROLE_SCHEMA, max_tokens=2048)
        got = {r["k"]: r["role"] for r in d.get("roles", []) if isinstance(r.get("k"), int) and r.get("role") in
               ("action", "result", "info", "intro")}
        return [strong_action_override(t, got.get(i) or clause_role(t)) for i, t in enumerate(texts)]


def strong_action_override(text, role):
    """'목적어 + 행동 동사'(레버를 … 돌려)가 있고 부정·존재·확인 표현이 없으면 action (E11: LLM이 '추출이 끝나면 레버를 다시
    오른쪽으로 돌려서'를 조건절로 보고 result로 분류 → 실제 Step이 대기 Step에 흡수됨)."""
    if role == "action":
        return role
    if NEG_RE.search(text) or CONFIRM_RE.search(text) or (EXIST_RE.search(text) and not re.search(r"수가?\s+있(습니다|어요|고)\.?$", text)):
        return role
    return "action" if OBJ_ACT_RE.search(PASSIVE_RE.sub(" ", text)) else role


DEMO_RE = re.compile(r"(시연|보여\s?준다|보여\s?주며|보여주고|설명한다|설명하며|가리키|소개한다|화면에 가까이|카메라에)")   # 전수자 묘사 (E11 다이슨)


WAIT_MAX_ACTIVITY = 0.65     # 무발화 구간 상대 활동량이 이 값 이상이면 '대기'가 아니라 앞 행동이 말없이 이어지는 것 (E11)


def plan_steps(items, roles=None):
    """골격 → Step 계획 (코드 규칙, LLM이 바꾸지 못함).
    - 절 역할(clause_role 또는 LLM 분류): action만 Step. result는 앞 Step의 '전수자가 말한 결과'(완료 기준 근거)로 붙이고,
      info·intro는 Step이 아니다 (info는 Q&A 지식으로 남는다).
    - '기다리' 절은 대기 Step이고, 바로 뒤 무발화 구간 관찰을 근거로 붙인다 (그 구간은 따로 Step을 만들지 않는다).
    - 다른 무발화 구간: 화면 활동이 크면(상대 ≥ 0.65) 앞 행동이 말없이 이어지는 것 → 앞 Step에 합친다.
      작으면 대기 Step. 연속 무발화 구간은 하나로 합친다."""
    roles = roles or {}
    plan, skipped = [], []
    for it in items:
        if it["kind"] == "wait":
            prev = plan[-1] if plan else None
            act = it.get("activity_rel")
            if prev and prev["role"] == "wait":            # '기다려' 절 뒤의 무발화 구간, 또는 연속 대기
                prev["observation_ids"] += it["observation_ids"]
                prev["t"][1] = it["t"][1]
                skipped.append({"k": it["k"], "text": "", "reason": f"앞 대기 Step(k {prev['k']})에 합침"})
                continue
            if act is not None and act >= WAIT_MAX_ACTIVITY:
                if prev:
                    prev["observation_ids"] += it["observation_ids"]
                    prev["t"][1] = it["t"][1]
                    skipped.append({"k": it["k"], "text": "", "reason": f"화면 활동 큼({act}) → 앞 행동 Step(k {prev['k']})이 말없이 이어짐"})
                else:
                    skipped.append({"k": it["k"], "text": "", "reason": f"화면 활동 큼({act}), 앞 행동 없음 → 준비 구간"})
                continue
            plan.append({"k": it["k"], "role": "wait", "text": "", "observation_ids": list(it["observation_ids"]), "t": list(it["t"]),
                         "spoken_wait": False, "spoken_results": []})
            continue
        role = roles.get(it["k"]) or clause_role(it["text"])
        it["role"] = role
        if role == "result" and NEG_RE.search(it["text"]):
            # 부정형 결과("꽂지 않았기 때문에 작동하지 않습니다")는 완료 상태가 아니라 조건 설명 → 지식으로만 (E11 다이슨)
            skipped.append({"k": it["k"], "text": it["text"], "reason": "부정형 결과 = 조건 설명 → Q&A 지식"})
            continue
        if role == "result":
            prev = plan[-1] if plan else None
            if prev is not None:
                prev["spoken_results"].append(it["text"])
                prev["observation_ids"] = sorted(set(prev["observation_ids"]) | set(it["observation_ids"]))
                skipped.append({"k": it["k"], "text": it["text"], "reason": f"결과 설명 → 앞 Step(k {prev['k']})의 완료 기준 근거"})
            else:
                skipped.append({"k": it["k"], "text": it["text"], "reason": "결과 설명 (앞 행동 없음) → Q&A 지식"})
            continue
        if role != "action":
            skipped.append({"k": it["k"], "text": it["text"],
                            "reason": "소개·인사" if role == "intro" else "설명 (행동 지시 없음) → Q&A 지식으로만 사용"})
            continue
        kind = "wait" if WAIT_RE.search(it["text"]) else "action"
        plan.append({"k": it["k"], "role": kind, "text": it["text"], "observation_ids": list(it["observation_ids"]),
                     "t": list(it["t"]), "spoken_wait": kind == "wait", "spoken_results": []})
    return plan, skipped


class AnchoredStructurer:
    """발화 절 = Step 골격 (server 정확도 보강). Step 목록·순서·대기 여부는 코드가 정하고, LLM은 각 Step의 문장만 쓴다.
    E2에서 LLM 자유 분할은 Step 누락(캡슐 버리기)·지어낸 Step(가리킴→누름)을, E2'에서는 대기 판단 오류를 냈다."""

    name = "anchored_llm"

    def __init__(self, client):
        self.client = client

    def structure(self, observations, transcript=None, meta=None):
        items = skeleton(observations)
        clause_items = [it for it in items if it["kind"] == "clause"]
        role_source = "llm"
        try:
            labels = ClauseRoleLabeler(self.client).label([it["text"] for it in clause_items])
        except Exception:   # noqa: BLE001 — 분류 실패해도 Step을 잃지 않는다 (규칙으로)
            labels, role_source = [clause_role(it["text"]) for it in clause_items], "rule_fallback"
        roles = {it["k"]: r for it, r in zip(clause_items, labels)}
        plan, skipped = plan_steps(items, roles)
        lines = "\n".join(
            f"[k {i}] ({'대기' if p['role'] == 'wait' else '행동'} {p['t'][0]:.1f}-{p['t'][1]:.1f}s) "
            f"{p['text'] or '(발화 없음: 말없이 화면이 바뀌는 구간)'}"
            + (f"  ⟶ 전수자가 말한 결과: {' / '.join(p['spoken_results'])}" if p.get("spoken_results") else "")
            for i, p in enumerate(plan))
        d = complete_json(self.client, ANCHORED_PROMPT.format(items=lines, obs=format_observations(observations)),
                          ANCHORED_SCHEMA, max_tokens=8192)
        by_k = {}
        for x in d.get("items", []):
            if isinstance(x.get("k"), int) and 0 <= x["k"] < len(plan) and x["k"] not in by_k:
                by_k[x["k"]] = x
        steps, missing = [], []
        for i, p in enumerate(plan):
            x = by_k.get(i)
            if x is None:                         # LLM이 빠뜨린 Step → 규칙으로 채워 Step을 잃지 않는다 (검토 필요)
                missing.append(i)
                x = {"instruction": _imperative(p["text"]) if p["text"] else "화면의 변화가 끝날 때까지 기다린다.",
                     "target": "", "target_en": "", "where": "", "complete": [], "in_progress": [], "mistakes": [],
                     "verification_type": "temporal_state" if p["role"] == "wait" else "static_state",
                     "temporal_type": "wait" if p["role"] == "wait" else "instant", "tip": ""}
            x = {k: v for k, v in x.items() if k not in ("k", "skip", "skip_reason")}
            x["complete"] = [re.sub(r"^\s*(전수자가 말한 결과|완료 기준|결과)\s*[:：]\s*", "", c).strip() for c in (x.get("complete") or [])]
            if p["text"] and DEMO_RE.search(x.get("instruction", "")):   # 수행자 지시가 아니라 전수자 시연 묘사 → 발화 기반 명령문
                x["instruction_ai"], x["instruction"] = x.get("instruction", ""), _imperative(p["text"])
            if p["role"] == "wait":                # 대기 여부는 코드가 정한다
                x["verification_type"], x["temporal_type"] = "temporal_state", "wait"
            elif x.get("verification_type") == "temporal_state":
                x["verification_type"], x["temporal_type"] = "static_state", "instant"
            steps.append({**x, "observation_ids": list(p["observation_ids"]), "source_speech": p["text"],
                          "spoken_results": list(p.get("spoken_results") or [])})
        return {"title": d.get("title") or (meta or {}).get("title", ""), "equipment": d.get("equipment", ""),
                "equipment_en": d.get("equipment_en", ""), "steps": steps, "structurer": f"anchored:{getattr(self.client, 'name', 'llm')}",
                "skeleton": items, "plan": plan, "skipped": skipped, "llm_missing": missing, "role_source": role_source}


SAMPLING = {
    "static_state": {"mode": "periodic", "hz": 1.0},
    "spatial_relation": {"mode": "periodic", "hz": 1.0},
    "temporal_state": {"mode": "window", "hz": 1.0, "window_sec": 3.0, "fps": 4.0},
    "procedural_action": {"mode": "window", "hz": 1.0, "window_sec": 2.0, "fps": 4.0},
    "non_visual": {"mode": "none"},
}


def to_procedure(draft, observations, meta):
    """LLM/규칙 초안 → v2 Procedure dict. 시각·sampling·timeout·references 자리는 코드가 채운다."""
    by_id = {o["id"]: o for o in observations}
    steps, problems = [], []
    for i, s in enumerate(draft["steps"]):
        sid = f"s{i + 1:02d}"
        obs = [by_id[k] for k in s.get("observation_ids", []) if k in by_id]
        if not obs:
            problems.append(f"{sid}: 근거 관찰 id가 없거나 잘못됨 {s.get('observation_ids')}")
        vt = s.get("verification_type") if s.get("verification_type") in VTYPES else "static_state"
        if obs and all(o.get("kind") == "wait" for o in obs) and vt != "non_visual":
            vt = "temporal_state"          # 말 없이 화면만 바뀌는 구간이 근거면 시간 상태 (LLM 분류보다 관찰 구조를 믿는다)
        complete = [c for c in s.get("complete", []) if c.strip()]
        if vt != "non_visual" and not complete:
            vt = "non_visual"                                  # 결과 상태가 없으면 카메라로 확인하지 않는다
            problems.append(f"{sid}: complete criteria 없음 → non_visual(사용자 확인)로 둠")
        for w in BANNED_CRITERIA_WORDS:
            complete = [c.replace(w, "회전") if w in c else c for c in complete]
        tt = s.get("temporal_type") if s.get("temporal_type") in ("instant", "durative", "wait") else "instant"
        if vt == "temporal_state" and tt == "instant":
            tt = "wait"
        t0 = min((o["t_start"] for o in obs), default=0.0)
        t1 = max((o["t_end"] for o in obs), default=0.0)
        steps.append({
            "step_id": sid, "order": i + 1, "instruction": s["instruction"].strip(),
            "visual_target": {"name": s.get("target", ""), "where": s.get("where", ""), "name_en": s.get("target_en", "")},
            "criteria": {"complete": complete, "in_progress": [c for c in s.get("in_progress", []) if c.strip()],
                         "mistakes": [{"id": f"{sid}_m{j + 1}", "description": m["description"], "correction": m["correction"],
                                       "severity": m.get("severity", "minor") if m.get("severity") in ("critical", "minor") else "minor",
                                       "origin": "proposed"} for j, m in enumerate(s.get("mistakes", []))]},
            "verification": {"type": vt, "temporal_type": tt, "visually_verifiable": vt != "non_visual",
                             "sampling": dict(SAMPLING[vt]), "confirmations_required": 2,
                             "timeout_ms": 1500 if SAMPLING[vt]["mode"] == "window" else 1000,
                             "fast_verifier": None, "deep_verifier": None},
            "references": [],
            "evidence": {"timestamps": sorted({o["action_t"] for o in obs}), "observation_range": [t0, t1],
                         "observation_ids": [o["id"] for o in obs],
                         "source_speech": "" if s.get("source_speech", "").strip() in ("-", "없음", "(발화 없음)") else s.get("source_speech", ""),
                         "observed_after": [o["after"] for o in obs if o.get("after")], "tip": s.get("tip", ""),
                         "spoken_results": list(s.get("spoken_results") or [])},
            "review": {"status": "ai_draft"},
        })
    proc = {"procedure_id": meta["skill_id"], "version": "0.1.0-draft", "title": draft.get("title") or meta.get("title", ""),
            "status": "draft",
            "source": {"video": meta.get("video_ref"), "video_duration_sec": meta.get("duration"),
                       "equipment": draft.get("equipment") or meta.get("equipment", ""),
                       "equipment_en": draft.get("equipment_en") or meta.get("equipment_en", ""),
                       "pipeline": meta.get("pipeline", {}), "conversion": "AI 초안 (전수자 검토 전)"},
            "steps": steps}
    return proc, problems
