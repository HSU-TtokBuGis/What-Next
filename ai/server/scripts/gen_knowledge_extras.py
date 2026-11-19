"""기존 Skill에 용어 사전·FAQ 초안을 만든다 (새 Skill은 전수자 파이프라인 Stage가 만든다).

  ai/.venv/Scripts/python server/scripts/gen_knowledge_extras.py --skills nespresso_auto dyson_auto buds_auto printer_auto [--llm qwen8b|gemini:<m>]

결과: data/store/skills/<id>/knowledge/glossary.json, faq_draft.json (FAQ는 전수자 승인 전에는 Q&A 근거가 아니다)
"""

import argparse
import json
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_server  # noqa: E402
from whatnext.expert.knowledge_extras import generate_faq_draft, generate_glossary  # noqa: E402
from whatnext.llm import GeminiClient, OpenAICompatClient  # noqa: E402

STORE = AI / "server/data/store/skills"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skills", nargs="+", required=True)
    ap.add_argument("--llm", default="qwen8b")
    a = ap.parse_args()
    srv = None
    if a.llm == "qwen8b":
        client = OpenAICompatClient(model_server.url("qwen3-vl-8b"), model="qwen3-vl-8b", timeout_s=300)
        if not client.health():
            srv = model_server.start("qwen3-vl-8b", AI / "server/runs/extras_qwen8b.log")
            model_server.wait_ready("qwen3-vl-8b", srv)
    else:
        client = GeminiClient(a.llm.split(":", 1)[1], min_interval_s=4.5, retries=6, timeout_s=120)
    try:
        for sid in a.skills:
            d = STORE / sid
            proc = json.loads((d / "procedure.json").read_text(encoding="utf-8"))
            tr = json.loads((d / "knowledge/transcript.json").read_text(encoding="utf-8"))
            t0 = time.time()
            g = generate_glossary(client, tr, proc)
            f = generate_faq_draft(client, tr, proc)
            g["model"] = f["model"] = getattr(client, "name", a.llm)
            (d / "knowledge/glossary.json").write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
            (d / "knowledge/faq_draft.json").write_text(json.dumps(f, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"## {sid} ({time.time() - t0:.0f}s) 용어 {len(g['terms'])}개 (지어낸 용어 제거 {len(g['dropped_not_in_speech'])}), "
                  f"FAQ {len(f['faqs'])}개 (근거 불일치 제거 {len(f['dropped_unsupported'])})", flush=True)
            for t in g["terms"]:
                print("   ", t["term"], "←", ", ".join(t["aliases"]), flush=True)
            for x in f["faqs"]:
                print(f"   Q {x['question']}  A {x['answer'][:70]}  (sup {x['support']})", flush=True)
    finally:
        if srv is not None:
            srv.terminate()


if __name__ == "__main__":
    main()
