"""E18 — 8 GB GPU 권장 구성(gpu8: d1 + LFM3 두 모델 합의 + LFM3 Q&A)을 앱 계층 그대로 검증.

  ai/.venv/Scripts/python server/scripts/exp_gpu8_e2e.py [--no-second]

네스프레소 iPhone 104장(독립)을 nespresso_auto 세션의 해당 Step으로 request_check → coverage / FC / 지연(p50·max) / 2초 충족.
Q&A 지연, GPU 메모리(nvidia-smi)도 기록. --no-second면 d1 단독(현재 기본)과 비교.
"""

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_server  # noqa: E402
from whatnext.app import WhatNextApp  # noqa: E402
from whatnext.d1_verifier import D1ServerClient  # noqa: E402
from whatnext.gdino_detector import GroundingDinoDetector  # noqa: E402
from whatnext.llm import OpenAICompatClient  # noqa: E402
from whatnext.performer import build_real_check_service  # noqa: E402
from whatnext.qa import D1Answerability  # noqa: E402
from whatnext.store import Store  # noqa: E402
from whatnext.verifiers.router import SpecRegistry  # noqa: E402
from whatnext.verifiers.second_opinion import SecondOpinionVLM  # noqa: E402


def gpu_mem():
    try:
        return subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader"],
                              capture_output=True, text=True).stdout.strip()
    except Exception:  # noqa: BLE001
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-second", action="store_true")
    a = ap.parse_args()
    out = AI / "server/runs" / time.strftime(f"exp_e18_gpu8{'_d1only' if a.no_second else ''}_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    items = [i for i in json.loads((AI / "server/runs/e15_bench/manifest.json").read_text(encoding="utf-8"))
             if i["set"] == "nespresso_iphone"]
    procs = []
    names = ["d1-2b"] + ([] if a.no_second else ["lfm3-vl-2b"])
    for n in names:
        if not OpenAICompatClient(model_server.url(n)).health():
            procs.append(model_server.start(n, out / f"{n}.log"))
            model_server.wait_ready(n, procs[-1])
    try:
        det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
        second = None if a.no_second else SecondOpinionVLM(OpenAICompatClient(model_server.url("lfm3-vl-2b"), model="lfm3-vl-2b",
                                                                                timeout_s=1.5, image_max_edge=768))
        store = Store(Path(tempfile.mkdtemp(prefix="wn_e18_")))
        store.import_skill_dir(AI / "server/data/store/skills/nespresso_auto")
        sk = store.read_json("nespresso_auto", "skill.json")
        sk["status"] = "draft"
        sk.get("review", {}).pop("selftest", None)
        store.write_json("nespresso_auto", "skill.json", sk)
        app = WhatNextApp(store, check_service=build_real_check_service(SpecRegistry([]), detector=det, second_opinion=second),
                          qa_llm=OpenAICompatClient(model_server.url("lfm3-vl-2b" if not a.no_second else "d1-2b"), timeout_s=8)
                          if not a.no_second else None,
                          qa_verifier=D1Answerability(D1ServerClient(timeout_s=2)))
        appr = app.approve("nespresso_auto", {"criteria_confirmed": True, "approver": "e18"})
        print("selftest vetoed:", (appr.get("selftest") or {}).get("vetoed"), flush=True)
        print("warmup", app.warmup(), flush=True)
        skill = app.performer.skills["nespresso_auto"]
        idx = {s.step_id: i for i, s in enumerate(skill.steps)}
        rows = []
        for it in items:
            sess = app.performer.start_session("nespresso_auto")
            for _ in range(idx[it["step"]]):
                sess.next()
            r = sess.request_check((AI / "server/runs/e15_bench/data" / it["file"]).read_bytes())
            ev = r.get("evidence") or {}
            rows.append({"id": it["id"], "step": it["step"], "pos": it["pos"], "status": r["status"], "ui": (r.get("ui") or {}).get("state"),
                         "rule": ev.get("rule"), "latency_ms": r.get("latency_ms"), "timing": ev.get("timing_ms"),
                         "capability": r.get("capability")})
        P = [x for x in rows if x["pos"]]
        N = [x for x in rows if not x["pos"]]
        lat = [x["latency_ms"] for x in rows if x["latency_ms"] is not None]
        qa_lat = []
        for q in ("컵은 어디에 놓아요?", "레버는 어느 방향으로 돌려요?", "캡슐 수거함은 얼마나 자주 비워요?", "버튼은 언제 눌러요?"):
            qa_lat.append(app.qa.ask("nespresso_auto", "s01", q)["latency_ms"])
        summ = {"config": "d1 only" if a.no_second else "gpu8: d1 + LFM3 (합의) + LFM3 Q&A",
                "coverage": f"{sum(x['status'] == 'COMPLETE' for x in P)}/{len(P)}",
                "false_complete": f"{sum(x['status'] == 'COMPLETE' for x in N)}/{len(N)}",
                "consensus_hits": sum(x["rule"] == "consensus_d1_top1_and_second_vlm" for x in rows),
                "check_latency_ms": {"p50": round(statistics.median(lat)), "max": round(max(lat)),
                                     "within_2s": round(sum(v <= 2000 for v in lat) / len(lat), 3)},
                "qa_latency_ms": {"p50": round(statistics.median(qa_lat)), "max": round(max(qa_lat))},
                "gpu_memory": gpu_mem(), "selftest_vetoed": (appr.get("selftest") or {}).get("vetoed")}
        print(json.dumps(summ, ensure_ascii=False, indent=1), flush=True)
        (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        (out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
        print("→", out)
    finally:
        for p in procs:
            p.terminate()


if __name__ == "__main__":
    main()
