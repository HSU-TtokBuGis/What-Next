"""제품 설명서·일반 지식 보강 (7라운드) — 전수자 영상이 정답, 외부 지식은 '제안'과 '표시된 참고'로만.

조사 (docs/research.md 7절): Vid2Coach는 외부 지침을 RAG로 Step에 보충한다. 설명서 QA 연구는 설명서에 없는 질문에서
지어낸 답이 가장 많다고 보고한다. 지식 충돌 연구: 출처를 고정 우선순위로 두면 안 되고 신뢰도를 판단해야 한다.
우리 실측: Gemini 일반 지식이 다이슨 쿨샷 위치를 영상과 반대로 말함('전원 버튼 위쪽' vs '전원 레버 아래'),
HP 서버에서 받은 'SL-M2030 설명서'가 실제로는 SL-C306x(컬러 레이저) 설명서였다.

안전장치
1. 모델 확인: 설명서 앞부분에 대상 모델 코드(SL-M2030 → M2030/M203x, SM-R510 …)가 없으면 거절.
2. VLM·Step 생성에는 넣지 않는다 (예시 복사·긴 기준이 판정을 망친 E2''·E9·E16).
3. 설명서에서 뽑은 주의·누락 단계는 전수자 발화와 대조 → 일치/영상에 없음/충돌. 충돌은 경고, 나머지는 전수자 승인 제안.
4. Q&A: 전수자 근거가 없을 때만, 충돌로 표시되지 않은 설명서 문단을 '설명서 참고 (전수자 확인 전)'로. 안전 질문 제외.
"""

import re

from ..llm import complete_json


def pdf_pages(path_or_bytes):
    import io

    import pypdf
    src = io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, (bytes, bytearray)) else str(path_or_bytes)
    r = pypdf.PdfReader(src)
    return [(p.extract_text() or "") for p in r.pages]


def model_variants(model):
    """'SL-M2030' → {'SL-M2030', 'M2030', 'M203'}, 'SM-R510' → {'SM-R510', 'R510'}."""
    m = (model or "").upper().replace(" ", "")
    out = {m}
    core = re.sub(r"^[A-Z]{1,3}-", "", m)
    out.add(core)
    num = re.match(r"([A-Z]+)(\d{3,4})", core)
    if num and len(num.group(2)) == 4:
        out.add(num.group(1) + num.group(2)[:3])          # 시리즈 표기 (M203x)
    return {v for v in out if len(v) >= 4}


def check_model(pages, model, *, first_n=12):
    """설명서 앞부분에 대상 모델 코드가 있는가. 반환 (ok, found, title_line)."""
    head = re.sub(r"\s+", "", " ".join(pages[:first_n])).upper()
    found = sorted(v for v in model_variants(model) if v in head)
    title = next((ln.strip() for ln in "\n".join(pages[:3]).splitlines() if re.search(r"[A-Z]{1,3}-?[A-Z]?\d{3}", ln)), "")
    return bool(found), found, title[:80]


def chunk_pages(pages, *, size=260):
    chunks, buf, start = [], "", 1
    for i, p in enumerate(pages, 1):
        for para in re.split(r"\n\s*\n|(?<=[.다요])\n", p):
            para = re.sub(r"\s+", " ", para).strip()
            if len(para) < 15:
                continue
            if len(buf) + len(para) > size and buf:
                chunks.append({"page": start, "text": buf})
                buf, start = "", i
            buf = (buf + " " + para).strip()
    if buf:
        chunks.append({"page": start, "text": buf})
    return chunks


SUGGEST_SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "kind": {"type": "string", "enum": ["caution", "missing_step", "fact"]}, "text": {"type": "string"},
    "step_order": {"type": "integer"}, "source_quote": {"type": "string"},
    "vs_expert": {"type": "string", "enum": ["consistent", "not_in_video", "conflict"]}, "conflict_note": {"type": "string"}},
    "required": ["kind", "text", "step_order", "source_quote", "vs_expert", "conflict_note"]}}}, "required": ["items"]}
SUGGEST_PROMPT = """아래는 (A) 전수자가 이 현장 장비로 시연하며 한 말과 정리된 작업 단계, (B) 같은 제품에 대한 외부 정보(설명서 또는 일반 지식)다.
(A)가 이 현장의 정답이다. (B)에서 수행자에게 도움이 될 정보만 골라 (A)와 대조한다.

(A) 작업 단계:
{steps}
(A) 전수자 발화:
{speech}

(B) 외부 정보 ({source}):
{external}

규칙
- kind: caution(주의·안전), missing_step(영상에 없는 단계·준비), fact(표시등 의미·사양 등 사실).
- 이 작업(위 단계)과 관련 있는 것만 5~12개. 관련 없는 기능은 뺀다.
- vs_expert: (A)와 같은 내용이면 consistent, (A)에 없으면 not_in_video, (A)와 다르게 말하면 conflict (conflict_note에 차이).
- source_quote는 (B)의 문장을 그대로. step_order는 관련 단계 번호(없으면 0). JSON만."""

GENERAL_PROMPT = """제품: {product} ({model})
이 제품을 처음 쓰는 사람이 아래 작업을 할 때 알아야 할 공식적인 사용법·주의사항·표시등 의미를 사실 위주로 12줄 이내로 적는다.
확실하지 않은 내용은 쓰지 않는다. 작업: {title}"""


def suggestions(client, proc, transcript, external_text, source):
    segs = transcript["segments"] if isinstance(transcript, dict) else [vars(s) for s in transcript.segments]
    speech = "\n".join(f"[{s['start']:.0f}초] {s['text'].strip()}" for s in segs if s.get("text", "").strip())
    steps = "\n".join(f"{s['order']}. {s['instruction']}" for s in proc["steps"])
    d = complete_json(client, SUGGEST_PROMPT.format(steps=steps, speech=speech, external=external_text[:12000], source=source),
                      SUGGEST_SCHEMA, max_tokens=3000)
    items = []
    for it in d.get("items", []):
        if not it.get("text"):
            continue
        items.append({**it, "source": source, "status": "conflict_warning" if it.get("vs_expert") == "conflict" else "suggested"})
    return items


def general_knowledge(client, product, model, title):
    """설명서가 없을 때: LLM 일반 지식 (출처 없음 → 신뢰도 낮음 표시)."""
    return client.complete([{"role": "user", "content": GENERAL_PROMPT.format(product=product, model=model or "모델 미상", title=title)}],
                           max_tokens=800).strip()
