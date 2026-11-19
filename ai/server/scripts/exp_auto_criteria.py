"""E9 — AI가 만든 Step 기준 문구로 수행자 사진을 판정하면, 사람이 쓴 기준(v2)과 비교해 얼마나 정확한가 (end-to-end 정확도).

  ai/.venv/Scripts/python server/scripts/exp_auto_criteria.py --skill nespresso_auto

같은 iPhone 사진, 같은 판정기(d1-2B, 전체 frame, p(complete) ≥ 0.80)에서 Step 지시문·완료 기준만 바꾼다.
  human : v2 Procedure (사람이 변환·검토)       auto : 전수자 파이프라인 초안 (store skill)
짝짓기: v2 Step의 영상 구간과 가장 많이 겹치는 auto Step (출력해서 확인한다).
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
from exp_reference_compare import samples  # noqa: E402
from exp_selfcal import CHOICES, Scorer, p_complete  # noqa: E402
from whatnext.d1_verifier import D1ServerClient  # noqa: E402
from whatnext.llm import OpenAICompatClient  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers.choice_models import D1ChoiceModel  # noqa: E402

STEPS = ("s01", "s02", "s04", "s05")


def overlap(a, b):
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", default="nespresso_auto")
    a = ap.parse_args()
    out = AI / "server/runs" / time.strftime(f"exp_e9_auto_criteria_{a.skill}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    human = load_procedure(AI / "server/data/procedures/nespresso_coffee.v2.json")
    auto = load_procedure(AI / "server/data/store/skills" / a.skill / "procedure.json")
    pairs = {}
    for sid in STEPS:
        h = human.step(sid)
        best = max(auto.steps, key=lambda s: overlap(s.evidence["observation_range"], h.evidence["observation_range"]))
        pairs[sid] = best
        print(f"{sid} '{h.instruction}' / {h.criteria.complete}\n  ↔ {best.step_id} '{best.instruction}' / {best.criteria.complete}", flush=True)
    srv = None
    if not OpenAICompatClient(model_server.url("d1-2b")).health():
        srv = model_server.start("d1-2b", out / "d1.log")
        model_server.wait_ready("d1-2b", srv)
    sc = Scorer(None, D1ChoiceModel(D1ServerClient(timeout_s=20)))
    test = [s for s in samples() if s["step"] in STEPS and s.get("viewpoint") != "expert_video" and not s.get("derived")
            and "expert" not in str(s["path"]).replace("\\", "/").split("/")[-3]]
    rows = []
    try:
        for s in test:
            ph = p_complete(sc.p_full(human.step(s["step"]), str(s["path"])))
            pa = p_complete(sc.p_full(pairs[s["step"]], str(s["path"])))
            rows.append({"id": s["id"], "step": s["step"], "pos": s["pos"], "p_human": ph, "p_auto": pa,
                         "human": ph >= 0.80, "auto": pa >= 0.80})
    finally:
        if srv is not None:
            srv.terminate()
    summ = {"pairs": {k: {"auto_step": v.step_id, "auto_instruction": v.instruction, "auto_complete": list(v.criteria.complete),
                          "human_instruction": human.step(k).instruction, "human_complete": list(human.step(k).criteria.complete)}
                      for k, v in pairs.items()}}
    for cond in ("human", "auto"):
        per = {}
        for r in rows:
            d = per.setdefault(r["step"], {"TP": 0, "pos": 0, "FC": 0, "neg": 0})
            key = "pos" if r["pos"] else "neg"
            d[key] += 1
            if r[cond]:
                d["TP" if r["pos"] else "FC"] += 1
        summ[cond] = {"per_step": per, "total": {k: sum(v[k] for v in per.values()) for k in ("TP", "pos", "FC", "neg")}}
        print(cond, summ[cond]["total"], {k: f"{v['TP']}/{v['pos']} FC {v['FC']}/{v['neg']}" for k, v in per.items()}, flush=True)
    summ["agreement"] = round(sum(r["human"] == r["auto"] for r in rows) / len(rows), 3)
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    print("agreement", summ["agreement"], "→", out)


if __name__ == "__main__":
    main()
