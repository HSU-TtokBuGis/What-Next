"""수행자 Q&A — 전수자 분석 결과만 근거로 답하고, 근거가 없으면 전수자에게 질문을 넘긴다. 답변은 지식으로 쌓인다.

  service.ask(skill_id, step_id, question, session_id) → qa_answer/1
      1) Fast Path  : 진행 질문(다음/이전/몇 단계/지금 할 일/어디를 봐요/주의) — 규칙, LLM 없음, 즉시
      2) Retrieval  : Step · 전수자 발화 · 영상 관찰 · 전수자 QnA에서 근거 검색
      3) Answer     : LLM(로컬 Qwen3.5-2B 또는 Gemini)이 근거 안에서만 답하고 근거 id를 인용 / LLM이 없으면 추출형 답변
      4) Escalate   : 근거가 없으면 status=NEEDS_EXPERT, 전수자 요청 생성(같은 질문은 묶음) → 전수자 답변 → QnA entry
  service.answer_request(skill_id, request_id, answer) → 다음 질문부터 qna 근거로 검색된다 (지식 누적)

안전 규칙
- 근거 밖 내용을 만들지 않는다 (LLM 응답이 근거 id를 인용하지 않거나 존재하지 않는 id를 쓰면 답하지 않고 escalate).
- 안전·고장 관련 질문(연기, 탄내, 감전, 누수 …)은 근거가 약하면 즉시 '사용 중지 + 전수자 확인' 안내와 함께 escalate.
- 상태 확인(Visual Check)과 Q&A는 독립. Q&A는 Step을 바꾸지 않는다.
"""

import re
import time

from .knowledge import KnowledgeIndex, build_chunks
from .llm import LLMError, complete_json

CONTRACT = "qa_answer/1"
SAFETY_WORDS = ("연기", "탄내", "타는", "불꽃", "감전", "누수", "물이 새", "새요", "고장", "뜨거", "화상", "스파크", "이상한 소리")
FAST_INTENTS = [
    ("next", ("다음 단계", "다음에 뭐", "다음엔", "다음은")),
    ("previous", ("이전 단계", "전 단계", "앞 단계")),
    ("progress", ("몇 단계", "몇 번째", "남았", "얼마나 남")),
    ("target", ("어디를 봐", "어디 봐", "어디를 비춰", "어디 비춰", "어디를 확인")),
    ("current", ("지금 뭐", "뭘 해야", "뭐 해야", "무엇을 해야", "이번 단계", "지금 할 일")),
    ("caution", ("주의할", "조심할", "주의사항")),
    # 15라운드: 앱의 추천 질문 — 전수자가 승인한 Step 내용(안내·완료 기준·잘못된 경우)으로 바로 답한다.
    # 이전에는 전수자 발화에 같은 말이 없으면 모두 전수자에게 넘어갔다 (실서버: "이거 어떻게 해요?" 6/6 전달).
    ("done", ("다 됐는지", "됐는지", "된 건지", "된건지", "끝났는지", "완료됐는지", "완료인지", "완료 기준", "다 했는지", "다 한 건지")),
    ("mistake", ("잘못하면", "잘못 하면", "잘못되면", "틀리면", "실수하면")),
    ("how", ("어떻게 해", "어떻게 하", "하는 방법", "하는 법")),
]
# '어떻게 해요?'가 이 Step 전체를 묻는 것인지 (구체적인 대상이 있으면 근거 검색으로: "전원 코드는 어떻게 꽂아요?")
GENERIC_WORDS = ("이거", "이건", "이걸", "이것", "여기", "지금", "이제", "그럼", "그거", "이번", "단계", "요", "나요", "면", "면돼",
                 "돼요", "되나", "죠", "할까", "해야", "하죠", "알아", "알려", "주세", "줘요")
ANSWER_SCHEMA = {"type": "object", "properties": {
    "answerable": {"type": "boolean"}, "answer": {"type": "string"},
    "source_ids": {"type": "array", "items": {"type": "string"}}}, "required": ["answerable", "answer", "source_ids"]}
ANSWER_PROMPT = """너는 장비 인수인계 도우미다. 수행자가 작업 중에 질문했다. 아래 근거는 전수자의 시연 영상에서 만든 것이다.

근거:
{ctx}

질문: {q}
(수행자는 지금 '{step}' 단계에 있다.)

규칙
- 근거 안에 질문의 답이 있으면 answerable=true로 하고, 근거 내용만으로 1~2문장 한국어 답을 answer에 쓴다.
- 근거에 질문과 관련된 내용이 전혀 없을 때만 answerable=false, answer는 빈 문자열.
- 근거에 없는 사실(일반 상식·추측)을 덧붙이지 않는다.
- answer에는 문장만 쓴다. 근거 id는 source_ids 목록에만 넣는다 (전수자 답변 qna: 근거가 있으면 우선).
JSON만 출력한다."""


class QAService:
    def __init__(self, store, skills_loader, *, llm=None, verifier=None, gate=0.65, llm_min_coverage=0.2,
                 extractive_min_coverage=0.45, dedupe_coverage=0.6, embedder=None, sem_min=0.86, related_min=0.40,
                 use_glossary=False, manual_reference=False):
        """skills_loader(skill_id) → (procedure dict, transcript dict|None, observations list|None).
        verifier(question, chunks) → p(근거로 답할 수 있음). gate 미만이면 답하지 않고 전수자에게 (E6: 2B 생성 모델의
        자체 answerable 판단은 불안정 — 보수적이면 6/8을 놓치고, 느슨하면 지어낸 답 4건. 확률을 내는 d1으로 분리 판정).
        coverage = 질문 핵심어 중 근거에 있는 비율 (후보 선별용)."""
        self.store, self.load, self.llm, self.verifier, self.gate = store, skills_loader, llm, verifier, gate
        self.min_support = 0.6      # LLM 답의 핵심어 중 인용 근거에 있는 비율 (아래면 근거 인용으로 대체)
        self.llm_min, self.ext_min, self.dedupe_coverage = llm_min_coverage, extractive_min_coverage, dedupe_coverage
        self.embedder, self.sem_min, self.related_min = embedder, sem_min, related_min
        self.use_glossary = use_glossary
        # E23: 승인 안 된 설명서 문단을 수행자 '참고'로 보여 주면 소형 모델 기준 정답 약 1/3, 오도하는 참고도 있음 → 기본 끔.
        # 설명서는 전수자 검토 제안 → 승인한 사실만 답의 근거(kind=manual)로 쓰는 경로가 기본.
        self.manual_reference = manual_reference     # E19: 용어 사전 효과가 실행 간 편차(±1–2) 안 → 기본 끔 (서버 --qa-glossary)
        self.exact_qna = 0.85       # E24: 전수자 답이 있는 거의 같은 질문은 그대로 답한다
        self._index = {}

    def index(self, skill_id):
        qna = self.store.qna(skill_id)["entries"]
        key = (skill_id, len(qna))
        if key not in self._index:
            loaded = self.load(skill_id)
            proc, tr, obs = loaded[:3]
            ext = loaded[4] if len(loaded) > 4 else None
            self._external = getattr(self, "_external", {})
            self._external[skill_id] = ext
            self._glossary = getattr(self, "_glossary", {})
            self._glossary[skill_id] = loaded[3] if len(loaded) > 3 else None
            self._index = {k: v for k, v in self._index.items() if k[0] != skill_id}
            chunks = build_chunks(proc, transcript=tr, observations=obs, qna_entries=qna)
            for i, f in enumerate((ext or {}).get("approved", [])):     # 전수자가 승인한 설명서 사실 → 답의 근거 (출처 표시)
                chunks.append({"id": f"manual:{i}", "kind": "manual", "step_id": None, "text": f"[설명서] {f['text']}"})
            self._index[key] = (proc, KnowledgeIndex(chunks, embedder=self.embedder))
        return self._index[key]

    def ask(self, skill_id, step_id, question, *, session_id=None):
        t0 = time.perf_counter()
        q = (question or "").strip()
        if not q:
            raise ValueError("질문이 비어 있다")
        proc, idx = self.index(skill_id)
        steps = proc["steps"]
        cur = next((s for s in steps if s["step_id"] == step_id), steps[0])
        base = {"contract": CONTRACT, "skill_id": skill_id, "step_id": cur["step_id"], "question": q}
        fast = fast_path(steps, cur, q)
        if fast:
            extra = {}
            if fast[0] in ("how", "current"):            # 이 Step의 전수자 시연 장면을 함께 (영상이 있을 때)
                clip = _clip(skill_id, steps, [{"kind": "step", "step_id": cur["step_id"]}])
                if clip:
                    extra["clip"] = clip
            return self._done(base, t0, status="ANSWERED", answer=fast[1], source="fast_path", intent=fast[0], sources=[], **extra)
        from .expert.knowledge_extras import expand_query_terms
        q_search, terms = expand_query_terms(q, getattr(self, "_glossary", {}).get(skill_id) if self.use_glossary else None)
        if q_search != q:
            base["query_expanded"] = q_search
        hits = idx.search(q_search, step_id=cur["step_id"], k=6)
        # 전수자가 거의 같은 질문에 이미 답했으면 판정·생성 없이 그 답을 그대로 (E24: 판정기가 전수자 답을 '근거 부족'으로 막아 누적 루프가 끊김)
        exact = next((h for h in hits if h["kind"] == "qna" and qna_match(q, h) >= self.exact_qna), None)
        if exact is not None:
            ans = exact["text"].split("\nA.", 1)[-1].strip().removeprefix("(전수자)").strip()
            return self._done(base, t0, status="ANSWERED", answer=ans, source="expert_qna", mode="qna_exact",
                              sources=[_public(exact)])
        # 판정기·생성기에도 용어 번역을 보여 준다 (E19: 근거는 '냉풍'인데 원래 질문 '차가운 바람'만 보고 '답할 근거 없음' p=0.23)
        q_judge = f"{q} (전수자 용어로: {q_search})" if terms else q
        if terms:   # 용어 앵커: 바뀐 전수자 용어만으로 찾은 근거를 앞에 (질문의 어미·흔한 낱말이 다른 발화를 끌어오는 것 방지)
            anchor = []
            for t in terms:
                anchor += [h for h in idx.search(t, k=2) if h["kind"] != "observe"]
            seen = set()
            hits = [h for h in anchor + hits if not (h["id"] in seen or seen.add(h["id"]))][:6]
        safety = any(w in q for w in SAFETY_WORDS)
        # 답의 근거 = 전수자 발화·승인 Step·전수자 QnA. VLM 관찰 문장은 환각이 섞여 있어 근거로 쓰지 않는다 (E11: '무선 충전' 지어냄)
        strong = [h for h in hits if h["kind"] != "observe" and not (h["kind"] == "qna" and qna_match(q_search, h) < self.dedupe_coverage)
                  and (h["coverage"] >= self.llm_min or (h.get("sem") is not None and h["sem"] >= self.sem_min))][:3]
        from .knowledge import ORDER_RE, outline_chunk
        if ORDER_RE.search(q) and self.llm is not None:            # 순서 질문: 절차 개요를 근거에 붙인다 (생성 모델이 있을 때만)
            strong = strong[:2] + [outline_chunk(proc)]
        answer, used, mode, related = None, [], None, None
        has_qna = any(h["id"].startswith("qna:") for h in strong)
        if strong and self.verifier is not None:          # propose-and-verify: 답할 수 있는 근거인지 먼저 판정
            try:
                p = self.verifier(q_judge, strong)
                base["answerability"] = round(p, 3)
                if p < self.gate:
                    if p >= self.related_min and not safety:
                        # 애매한 구간 (E11: 답 가능 0.49–0.61 · 답 불가 최대 0.63이 겹침) → 답으로 단정하지 않고 전수자에게
                        # 보내되, 기다리는 동안 볼 수 있게 관련 전수자 원문을 '참고'로 붙인다 (생성이 아니라 원문 인용)
                        h = next((x for x in strong if x["kind"] in ("speech", "qna")), strong[0])
                        related = {"id": h["id"], "text": extractive(h)}
                    strong = []                          # 근거 부족 → 전수자에게
            except Exception as e:                        # 판정기 장애(예: 전수자 분석으로 GPU 모델 내림) → 보수적으로
                base["verifier_error"] = f"{type(e).__name__}: {e}"[:160]
                strong = [h for h in strong if h["id"].startswith("qna:")]   # 전수자가 직접 단 답만 쓴다
        if safety and not has_qna:
            strong = []                                   # 안전 질문은 전수자 답변(qna) 근거가 없으면 항상 전수자에게
        if strong and self.llm is not None:
            try:
                ctx = "\n".join(f"[{h['id']}] {h['text']}" for h in strong)
                d = complete_json(self.llm, ANSWER_PROMPT.format(step=cur["instruction"], ctx=ctx, q=q_judge), ANSWER_SCHEMA,
                                  max_tokens=300)
                ids = {h["id"] for h in strong}
                cited = [i for i in d.get("source_ids", []) if i in ids]
                txt = re.sub(r"\(?\s*source_ids?\s*:.*$", "", d.get("answer", ""), flags=re.S).strip()   # 형식 누수 제거
                if d.get("answerable") and txt and cited:
                    sup = support(txt, [h for h in strong if h["id"] in cited])
                    base["answer_support"] = sup
                    if sup >= self.min_support:
                        answer, used, mode = txt, cited, "llm"
                    else:            # 근거에 없는 말을 덧붙임 → 근거 문장을 그대로 인용 (충실도 우선)
                        h = next(h for h in strong if h["id"] == cited[0])
                        answer, used, mode = extractive(h), [h["id"]], "llm_unsupported_quote"
            except (LLMError, Exception) as e:          # LLM 장애 → 추출형으로 대체 (Q&A 전체가 멈추지 않음)
                base["llm_error"] = f"{type(e).__name__}: {e}"[:160]
            if answer is None and "llm_error" not in base and base.get("answerability", 0) >= self.gate and strong:
                # 판정기는 '답할 수 있다'고 했는데 2B 생성기가 거절 (E11: 준비물·위쪽 구멍) → 전수자 말을 그대로 인용
                h = next((x for x in strong if x["kind"] in ("speech", "qna")), strong[0])
                answer, used, mode = extractive(h), [h["id"]], "verified_quote"
        sure = [h for h in strong if h["coverage"] >= self.ext_min]
        if answer is None and sure and (self.llm is None or "llm_error" in base):
            h = sure[0]
            answer, used, mode = extractive(h), [h["id"]], "extractive"
        if answer is not None and not (safety and not any(u.startswith("qna:") for u in used) and mode == "extractive"):
            src = "expert_qna" if any(u.startswith("qna:") for u in used) else "expert_video"
            clip = _clip(skill_id, steps, [h for h in hits if h["id"] in used])
            return self._done(base, t0, status="ANSWERED", answer=answer, source=src, mode=mode,
                              sources=[_public(h) for h in hits if h["id"] in used], **({"clip": clip} if clip else {}))
        req = self._escalate(skill_id, cur["step_id"], q, session_id, hits)
        msg = ("안전과 관련된 상황일 수 있습니다. 작업을 멈추고 전원을 끈 뒤 전수자의 답변을 기다려 주세요. " if safety else "") + \
              ("이 질문에 딱 맞는 설명인지 확실하지 않아 전수자에게 질문을 전달했습니다. 답변이 오면 알려 드릴게요." if related else
               "전수자의 영상에는 이 질문에 대한 설명이 없어 전수자에게 질문을 전달했습니다. 답변이 오면 알려 드릴게요.")
        extra = {"related": related} if related else {}
        ref = None if (safety or not self.manual_reference) else self._reference(skill_id, q_search)
        if ref:   # 전수자 영상에 없음 → 설명서·일반 지식 참고 (전수자 확인 전, 질문은 그대로 전수자에게)
            extra["reference_info"] = ref
        if related:
            rc = _clip(skill_id, steps, [h for h in hits if h["id"] == related["id"]])
            if rc:
                related["clip"] = rc
        return self._done(base, t0, status="NEEDS_EXPERT", answer=msg, source="escalated", request_id=req["request_id"],
                          safety=safety, sources=[_public(h) for h in hits[:2]], **extra)

    def _reference(self, skill_id, q):
        ext = getattr(self, "_external", {}).get(skill_id) or {}
        chunks = ext.get("chunks", [])
        if not any(not c.get("conflict") for c in chunks):
            return None
        from .knowledge import KnowledgeIndex
        # IDF는 전체 문단으로 계산하고(작은 집합에서 coverage 왜곡 방지), 충돌 문단은 결과에서만 뺀다
        idx = KnowledgeIndex([{"id": f"ext:{i}", "kind": "manual", "text": c["text"]} for i, c in enumerate(chunks)])
        hits = [h for h in idx.search(q, k=6) if not chunks[int(h["id"].split(":")[1])].get("conflict")]
        hits = [h for h in hits if h["coverage"] >= 0.3][:3]
        if not hits:
            return None
        c, quote = None, None
        if self.llm is not None:
            # 설명서 문단에서 답 문장을 그대로 뽑게 하고, 그 문장이 문단에 실제로 있는지 코드로 확인 (E23: 문단 단위 참고는 8건 중 2건만 맞음)
            for h in hits:
                cand = chunks[int(h["id"].split(":")[1])]
                try:
                    d = complete_json(self.llm, REF_PROMPT.format(q=q, text=cand["text"]), REF_SCHEMA, max_tokens=200)
                except Exception:  # noqa: BLE001
                    continue
                s = (d.get("quote") or "").strip()
                if d.get("found") and len(s) >= 8 and re.sub(r"\s+", "", s) in re.sub(r"\s+", "", cand["text"]):
                    c, quote = cand, s
                    break
            if c is None:
                return None
        else:
            c = chunks[int(hits[0]["id"].split(":")[1])]
            if hits[0]["coverage"] < self.ext_min:
                return None
            if self.verifier is not None:    # 낱말만 겹친 엉뚱한 참고 방지 (E22)
                try:
                    if self.verifier(q, [{"text": c["text"]}]) < 0.5:
                        return None
                except Exception:  # noqa: BLE001
                    return None
        if ext.get("source") == "manual":
            label = f"제조사 설명서 ({ext.get('model')}) p.{c.get('page')}"
        else:
            label = f"일반 정보 ({ext.get('model') or '모델 미상'}, 출처 없음)"
        return {"text": (quote or c["text"])[:280], "label": label + " · 전수자 확인 전", "source": ext.get("source"),
                "coverage": hits[0]["coverage"], "extracted": quote is not None}

    def _escalate(self, skill_id, step_id, q, session_id, hits):
        from .knowledge import KnowledgeIndex
        # 같은 Step의 열린 요청만 묶는다 ("이거 어떻게 해요?"는 Step마다 다른 질문이다 — 15라운드 실서버 점검)
        open_reqs = [r for r in self.store.requests(skill_id, status="open") if r.get("step_id") == step_id]
        if open_reqs:   # 같은 질문은 하나로 묶는다 (전수자 피로 감소)
            idx = KnowledgeIndex([{"id": r["request_id"], "kind": "qna", "text": r["question"]} for r in open_reqs])
            m = idx.search(q, k=1)
            if m and m[0]["coverage"] >= self.dedupe_coverage:
                return self.store.bump_request(skill_id, m[0]["id"], session_id)
        return self.store.add_request(skill_id, step_id, q, session_id=session_id,
                                      context={"near_sources": [h["id"] for h in hits[:3]]})

    def answer_request(self, skill_id, request_id, answer, *, answered_by="expert"):
        r, e = self.store.answer_request(skill_id, request_id, answer, answered_by=answered_by)
        return {"request": r, "entry": e}

    def session_updates(self, skill_id, session_id):
        """이 세션이 보낸 질문 중 전수자가 답한 것 (수행자 화면 알림용)."""
        return [r for r in self.store.requests(skill_id) if session_id in r.get("session_ids", []) and r["status"] == "answered"]

    @staticmethod
    def _done(base, t0, **kw):
        return {**base, **kw, "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}


class D1Answerability:
    """d1-2B /v1/systemone choice (텍스트만): '이 근거로 질문에 답할 수 있는가' → p(yes). Visual Check와 같은 서버를 쓴다."""

    def __init__(self, client):
        self.client = client

    def __call__(self, question, chunks):
        ctx = "\n".join(f"- {h['text']}" for h in chunks) or "(근거 없음)"
        body = {"state": f"전수자 영상에서 만든 근거:\n{ctx}", "images": [],
                "questions": {"qa": {"type": "choice", "instructions": f"수행자 질문: \"{question}\"\n이 근거만으로 질문에 정확히 답할 수 있는가?",
                                     "criteria": {"yes": "근거에 질문이 묻는 내용(위치·방향·방법·시점·빈도 등)이 직접 적혀 있다",
                                                  "no": "근거에 질문이 묻는 내용이 없다. 관련 단어만 있거나 일반 상식이 필요하다"}}}}
        return float(self.client.systemone(body)["answers"]["qa"]["probabilities"]["yes"])


REF_SCHEMA = {"type": "object", "properties": {"found": {"type": "boolean"}, "quote": {"type": "string"}}, "required": ["found", "quote"]}
REF_PROMPT = """설명서 문단과 수행자 질문이다. 문단 안에 질문에 대한 **직접적인 답**이 있으면 found=true, 그 답 문장을 문단에서 **그대로** 옮겨 quote에 쓴다.
질문과 낱말만 겹치고 답이 아니면 found=false, quote는 빈 문자열.
질문: {q}
문단: {text}
JSON만."""


def qna_match(question, h):
    """전수자 QnA 근거의 '질문' 부분만으로 본 일치도 (IDF 없이 핵심어 비율). FAQ는 질문이 거의 같을 때만 쓴다."""
    from .knowledge import tokens
    qq = h["text"].split("\nA.", 1)[0].replace("Q. ", "")
    a = {t for t in tokens(question) if not t.startswith("^")}
    b = {t for t in tokens(qq) if not t.startswith("^")}
    return len(a & b) / max(1, len(a))


def support(answer, chunks):
    """답변 핵심어(단어·글자 bigram, 어미 제외) 중 근거에 있는 비율. 근거 밖 내용을 덧붙였는지 본다."""
    from .knowledge import tokens
    ans = {t for t in tokens(answer) if not t.startswith("^")}
    ans = {t for t in ans if t not in ("니다", "습니", "합니", "세요", "주세", "해야", "야합", "어야", "됩니", "입니")}
    if not ans:
        return 1.0
    src = set()
    for h in chunks:
        src |= set(tokens(h["text"]))
    return round(len(ans & src) / len(ans), 3)


def _clip(skill_id, steps, used):
    """답의 근거가 전수자 발화·Step이면 그 영상 구간 (AssistQ·Vid2Coach: 시연 장면으로 답한다). 발화는 −1~+7초, Step은 관찰 구간."""
    for h in used:
        if h["kind"] == "speech" and h.get("t") is not None:
            a, b = max(0.0, h["t"] - 1.0), h["t"] + 7.0
        elif h["kind"] == "step":
            st = next((s for s in steps if s["step_id"] == h.get("step_id")), None)
            r = ((st or {}).get("evidence") or {}).get("observation_range")
            if not r:
                continue
            a, b = max(0.0, r[0] - 0.5), min(r[1] + 2.0, r[0] + 20.0)
        else:
            continue
        return {"start": round(a, 1), "end": round(b, 1), "url": f"/api/skills/{skill_id}/clip/{a:.1f}-{b:.1f}.mp4"}
    return None


def _public(h):
    return {"id": h["id"], "kind": h["kind"], "step_id": h.get("step_id"), "t": h.get("t"), "text": h["text"][:240]}


def extractive(h):
    if h["kind"] == "qna":
        return h["text"].split("A. (전수자) ", 1)[-1]
    if h["kind"] == "speech":
        return "전수자 설명: " + re.sub(r"^\[[^\]]*\]\s*", "", h["text"])
    return h["text"]


def fast_path(steps, cur, q):
    intent = next((n for n, ws in FAST_INTENTS if any(w in q for w in ws)), None)
    if intent is None:
        return None
    if intent in ("next", "previous", "progress"):
        # 작업 대상을 묻는 질문은 진행 질문이 아니다 (E11: "전원 코드는 몇 번째로 꽂아요?" → '1/4단계' 오답)
        rest = q
        for w in dict(FAST_INTENTS)[intent]:
            rest = rest.replace(w, " ")
        words = {w[:2] for w in re.sub(r"[^가-힣a-zA-Z0-9 ]", " ", rest).split() if len(w) >= 2}
        vocab = " ".join(f"{s['instruction']} {(s.get('visual_target') or {}).get('name') or ''}" for s in steps)
        if any(w in vocab for w in words - {"단계", "지금", "이제", "그럼", "그다", "다음", "이전"}):
            return None
    if intent in ("how", "done", "mistake"):
        # 질문의 내용 낱말이 모두 이 Step 안내·완료 기준·잘못된 경우에 있을 때만 (다른 Step·다른 대상이면 근거 검색으로)
        rest = q
        for w in dict(FAST_INTENTS)[intent]:
            rest = rest.replace(w, " ")
        cr = cur.get("criteria") or {}
        own_text = " ".join([cur["instruction"], *(cr.get("complete") or []),
                             *(f"{m.get('description', '')} {m.get('correction', '')}" for m in cr.get("mistakes") or [])])
        own = {w[:2] for w in re.sub(r"[^가-힣a-zA-Z0-9 ]", " ", own_text).split() if len(w) >= 2}
        words = {w[:2] for w in re.sub(r"[^가-힣a-zA-Z0-9 ]", " ", rest).split() if len(w) >= 2}
        if words - own - {g[:2] for g in GENERIC_WORDS} - {"어떻", "알아", "알수", "확인"}:
            return None
    if intent == "mistake" and not cur["criteria"].get("mistakes"):
        return None                                    # 등록된 잘못된 경우가 없으면 전수자 영상 근거 검색으로
    i = steps.index(cur)
    line = lambda s: f"{s['order']}단계: {s['instruction']}"  # noqa: E731
    crit = cur["criteria"].get("complete") or []
    if intent == "how":
        return intent, line(cur) + (f" 이렇게 되면 완료예요: {crit[0]}" if crit else "")
    if intent == "done":
        return intent, ("이렇게 되면 완료예요: " + " / ".join(crit)) if crit else f"{line(cur)} 이 단계에 등록된 완료 기준은 없어요."
    if intent == "mistake":
        return intent, "이런 경우를 조심하세요: " + " / ".join(f"{m['description']} → {m['correction']}" for m in cur["criteria"]["mistakes"])
    if intent == "next":
        return intent, (f"다음은 {line(steps[i + 1])}" if i + 1 < len(steps) else "지금이 마지막 단계입니다.")
    if intent == "previous":
        return intent, (f"이전 단계는 {line(steps[i - 1])}" if i > 0 else "지금이 첫 단계입니다.")
    if intent == "progress":
        return intent, f"지금 {cur['order']} / {len(steps)}단계입니다. 남은 단계는 {len(steps) - cur['order']}개입니다."
    if intent == "target":
        vt = cur.get("visual_target", {})
        return intent, (f"{vt.get('where') or ''} {vt.get('name') or ''}을(를) 화면에 비춰 주세요.".strip() if vt.get("name")
                        else "화면의 안내 영역을 봐 주세요.")
    if intent == "caution":
        ms = cur["criteria"].get("mistakes", [])
        return intent, ("주의: " + " / ".join(f"{m['description']} → {m['correction']}" for m in ms)) if ms else \
            "이 단계에 등록된 주의사항은 없습니다."
    return intent, f"{line(cur)}" + (f" 완료되면: {crit[0]}" if crit else "")
