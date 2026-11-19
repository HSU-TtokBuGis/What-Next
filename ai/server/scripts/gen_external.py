"""설명서가 없을 때 일반 지식(Gemini)으로 external.json을 만들고, 전수자 영상과 대조한 제안(일치/영상에 없음/충돌)을 만든다 (E22).
설명서 PDF가 있으면 앱의 POST /api/expert/skills/{id}/manual?model=... 로 넣는다 (모델 확인 후 문단 저장).

  ai/.venv/Scripts/python server/scripts/gen_external.py
"""

import json
import re
import sys
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
from whatnext.expert.manual import general_knowledge, suggestions  # noqa: E402
from whatnext.llm import GeminiClient  # noqa: E402

STORE = AI / "server/data/store/skills"
PRODUCTS = {"nespresso_auto": ("네스프레소 버츄오 캡슐 커피머신", None), "dyson_auto": ("다이슨 슈퍼소닉 헤어드라이어", None),
            "buds_auto": ("삼성 갤럭시 버즈2 프로", "SM-R510"), "printer_auto": ("삼성 흑백 레이저 프린터", "SL-M2030")}


def main():
    c = GeminiClient("gemini-3.5-flash-lite", min_interval_s=4.5, retries=6, timeout_s=120)
    for sid, (product, model) in PRODUCTS.items():
        d = STORE / sid
        proc = json.loads((d / "procedure.json").read_text(encoding="utf-8"))
        tr = json.loads((d / "knowledge/transcript.json").read_text(encoding="utf-8"))
        text = general_knowledge(c, product, model, proc.get("title", ""))
        lines = [re.sub(r"^[\s\-*\d.]+", "", ln).strip() for ln in text.splitlines()]
        chunks = [{"page": None, "text": ln} for ln in lines if len(ln) > 8]
        sug = suggestions(c, proc, tr, text, "general")
        conflict_texts = [s["source_quote"] for s in sug if s["vs_expert"] == "conflict"]
        for ch in chunks:      # 전수자와 충돌로 판정된 문장은 Q&A 참고에서 뺀다
            ch["conflict"] = any(q and (q[:20] in ch["text"] or ch["text"][:20] in q) for q in conflict_texts)
        ext = {"source": "general", "model": model, "product": product, "chunks": chunks, "suggestions": sug, "approved": [],
               "generator": c.name}
        (d / "knowledge/external.json").write_text(json.dumps(ext, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"## {sid} 일반 지식 {len(chunks)}줄 (충돌 제외 {sum(ch['conflict'] for ch in chunks)}), 제안 {len(sug)}", flush=True)
        for s in sug:
            print(f"   [{s['vs_expert']:12s}|{s['kind']:12s}] {s['text'][:70]}" + (f"  ⚠ {s['conflict_note'][:60]}" if s["vs_expert"] == "conflict" else ""), flush=True)


if __name__ == "__main__":
    main()
