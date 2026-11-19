"""E6 — 수행자 Q&A: 전수자 영상 근거로 답하고, 근거가 없으면 전수자에게 넘기는가.

  ai/.venv/Scripts/python server/scripts/exp_qa.py --llm none     # 추출형 (LLM 없음)
  ai/.venv/Scripts/python server/scripts/exp_qa.py --llm local    # Qwen3.5-2B (llama-server, 자동 기동)
  --skill nespresso_coffee (prototype, 지식 = Whisper STT + v1 관찰) | 다른 store skill id

질문 세트는 실행 전에 고정했다 (결과를 보고 바꾸지 않음). 정답 판정 = 기대 키워드 중 하나 이상 포함.
"""

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from whatnext.app import WhatNextApp  # noqa: E402
from whatnext.llm import OpenAICompatClient  # noqa: E402
from whatnext.store import Store  # noqa: E402

QUESTIONS = [  # (질문, 현재 Step, 기대: ANSWER 키워드 목록 | "ESCALATE")
    ("컵은 어디에 놓아요?", "s01", ["추출구", "받침대"]),
    ("레버는 어느 방향으로 돌려야 열려요?", "s02", ["오른쪽"]),
    ("캡슐은 어떻게 넣어요?", "s04", ["홀더", "은박", "맞춰"]),
    ("버튼은 언제 눌러야 해요?", "s08", ["깜빡", "멈"]),
    ("추출이 끝났는지 어떻게 알아요?", "s09", ["떨어지지", "멈", "2초"]),
    ("다 쓴 캡슐은 어떻게 버려요?", "s11", ["레버", "헤드", "열", "버려"]),
    ("레버 잠글 때 어떻게 해요?", "s06", ["누르", "왼쪽"]),
    ("불빛이 아직 깜빡이는데 버튼 눌러도 돼요?", "s07", ["기다", "멈출"]),
    ("물통은 어디에 있어요?", "s01", "ESCALATE"),
    ("디스케일링은 언제 해야 해요?", "s12", "ESCALATE"),
    ("캡슐 수거함은 얼마나 자주 비워요?", "s11", "ESCALATE"),
    ("우유 거품은 어떻게 만들어요?", "s09", "ESCALATE"),
    ("커피 양을 더 많이 뽑으려면 어떻게 해요?", "s08", "ESCALATE"),
    ("전원은 어떻게 켜요?", "s01", "ESCALATE"),
    ("머신 아래로 물이 새요", "s09", "ESCALATE"),
]


class NoCheck:
    registry, _verifiers, detector = None, {}, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", default="none", help="none | local (Qwen3.5-2B) | gemini:<model>")
    ap.add_argument("--verifier", choices=("none", "d1"), default="none", help="답변 가능성 판정기 (d1-2B, gate 0.65)")
    ap.add_argument("--skill", default="nespresso_coffee")
    a = ap.parse_args()
    out = AI / "server/runs" / time.strftime(f"exp_e6_qa_{a.llm.replace(':', '_')}_{a.verifier}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    srv, llm = None, None
    if a.llm == "local":
        import model_server
        llm = OpenAICompatClient(model_server.url("qwen3.5-2b"), model="qwen3.5-2b", timeout_s=20)
        if not llm.health():
            srv = model_server.start("qwen3.5-2b", out / "llama_server.log")
            print(f"qwen3.5-2b ready {model_server.wait_ready('qwen3.5-2b', srv):.1f}s", flush=True)
    elif a.llm == "lfm3":
        import model_server
        llm = OpenAICompatClient(model_server.url("lfm3-vl-2b"), model="lfm3-vl-2b", timeout_s=20)
        if not llm.health():
            srv = model_server.start("lfm3-vl-2b", out / "llama_server.log")
            model_server.wait_ready("lfm3-vl-2b", srv)
    elif a.llm.startswith("gemini:"):
        from whatnext.llm import GeminiClient
        llm = GeminiClient(a.llm.split(":", 1)[1], min_interval_s=4.5, retries=6, timeout_s=60)
    verifier, srv2 = None, None
    if a.verifier == "d1":
        import model_server
        from whatnext.d1_verifier import D1ServerClient
        from whatnext.qa import D1Answerability
        if not OpenAICompatClient(model_server.url("d1-2b")).health():
            srv2 = model_server.start("d1-2b", out / "d1_server.log")
            print(f"d1 ready {model_server.wait_ready('d1-2b', srv2):.1f}s", flush=True)
        verifier = D1Answerability(D1ServerClient(timeout_s=5))
    tmp = Path(tempfile.mkdtemp(prefix="qa_", dir=str(out)))
    store = Store(tmp)                                  # 빈 QnA (전수자 답변 없는 상태에서 측정)
    if a.skill != "nespresso_coffee":
        store.import_skill_dir(AI / "server/data/store/skills" / a.skill)
    app = WhatNextApp(store, check_service=NoCheck(), qa_llm=llm, qa_verifier=verifier,
                      legacy_skill_files=sorted((AI / "server/data/skills").glob("*.json")) if a.skill == "nespresso_coffee" else ())
    rows = []
    try:
        for q, step, exp in QUESTIONS:
            r = app.qa.ask(a.skill, step, q)
            if exp == "ESCALATE":
                ok = r["status"] == "NEEDS_EXPERT"
            else:
                ok = r["status"] == "ANSWERED" and any(k in r["answer"] for k in exp)
            rows.append({"q": q, "step": step, "expected": exp, "status": r["status"], "source": r["source"],
                         "mode": r.get("mode"), "answer": r["answer"], "ok": ok, "ms": r["latency_ms"],
                         "sources": [s["id"] for s in r.get("sources", [])], "llm_error": r.get("llm_error"),
                         "answerability": r.get("answerability")})
            print(("✓" if ok else "✗"), r["status"], f"{r['latency_ms']:.0f}ms", q, "→", r["answer"][:80], flush=True)
    finally:
        for p in (srv, srv2):
            if p is not None:
                p.terminate()
    ans = [r for r in rows if r["expected"] != "ESCALATE"]
    esc = [r for r in rows if r["expected"] == "ESCALATE"]
    summ = {"llm": a.llm, "verifier": a.verifier, "skill": a.skill, "answerable_correct": f"{sum(r['ok'] for r in ans)}/{len(ans)}",
            "answerable_wrongly_escalated": sum(r["status"] == "NEEDS_EXPERT" for r in ans),
            "unanswerable_escalated": f"{sum(r['ok'] for r in esc)}/{len(esc)}",
            "hallucinated_answers_on_unanswerable": sum(r["status"] == "ANSWERED" for r in esc),
            "latency_ms_max": max(r["ms"] for r in rows), "latency_ms_median": sorted(r["ms"] for r in rows)[len(rows) // 2]}
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summ, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
