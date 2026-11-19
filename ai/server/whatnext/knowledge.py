"""Skill 지식 베이스 — Q&A 근거 검색 (외부 패키지 없음).

chunk 종류 (우선순위 높은 순)
- qna      : 전수자가 직접 단 답변 (수행자 질문 → 전수자 요청 → 답변). 가장 신뢰한다.
- step     : 승인된 Step (지시문, 완료 기준, 주의/교정, 전수자 팁)
- speech   : 전수자 발화 원문 (STT 문장 + 시각)
- observe  : 영상 관찰 (화면에서 보인 전/후 상태, 시각)

검색: 한국어 글자 bigram + 단어 BM25. 현재 Step과 연결된 chunk에 가중치. 형태소 분석기 없이 짧은 매뉴얼 규모(수백 chunk)에서 충분하다.
  + (선택) 의미 검색 Embedder(multilingual-e5-small, 무료·CPU): '찬바람'↔'냉풍'처럼 글자가 다른 같은 뜻 (E11 다이슨).
    두 순위를 RRF(reciprocal rank fusion)로 합친다. 결과마다 coverage(글자 기준)와 sem(의미 유사도)을 둘 다 준다.
speech chunk = STT 문장 + 2.5초 안의 앞·뒤 문장 (E11: '이 빨간색 버튼은' / '열 온도를 조절할 수 있는 버튼이고'가 나뉘어 답에서 '빨간'이 빠짐).
"""

import math
import re
from collections import Counter

SPEECH_JOIN_GAP = 2.5
KIND_WEIGHT = {"qna": 1.3, "step": 1.1, "speech": 1.0, "manual": 0.95, "outline": 0.9, "observe": 0.9}
_STOP = set("은 는 이 가 을 를 에 의 도 로 으로 하고 하면 해요 어떻게 뭐 왜 언제 지금 이거 그거 저거 요 나요 까요 돼요 되나요".split())


# 형태소 원형 (6라운드): '끄는 법' ↔ '꺼진 상태', '들어와요' ↔ '들어오죠'. Kiwi(무료, Apache-2.0)가 없으면 생략.
# 매뉴얼에 흔한 능동/피동 쌍은 원형을 하나로 모은다 (Kiwi는 '꺼지다'를 '끄다'와 다른 낱말로 본다).
VERB_PAIRS = {"꺼지": "끄", "켜지": "켜", "열리": "열", "닫히": "닫", "꽂히": "꽂", "눌리": "누르", "돌아가": "돌리",
              "붙": "붙이", "떨어지": "떼", "빠지": "빼", "끼워지": "끼우", "잠기": "잠그", "들어가": "넣", "나오": "나오"}
_kiwi = None


def _lemmas(text):
    global _kiwi
    if _kiwi is False:
        return []
    try:
        if _kiwi is None:
            from kiwipiepy import Kiwi
            _kiwi = Kiwi()
        out = []
        for t in _kiwi.tokenize(text):
            if t.tag.startswith(("NN", "VV", "VA", "XR", "SL")) and t.form not in _STOP:
                f = VERB_PAIRS.get(t.form, t.form) if t.tag.startswith(("VV", "VA")) else t.form
                out.append("@" + f)
        return out
    except Exception:  # noqa: BLE001 — 형태소 분석기가 없어도 검색은 동작
        _kiwi = False
        return []


def tokens(text):
    lem = _lemmas(text or "")
    t = re.sub(r"[^\w가-힣]+", " ", (text or "").lower())
    words = [w for w in t.split() if w not in _STOP]
    grams = []
    for w in words:
        if re.search(r"[가-힣]", w):
            grams.append("^" + w[0])                       # 어절 첫 음절 (어미 변화 흡수: 놓아요/놓여 → 놓)
            if len(w) >= 2:
                grams += [w[i:i + 2] for i in range(len(w) - 1)]
    return words + grams + lem


def build_chunks(procedure, *, transcript=None, observations=None, qna_entries=None):
    out = []
    steps = procedure["steps"] if isinstance(procedure, dict) else [_step_dict(s) for s in procedure.steps]
    for s in steps:
        crit = s["criteria"]
        text = [f"{s['order']}단계: {s['instruction']}"]
        if s.get("visual_target", {}).get("name"):
            text.append(f"볼 곳: {s['visual_target'].get('name')} {s['visual_target'].get('where', '')}")
        if crit.get("complete"):
            text.append("완료 기준: " + " / ".join(crit["complete"]))
        for m in crit.get("mistakes", []):
            text.append(f"주의: {m['description']} → {m['correction']}")
        tip = (s.get("evidence") or {}).get("tip")
        if tip:
            text.append(f"팁: {tip}")
        sp = (s.get("evidence") or {}).get("source_speech")
        if sp:
            text.append(f"전수자 설명: \"{sp}\"")
        out.append({"id": f"step:{s['step_id']}", "kind": "step", "step_id": s["step_id"], "text": "\n".join(text)})
    if transcript is not None:
        segs = transcript["segments"] if isinstance(transcript, dict) else [vars(x) for x in transcript.segments]
        segs = [x for x in segs if (x.get("text") or "").strip()]
        for i, seg in enumerate(segs):
            sid = _step_at(steps, seg["start"])
            parts = [seg["text"].strip()]
            if i > 0 and seg["start"] - segs[i - 1]["end"] <= SPEECH_JOIN_GAP:
                parts.insert(0, segs[i - 1]["text"].strip())
            if i + 1 < len(segs) and segs[i + 1]["start"] - seg["end"] <= SPEECH_JOIN_GAP:
                parts.append(segs[i + 1]["text"].strip())
            out.append({"id": f"speech:{seg['start']:.1f}", "kind": "speech", "step_id": sid, "t": seg["start"],
                        "text": f"[{seg['start']:.0f}초 전수자] {' '.join(parts)}"})
    for o in observations or []:
        if not (o.get("after") or o.get("action")):
            continue
        out.append({"id": f"observe:{o['id']}", "kind": "observe", "step_id": _step_at(steps, o["t_start"]), "t": o["t_start"],
                    "text": f"[{o['t_start']:.0f}~{o['t_end']:.0f}초 영상] {o.get('target', '')}: {o.get('action', '')} → {o.get('after', '')}"})
    for e in qna_entries or []:
        out.append({"id": f"qna:{e['qna_id']}", "kind": "qna", "step_id": e.get("step_id"),
                    "text": f"Q. {e['question']}\nA. (전수자) {e['answer']}"})
    return out


def outline_chunk(procedure):
    """절차 개요 (6라운드): 순서 질문('먼저/다음/전에/후에')일 때만 근거에 붙인다.
    검색 색인에 넣으면 모든 Step 어휘가 한 번 더 들어가 IDF가 흔들린다 (기존 근거 coverage 0.45 → 0.437)."""
    steps = procedure["steps"] if isinstance(procedure, dict) else [_step_dict(s) for s in procedure.steps]
    return {"id": "outline", "kind": "outline", "step_id": None, "coverage": 1.0,
            "text": "작업 순서: " + " → ".join(f"{s['order']}단계 {s['instruction']}" for s in steps)}


ORDER_RE = re.compile(r"(먼저|다음|전에|후에|이후|순서|몇 번째|처음|마지막|그 ?다음|하고 나서|닫고|열고)")


def _step_dict(s):
    return {"step_id": s.step_id, "order": s.order, "instruction": s.instruction, "visual_target": dict(s.visual_target),
            "criteria": {"complete": list(s.criteria.complete),
                         "mistakes": [{"description": m.description, "correction": m.correction} for m in s.criteria.mistakes]},
            "evidence": dict(s.evidence)}


def _step_at(steps, t):
    best = None
    for s in steps:
        r = (s.get("evidence") or {}).get("observation_range")
        if r and r[0] - 0.5 <= t <= r[1] + 0.5:
            best = s["step_id"]
    return best


class Embedder:
    """multilingual-e5-small 문장 임베딩 (mean pooling, L2 정규화). CPU 기본 — GPU는 판정 모델이 쓴다."""

    def __init__(self, model_dir, device="cpu"):
        import torch
        from transformers import AutoModel, AutoTokenizer
        self.torch, self.device = torch, device
        self.tok = AutoTokenizer.from_pretrained(str(model_dir))
        self.model = AutoModel.from_pretrained(str(model_dir)).to(device).eval()
        self._lock = __import__("threading").Lock()

    def encode(self, texts, kind="passage"):
        with self._lock, self.torch.inference_mode():
            b = self.tok([f"{kind}: {t}" for t in texts], padding=True, truncation=True, max_length=256, return_tensors="pt").to(self.device)
            h = self.model(**b).last_hidden_state
            m = b["attention_mask"].unsqueeze(-1).float()
            e = (h * m).sum(1) / m.sum(1)
            return self.torch.nn.functional.normalize(e, dim=-1).cpu().numpy()


class KnowledgeIndex:
    def __init__(self, chunks, k1=1.4, b=0.6, embedder=None):
        self.chunks = chunks
        self.embedder = embedder
        self.emb = embedder.encode([c["text"] for c in chunks]) if (embedder is not None and chunks) else None
        self.toks = [tokens(c["text"]) for c in chunks]
        self.k1, self.b = k1, b
        self.avg = sum(map(len, self.toks)) / max(len(self.toks), 1)
        df = Counter()
        for t in self.toks:
            df.update(set(t))
        n = len(chunks)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}

    def search(self, query, *, step_id=None, k=6):
        lex = self._lexical(query, step_id=step_id)
        if self.emb is None:
            return [{kk: v for kk, v in h.items() if kk != "_c"} for h in lex[:k]]
        sims = self.emb @ self.embedder.encode([query], kind="query")[0]
        sem_rank = sorted(range(len(self.chunks)), key=lambda i: -sims[i])
        lex_rank = {id(h["_c"]): r for r, h in enumerate(lex)}
        by_c = {id(h["_c"]): h for h in lex}
        fused = []
        for r, i in enumerate(sem_rank[:max(k, 8)]):
            c = self.chunks[i]
            h = by_c.get(id(c)) or {**c, "score": 0.0, "rel": 0.0, "coverage": self._coverage(query, i), "_c": c}
            fused.append(h)
        for h in lex[:max(k, 8)]:
            if all(h is not f for f in fused):
                fused.append(h)
        idx = {id(c): i for i, c in enumerate(self.chunks)}
        for h in fused:
            i = idx[id(h["_c"])]
            h["sem"] = round(float(sims[i]), 3)
            rl = lex_rank.get(id(h["_c"]))
            boost = 1.25 if step_id and h.get("step_id") == step_id else 1.0
            h["rrf"] = round((1 / (60 + sem_rank.index(i)) + (1 / (60 + rl) if rl is not None else 0)) * KIND_WEIGHT.get(h["kind"], 1.0) * boost, 5)
        fused.sort(key=lambda h: -h["rrf"])
        return [{kk: v for kk, v in h.items() if kk != "_c"} for h in fused[:k]]

    def _coverage(self, query, i):
        qset = set(tokens(query))
        if not qset:
            return 0.0
        tf = set(self.toks[i])
        qw = sum(self.idf.get(w, 1.0) for w in qset) or 1.0
        return round(sum(self.idf.get(w, 1.0) for w in qset if w in tf) / qw, 3)

    def _lexical(self, query, *, step_id=None):
        q = tokens(query)
        if not q:
            return []
        qset = set(q)
        qw = sum(self.idf.get(w, 1.0) for w in qset) or 1.0
        scored = []
        for c, t in zip(self.chunks, self.toks):
            tf = Counter(t)
            s = 0.0
            for w in set(q):
                if w in tf:
                    f = tf[w]
                    s += self.idf.get(w, 0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(t) / self.avg))
            if s <= 0:
                continue
            s *= KIND_WEIGHT.get(c["kind"], 1.0) * (1.25 if step_id and c.get("step_id") == step_id else 1.0)
            # coverage = 질문 핵심어(IDF 가중) 중 이 근거에 실제로 있는 비율 → '답할 수 있는가'의 1차 기준
            cov = sum(self.idf.get(w, 1.0) for w in qset if w in tf) / qw
            scored.append((s, cov, c))
        scored.sort(key=lambda x: -x[0])
        top = scored[0][0] if scored else 1.0
        return [{**c, "score": round(s, 3), "rel": round(s / top, 3), "coverage": round(cov, 3), "_c": c} for s, cov, c in scored]
