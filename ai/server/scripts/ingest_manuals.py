"""설명서 4개를 Skill에 등록 (모델 확인 → 문단 → 작업 관련 부분만 뽑아 전수자 영상과 대조한 제안). E23.

  ai/.venv/Scripts/python server/scripts/ingest_manuals.py [--ocr <ocr.json>]

글자가 있는 PDF는 pypdf로, 스캔 PDF(다이슨·버츄오 팝)는 Gemini가 읽은 텍스트(ocr.json, 그림 단계 설명 포함)를 쓴다.
결과: data/store/skills/<id>/knowledge/external.json (source=manual)
"""

import argparse
import json
import re
import sys
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
from whatnext.expert.manual import check_model, chunk_pages, pdf_pages, suggestions  # noqa: E402
from whatnext.knowledge import KnowledgeIndex  # noqa: E402
from whatnext.llm import GeminiClient  # noqa: E402

STORE = AI / "server/data/store/skills"
MAN = AI / "test/inputs/manuals"
SPEC = {"printer_auto": ("M203x_series_설명서.pdf", "SL-M2030", "삼성 흑백 레이저 프린터", None),
        "buds_auto": ("갤럭시버즈2프로 사용설명.pdf", "SM-R510", "삼성 갤럭시 버즈2 프로", None),
        "dyson_auto": ("다이슨슈퍼소닉 사용설명.pdf", "슈퍼소닉", "다이슨 슈퍼소닉 헤어드라이어", "dyson"),
        "nespresso_auto": ("버츄오팝설명.pdf", "VERTUO", "네스프레소 버츄오 팝", "vertuo")}
CAUTION_RE = re.compile(r"(주의|경고|위험|하지 마|마십시오|금지|화상|감전|안전)")


def relevant_text(chunks, proc, transcript, limit=11000):
    """작업 단계·전수자 발화와 관련된 문단 + 주의·경고 문단만 (긴 설명서를 LLM 입력 한도 안에)."""
    idx = KnowledgeIndex([{"id": str(i), "kind": "manual", "text": c["text"]} for i, c in enumerate(chunks)])
    picked = []
    queries = [s["instruction"] for s in proc["steps"]] + [s["text"] for s in transcript["segments"]]
    for q in queries:
        for h in idx.search(q, k=2):
            if h["coverage"] >= 0.3 and h["id"] not in picked:
                picked.append(h["id"])
    picked += [str(i) for i, c in enumerate(chunks) if CAUTION_RE.search(c["text"]) and str(i) not in picked]
    out, n = [], 0
    for i in picked:
        t = f"[p.{chunks[int(i)]['page']}] {chunks[int(i)]['text']}"
        if n + len(t) > limit:
            break
        out.append(t)
        n += len(t)
    return "\n".join(out), len(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ocr", required=True)
    a = ap.parse_args()
    ocr = json.loads(Path(a.ocr).read_text(encoding="utf-8"))
    c = GeminiClient("gemini-3.5-flash-lite", min_interval_s=4.5, retries=6, timeout_s=180)
    for sid, (fname, model, product, ocr_key) in SPEC.items():
        pages = ocr[ocr_key] if ocr_key else pdf_pages(MAN / fname)
        ok, found, title = check_model(pages, model)
        print(f"## {sid}: {fname} pages={len(pages)} 모델 확인 {'OK' if ok else '실패'} {found} '{title}'", flush=True)
        if not ok:
            continue
        d = STORE / sid
        proc = json.loads((d / "procedure.json").read_text(encoding="utf-8"))
        tr = json.loads((d / "knowledge/transcript.json").read_text(encoding="utf-8"))
        chunks = chunk_pages(pages)
        text, n = relevant_text(chunks, proc, tr)
        sug = suggestions(c, proc, tr, text, "manual")
        conflict_q = [s["source_quote"] for s in sug if s["vs_expert"] == "conflict"]
        for ch in chunks:
            ch["conflict"] = any(q and len(q) > 10 and (q[:25] in ch["text"]) for q in conflict_q)
        ext = {"source": "manual", "model": model, "product": product, "title": title, "found": found, "file": fname,
               "ocr": bool(ocr_key), "chunks": chunks, "suggestions": sug, "approved": [], "generator": c.name}
        (d / "knowledge/external.json").write_text(json.dumps(ext, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"   문단 {len(chunks)} (충돌 표시 {sum(x['conflict'] for x in chunks)}), 대조에 쓴 문단 {n}, 제안 {len(sug)}", flush=True)
        for s in sug:
            print(f"   [{s['vs_expert']:12s}|{s['kind']:12s}|{s['step_order']}] {s['text'][:80]}"
                  + (f"  ⚠ {s['conflict_note'][:70]}" if s["vs_expert"] == "conflict" else ""), flush=True)


if __name__ == "__main__":
    main()
