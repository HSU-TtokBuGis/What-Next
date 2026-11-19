"""E13 — 큰 VLM(Qwen3-VL-8B)을 판정기로 쓰면 새 물체에서 판정이 되는가 (d1-2B는 E11에서 coverage 0/48, FC 2/48).

  ai/.venv/Scripts/python server/scripts/exp_8b_check_multi.py [--aug 3] [--policy 0.8]

E11과 같은 frame(정답 Step 완료 시각 = 양성, 시작 전 = 음성, + 같은 seed 증강)과 같은 자동 기준(store procedure)을 쓴다.
질문: 기준 문장 + 사진 → {"state": complete|not_complete|unsure, "confidence": 0–1}. COMPLETE = complete & conf ≥ policy.
"""

import argparse
import json
import random
import statistics
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_server  # noqa: E402
from exp_multi_object import GT, STORE, augment, match_steps  # noqa: E402
from whatnext.expert.media import frame_at  # noqa: E402
from whatnext.llm import OpenAICompatClient, complete_json  # noqa: E402

SCHEMA = {"type": "object", "properties": {"state": {"type": "string", "enum": ["complete", "not_complete", "unsure"]},
                                           "confidence": {"type": "number"}, "reason": {"type": "string"}},
          "required": ["state", "confidence", "reason"]}
PROMPT = """작업 지시: {instruction}
완료 기준: {criteria}

사진은 수행자의 휴대폰 카메라 화면이다. 지금 이 사진에서 완료 기준이 **이미 충족된 상태**인가?
- 기준의 모든 조건이 사진에서 분명히 보일 때만 complete.
- 작업 전이거나 조건 중 하나라도 보이지 않으면 not_complete. 판단할 수 없으면 unsure.
confidence는 그 판단의 확신(0–1). 짧은 이유. JSON만."""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skills", nargs="+", default=["dyson_auto", "buds_auto", "printer_auto"])
    ap.add_argument("--aug", type=int, default=3)
    ap.add_argument("--policy", type=float, default=0.8)
    a = ap.parse_args()
    rng = random.Random(7)
    out = AI / "server/runs" / time.strftime("exp_e13_8b_check_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    srv = None
    cl = OpenAICompatClient(model_server.url("qwen3-vl-8b"), model="qwen3-vl-8b", timeout_s=120, image_max_edge=640)
    if not cl.health():
        srv = model_server.start("qwen3-vl-8b", out / "qwen8b.log")
        model_server.wait_ready("qwen3-vl-8b", srv)
    rows, lat = [], []
    try:
        for sid in a.skills:
            proc = json.loads((STORE / sid / "procedure.json").read_text(encoding="utf-8"))
            skill = json.loads((STORE / sid / "skill.json").read_text(encoding="utf-8"))
            gts = {g["id"]: g for g in GT[sid]["steps"]}
            video = AI / GT[sid]["video"]
            for s, gid in zip(proc["steps"], match_steps(proc["steps"], GT[sid]["steps"])):
                cap = (skill["steps"].get(s["step_id"]) or {}).get("capability")
                if cap not in ("AI_ASSIST", "AUTO_VERIFY") or gid is None:
                    continue
                g = gts[gid]
                for kind, t in (("pos", g["complete_t"]), ("neg", max(0.3, g["t"][0] - 0.5))):
                    f = frame_at(video, t)
                    for k, v in enumerate([f] + [augment(f, rng) for _ in range(a.aug)]):
                        t0 = time.perf_counter()
                        try:
                            d = complete_json(cl, PROMPT.format(instruction=s["instruction"], criteria=" / ".join(s["criteria"]["complete"])),
                                              SCHEMA, images=[v], max_tokens=200)
                        except Exception as e:  # noqa: BLE001
                            d = {"state": "error", "confidence": 0, "reason": str(e)[:80]}
                        ms = (time.perf_counter() - t0) * 1000
                        lat.append(ms)
                        done = d.get("state") == "complete" and float(d.get("confidence") or 0) >= a.policy
                        rows.append({"skill": sid, "step": s["step_id"], "gt": gid, "kind": kind, "aug": k, "state": d.get("state"),
                                     "confidence": d.get("confidence"), "complete": done, "reason": d.get("reason"), "ms": round(ms)})
                        print(sid, s["step_id"], kind, k, d.get("state"), d.get("confidence"), f"{ms:.0f}ms", (d.get("reason") or "")[:50], flush=True)
    finally:
        if srv is not None:
            srv.terminate()
    summ = {}
    for sid in a.skills:
        r = [x for x in rows if x["skill"] == sid]
        pos, neg = [x for x in r if x["kind"] == "pos"], [x for x in r if x["kind"] == "neg"]
        summ[sid] = {"coverage": f"{sum(x['complete'] for x in pos)}/{len(pos)}", "false_complete": f"{sum(x['complete'] for x in neg)}/{len(neg)}"}
    summ["latency_ms"] = {"p50": round(statistics.median(lat)), "max": round(max(lat))} if lat else None
    summ["policy"] = a.policy
    print(json.dumps(summ, ensure_ascii=False, indent=1))
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    print("→", out)


if __name__ == "__main__":
    main()
