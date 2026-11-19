"""E10 — 실시간성 벤치마크 (실제 모델, 앱 계층 그대로): 판정 유형별 지연 p50/p90/max, 2초 충족률, 예열 효과.

  ai/.venv/Scripts/python server/scripts/bench_latency.py [--n 15]

측정 대상 (요청 → 응답, 서버 내부 시간 = result.latency_ms)
  spatial_relation   prototype s01 (GDINO)
  focus_area_choice  prototype s04 (GDINO + d1 crop)
  criteria_choice    자동 생성 Skill 첫 AI_ASSIST Step (d1 전체 frame)
  temporal_roi       synthetic 12-frame window (GDINO + 위상상관) — 자동 Skill에 temporal spec이 없으면 prototype 기반 임시 spec
  qa                 근거 Q&A (d1 판정 + Qwen3.5-2B)
"""

import argparse
import base64
import io
import json
import statistics
import sys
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

IMG = AI / "server/data/benchmark/static_spatial_v1/images"


def stats(xs):
    xs = sorted(xs)
    return {"n": len(xs), "p50": round(statistics.median(xs), 1), "p90": round(xs[int(0.9 * (len(xs) - 1))], 1),
            "max": round(xs[-1], 1), "within_2s": round(sum(x <= 2000 for x in xs) / len(xs), 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=15)
    ap.add_argument("--auto-skill", default="nespresso_auto")
    a = ap.parse_args()
    out = AI / "server/runs" / time.strftime("exp_e10_latency_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    procs = []
    for name in ("d1-2b", "qwen3.5-2b"):
        if not OpenAICompatClient(model_server.url(name)).health():
            procs.append(model_server.start(name, out / f"{name}.log"))
            model_server.wait_ready(name, procs[-1])
    try:
        det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
        check = build_real_check_service(SpecRegistry([]), detector=det)
        store = Store(out / "store")
        if (AI / "server/data/store/skills" / a.auto_skill).is_dir():
            store.import_skill_dir(AI / "server/data/store/skills" / a.auto_skill)
            from whatnext.expert.review import approve_skill
            approve_skill(store, a.auto_skill, criteria_confirmed=True)
        app = WhatNextApp(store, check_service=check, qa_llm=OpenAICompatClient(model_server.url("qwen3.5-2b"), timeout_s=8),
                          qa_verifier=D1Answerability(D1ServerClient(timeout_s=2)),
                          legacy_skill_files=sorted((AI / "server/data/skills").glob("*.json")))
        res = {}

        def run_checks(name, skill_id, step_idx, frame_fn, n):
            sess = app.performer.start_session(skill_id)
            for _ in range(step_idx):
                sess.next()
            first = None
            lat = []
            for k in range(n):
                r = sess.request_check(frame_fn(k))
                if first is None:
                    first = r["latency_ms"]
                lat.append(r["latency_ms"])
            res[name] = {"first_ms": first, **stats(lat[1:] or lat), "verifier": sess.current_step.strategy,
                         "timing_example": (r.get("evidence") or {}).get("timing_ms")}
            print(name, res[name], flush=True)

        photos = sorted(IMG.glob("s01_*.jpg"))
        res["cold_note"] = "첫 호출(first_ms)은 예열 전 값"
        run_checks("spatial_relation(s01)", "nespresso_coffee", 0, lambda k: photos[k % len(photos)].read_bytes(), a.n)
        warm = app.warmup()
        res["warmup"] = warm
        s04 = sorted(IMG.glob("s04_*.jpg"))
        run_checks("focus_area_choice(s04)", "nespresso_coffee", 3, lambda k: s04[k % len(s04)].read_bytes(), a.n)
        if a.auto_skill in app.performer.skills:
            sk = app.performer.skills[a.auto_skill]
            idx = next((i for i, s in enumerate(sk.steps) if s.strategy == "criteria_choice"), None)
            if idx is not None:
                run_checks("criteria_choice(auto)", a.auto_skill, idx, lambda k: photos[k % len(photos)].read_bytes(), a.n)
            tidx = next((i for i, s in enumerate(sk.steps) if s.strategy == "temporal_roi"), None)
            if tidx is not None:
                fr = [photos[0].read_bytes()] * 12
                run_checks("temporal_roi(auto)", a.auto_skill, tidx, lambda k: fr, max(4, a.n // 3))
        qs = ["컵은 어디에 놓아요?", "레버는 어느 방향으로 돌려야 열려요?", "캡슐 수거함은 얼마나 자주 비워요?", "다음 단계는 뭐예요?"]
        lat = []
        for k in range(a.n):
            r = app.qa.ask("nespresso_coffee", "s01", qs[k % len(qs)])
            lat.append(r["latency_ms"])
        res["qa"] = stats(lat)
        print("qa", res["qa"], flush=True)
    finally:
        for p in procs:
            p.terminate()
    (out / "latency.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("→", out)


if __name__ == "__main__":
    main()
