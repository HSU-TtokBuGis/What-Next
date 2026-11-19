"""E3b — 더 큰 범용 VLM(Qwen3-VL-8B Q4)이면 장비별 튜닝 없이 완료 판정이 되는가 (정확도 + RTX 3050 지연).

  ai/.venv/Scripts/python server/scripts/exp_qwen8b_check.py

E3와 같은 샘플 정의(exp_reference_compare.samples)에서 set·Step별 양성 최대 10 + 음성 최대 10 (고정 seed 순서).
조건 A criteria / B reference(전수자 완료 장면 + 현재). 출력은 JSON choice 1개 (생성형이라 확률 없음 → choice 그대로).
"""

import json
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_server  # noqa: E402
from exp_reference_compare import REF_DIR, samples  # noqa: E402
from whatnext.llm import OpenAICompatClient, complete_json  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers.reference_compare import DEFAULT_CHOICES, build_state  # noqa: E402

SCHEMA = {"type": "object", "properties": {"choice": {"type": "string", "enum": [c["id"] for c in DEFAULT_CHOICES]}},
          "required": ["choice"]}
EV = {c["id"]: c["evidence"] for c in DEFAULT_CHOICES}


def subset(ss, k=10):
    out, cnt = [], {}
    for s in ss:
        key = (s["set"], s["step"], s["pos"])
        if cnt.get(key, 0) < k:
            cnt[key] = cnt.get(key, 0) + 1
            out.append(s)
    return out


def main():
    out = AI / "server/runs" / time.strftime("exp_e3b_qwen8b_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    proc = load_procedure(AI / "server/data/procedures/nespresso_coffee.v2.json")
    srv = model_server.start("qwen3-vl-8b", out / "llama_server.log")
    rows = []
    try:
        print(f"ready {model_server.wait_ready('qwen3-vl-8b', srv):.1f}s", flush=True)
        client = OpenAICompatClient(model_server.url("qwen3-vl-8b"), timeout_s=120, image_max_edge=768)
        ss = subset(samples())
        for i, s in enumerate(ss):
            step = proc.step(s["step"])
            opts = "\n".join(f"- {c['id']}: {c['description']}" for c in DEFAULT_CHOICES)
            row = {k: (str(v) if isinstance(v, Path) else v) for k, v in s.items()}
            for cond in ("A_criteria", "B_reference"):
                if cond == "A_criteria":
                    state = f"작업 단계: {step.instruction}\n완료 기준: {' / '.join(step.criteria.complete)}\n사진은 지금 수행자 카메라 화면이다."
                    imgs = [str(s["path"])]
                    o = opts.replace("마지막 사진(현재 화면)", "사진").replace("마지막 사진", "사진")
                else:
                    state, imgs, o = build_state(step, 1), [str(REF_DIR / f"{s['step']}.jpg"), str(s["path"])], opts
                t0 = time.perf_counter()
                try:
                    d = complete_json(client, f"{state}\n\n선택지:\n{o}\n\n가장 잘 맞는 선택지 id 하나를 JSON으로 답한다.",
                                      SCHEMA, images=imgs, max_tokens=32)
                    row[cond] = {"label": EV.get(d.get("choice"), "ERROR"), "choice": d.get("choice"),
                                 "ms": round((time.perf_counter() - t0) * 1000, 1)}
                except Exception as e:
                    row[cond] = {"label": "ERROR", "error": f"{type(e).__name__}: {e}"[:200]}
            rows.append(row)
            if i % 10 == 0:
                print(i, len(ss), row["id"], row["A_criteria"], row["B_reference"], flush=True)
    finally:
        srv.terminate()
    from exp_reference_compare import summarize
    summ = summarize(rows)
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({c: {"total": v["total"], "p50": v["latency_ms_p50"], "p90": v["latency_ms_p90"]} for c, v in summ.items()}))
    print("→", out)


if __name__ == "__main__":
    main()
