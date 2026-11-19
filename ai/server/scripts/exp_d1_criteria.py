"""E27c — d1 criteria_choice: 원래 완료 기준 vs 고친 기준(apply_core_criteria.py, 지시문의 변화 하나·시점 표현 없음).

같은 화면(E27b rows: 완료 직후 / 아직 안 함 / 동작 중 × 시점 none·shift·shift2·phone)에 d1을 돌려
COMPLETE(p ≥ 0.8) 비율과 p ≥ 0.6(튜토리얼 '다 했어요' 후보 기준)을 비교한다.

  ai/.venv/Scripts/python server/scripts/exp_d1_criteria.py --rows server/runs/e27_pair_.../rows.json --old-proc server/runs/backup_criteria_...
"""

import argparse
import io
import json
import sys
import tempfile
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_server  # noqa: E402
from exp_pair_verify import VIEWS  # noqa: E402
from exp_stream_walk import FPS, extract  # noqa: E402
from exp_multi_object import GT  # noqa: E402


def build_app(old_dir, sids, det):
    from whatnext.app import WhatNextApp
    from whatnext.performer import build_real_check_service
    from whatnext.store import Store
    from whatnext.verifiers.router import SpecRegistry
    store = Store(Path(tempfile.mkdtemp(prefix="wn_e27c_")))
    for sid in sids:
        store.import_skill_dir(AI / "server/data/store/skills" / sid)
        if old_dir is not None:                                    # 원래 기준 (백업한 procedure.json)
            store.write_json(sid, "procedure.json", json.loads((old_dir / sid / "procedure.json").read_text(encoding="utf-8")))
    app = WhatNextApp(store, check_service=build_real_check_service(SpecRegistry([]), detector=det))
    for sid in sids:
        app.approve(sid, {"criteria_confirmed": True, "selftest": False})
    return app


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", required=True)
    ap.add_argument("--old-proc", required=True)
    a = ap.parse_args()
    from whatnext.gdino_detector import GroundingDinoDetector
    from whatnext.llm import OpenAICompatClient
    rows = json.loads(Path(a.rows).read_text(encoding="utf-8"))
    out = AI / "server/runs" / time.strftime("e27c_d1_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    proc = None
    if not OpenAICompatClient(model_server.url("d1-2b")).health():
        proc = model_server.start("d1-2b", out / "d1.log")
        model_server.wait_ready("d1-2b", proc)
    try:
        det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
        sids = sorted({r["skill"] for r in rows})
        apps = {"old": build_app(Path(a.old_proc), sids, det), "core": build_app(None, sids, det)}
        frames = {}
        for sid in sids:
            fd = AI / "server/runs/e25_frames" / sid
            frames[sid] = sorted(fd.glob("f*.jpg")) if fd.is_dir() and any(fd.glob("f*.jpg")) else extract(AI / GT[sid]["video"], fd)
        res = []
        for crit, app in apps.items():
            sess_of = {}
            for r in rows:
                sid, st = r["skill"], r["step"]
                key = (sid, st)
                if key not in sess_of:
                    s = app.performer.start_session(sid)
                    while s.view()["step"]["step_id"] != st:
                        if not s.next()["moved"]:
                            break
                    sess_of[key] = s
                s = sess_of[key]
                if not s.current_step.check_available or s.current_step.check_input != "frame":
                    continue
                fr = frames[sid]
                jpg = VIEWS[r["view"]](fr[min(len(fr) - 1, int(r["t"] * FPS))].read_bytes())
                c = s.request_check(jpg, {"step_id": st, "check_mode": "E27C"})
                ev = c.get("evidence") or {}
                res.append({"crit": crit, "skill": sid, "step": st, "view": r["view"], "label": r["label"], "t": r["t"],
                            "status": c["status"], "rule": ev.get("rule"), "choice": ev.get("choice"),
                            "p": ev.get("choice_probability"), "criterion": " / ".join(s.current_step.completion_criteria)})
            print(crit, "done", len(res), flush=True)
    finally:
        if proc is not None:
            proc.terminate()
    (out / "rows.json").write_text(json.dumps(res, ensure_ascii=False, indent=0), encoding="utf-8")
    lines = ["기준 | 판정 | 시점 | 완료 직후 | 아직 안 함 | 동작 중", "---|---|---|---|---|---"]
    for crit in ("old", "core"):
        for name, ok in (("COMPLETE(p≥0.8)", lambda x: x["status"] == "COMPLETE"),
                         ("complete 1순위 p≥0.6", lambda x: x["status"] == "COMPLETE" or
                          (x["rule"] in ("complete_low_probability", "complete_low_margin") and (x["p"] or 0) >= 0.6))):
            for v in ("none", "shift", "shift2", "phone", "all"):
                cells = []
                for lab in ("pos", "notdone", "during"):
                    xs = [x for x in res if x["crit"] == crit and x["label"] == lab and (v == "all" or x["view"] == v)]
                    cells.append(f"{sum(map(ok, xs))}/{len(xs)}")
                lines.append(f"{crit} | {name} | {v} | " + " | ".join(cells))
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print("out:", out)


if __name__ == "__main__":
    main()
