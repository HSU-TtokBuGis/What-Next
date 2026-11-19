"""전수자 분석 부가 지식 — 용어 사전(glossary)과 FAQ 초안 (6라운드).

E17 Q&A 실패 분석 (놓친 8건): 어휘 불일치('시원한 바람'↔'냉풍', '불이 안 켜지면'↔'불이 안 들어오죠')가 가장 많았다.
근거
- 도메인 어휘 기반 질의 확장 > 일반 동의어 확장 (Complementary Query Rewriting 2026, RFG 2025): 문서 어휘로 앵커링한다.
- AI Knowledge Assist (2025), 영상→FAQ 도구들: 기록에서 Q&A 후보를 만들고 **관리자가 검토**한 뒤 지식에 넣는다.

안전장치 (코드)
- 용어 사전: term은 전수자 발화·Step 문장에 **실제로 나온 말**만 허용 (모델이 지어낸 용어 제거). alias는 질의 확장에만 쓰고 답에는 쓰지 않는다.
- FAQ 초안: 답이 전수자 발화와 맞지 않으면(support < 0.6) 버린다. 초안은 근거로 쓰지 않고, 전수자가 승인한 것만 QnA로 저장한다.
"""

import re

from ..llm import complete_json

GLOSSARY_SCHEMA = {"type": "object", "properties": {"terms": {"type": "array", "items": {"type": "object", "properties": {
    "term": {"type": "string"}, "aliases": {"type": "array", "items": {"type": "string"}}}, "required": ["term", "aliases"]}}},
    "required": ["terms"]}
GLOSSARY_PROMPT = """전수자가 장비 사용법을 설명한 발화와 정리된 작업 단계다.
수행자(처음 쓰는 사람)가 질문할 때 쓸 법한 **다른 표현**을 용어별로 모은다.

발화:
{speech}

작업 단계:
{steps}

규칙
- term은 위 발화·단계에 **그대로 나온 단어**만 쓴다 (부품 이름, 기능, 표시등, 동작).
- aliases는 같은 뜻의 쉬운 말·구어·다른 이름 (예: 냉풍 → 찬바람, 차가운 바람, 시원한 바람). 뜻이 다른 말은 넣지 않는다.
- 용어 5~15개. JSON만."""

FAQ_SCHEMA = {"type": "object", "properties": {"faqs": {"type": "array", "items": {"type": "object", "properties": {
    "question": {"type": "string"}, "answer": {"type": "string"}, "quote": {"type": "string"}}, "required": ["question", "answer", "quote"]}}},
    "required": ["faqs"]}
FAQ_PROMPT = """전수자가 장비 사용법을 설명한 발화와 작업 단계다. 처음 해 보는 수행자가 작업 중에 물어볼 법한 질문과 답을 만든다.

발화:
{speech}

작업 단계:
{steps}

규칙
- 답은 **발화에 나온 내용만**으로 1~2문장. 발화에 없는 내용은 질문으로 만들지 않는다.
- quote에는 답의 근거가 된 발화 문장을 그대로 옮긴다.
- 순서(먼저/다음), 위치(어디), 의미(불빛·표시), 잘못했을 때(안 되면) 질문을 골고루. 8~12개. JSON만."""


def _speech(transcript):
    segs = transcript["segments"] if isinstance(transcript, dict) else [vars(s) for s in transcript.segments]
    return "\n".join(f"[{s['start']:.0f}초] {s['text'].strip()}" for s in segs if s.get("text", "").strip())


def _steps(proc):
    return "\n".join(f"{s['order']}. {s['instruction']}" for s in proc["steps"])


def generate_glossary(client, transcript, proc):
    vocab = re.sub(r"\s+", "", _speech(transcript) + _steps(proc))
    d = complete_json(client, GLOSSARY_PROMPT.format(speech=_speech(transcript), steps=_steps(proc)), GLOSSARY_SCHEMA, max_tokens=1500)
    out, dropped = [], []
    for t in d.get("terms", []):
        term = (t.get("term") or "").strip()
        aliases = sorted({a.strip() for a in t.get("aliases", []) if a and a.strip() and a.strip() != term})
        if not term or re.sub(r"\s+", "", term) not in vocab:      # 발화·단계에 없는 용어는 지어낸 것
            dropped.append(term)
            continue
        if aliases:
            out.append({"term": term, "aliases": aliases[:8]})
    return {"terms": out, "dropped_not_in_speech": dropped}


def generate_faq_draft(client, transcript, proc):
    from ..qa import support
    speech = _speech(transcript)
    d = complete_json(client, FAQ_PROMPT.format(speech=speech, steps=_steps(proc)), FAQ_SCHEMA, max_tokens=3000)
    kept, dropped = [], []
    src = [{"text": speech}]
    for f in d.get("faqs", []):
        q, a = (f.get("question") or "").strip(), clean_answer(f.get("answer") or "")
        if not q or not a:
            continue
        sup = support(a, src)
        (kept if sup >= 0.6 else dropped).append({"question": q, "answer": a, "quote": f.get("quote", ""), "support": sup,
                                                  "status": "draft"})
    return {"faqs": kept, "dropped_unsupported": dropped}


def clean_answer(a):
    """생성 답의 형식 누수 제거 ('[6초]에서 설명합니다.', '(발화: ...)', '[38초]')."""
    a = re.sub(r"\s*\(발화:.*$", "", a.strip(), flags=re.S)
    a = re.sub(r"\s*\[\d+초\]\s*(에서 설명합니다\.?)?", " ", a)
    return re.sub(r"\s+", " ", a).strip()


def expand_query(query, glossary):
    """수행자 말 → 전수자 용어. 질문 속 alias를 term으로 **바꾼다** ('차가운 바람 나오게' → '냉풍 나오게').
    덧붙이기만 하면 alias의 흔한 낱말('바람')이 다른 발화를 끌어와 정작 '냉풍' 근거가 밀린다 (E19 디버그).
    term이 이미 질문에 있으면 그대로 둔다. 긴 alias부터 바꾼다."""
    return expand_query_terms(query, glossary)[0]


def expand_query_terms(query, glossary):
    """(바꾼 질문, 바뀐 전수자 용어 목록)."""
    if not glossary:
        return query, []
    out, used = query, []
    pairs = sorted(((a, t["term"]) for t in glossary.get("terms", []) for a in t["aliases"]), key=lambda x: -len(x[0]))
    for alias, term in pairs:
        if term in out or len(alias) < 2:
            continue
        if alias in out:
            out = out.replace(alias, term)
            used.append(term)
    return out, used
