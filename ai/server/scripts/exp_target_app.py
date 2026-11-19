"""E26c — 앱 경로 검증: 수행자 세션 locate(REFERENCE_MATCH)로 실제 다른 시각 54장 + 시점 변형 → 맞음/잘못/안 그림, 지연.

  ai/.venv/Scripts/python server/scripts/exp_target_app.py
"""

import io
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp_target_eval import OUT, judge, warp  # noqa: E402

SKILLS = ["nespresso_auto", "dyson_auto", "buds_auto", "printer_auto"]


def main():
    from PIL import Image
    from whatnext.app import WhatNextApp
    from whatnext.fewshot import DinoEmbedder
    from whatnext.store import Store
    from whatnext.target_match import ReferenceRegionMatcher
    items = json.loads((OUT / "items.json").read_text(encoding="utf-8"))
    gt = json.loads((OUT / "gt.json").read_text(encoding="utf-8"))
    store = Store(Path(tempfile.mkdtemp(prefix="wn_e26_")))
    for sid in SKILLS:
        store.import_skill_dir(AI / "server/data/store/skills" / sid)
    dino = DinoEmbedder(AI / "models/dinov2-base")
    from whatnext.gdino_detector import GroundingDinoDetector
    from whatnext.target_match import ObjectStage
    obj = None
    if "--no-object" not in sys.argv:            # E31: 물체 단위 4단계 (서버 기본과 같게)
        obj = ObjectStage(GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2), dino)
    app = WhatNextApp(store, check_service=None, target_matcher=ReferenceRegionMatcher(dino.model, object_stage=obj))
    for sid in SKILLS:
        if (store.read_json(sid, 'skill.json') or {}).get('status') != 'approved':
            app.approve(sid, {'criteria_confirmed': True, 'selftest': False})
    app.reload_skills()
    rows, lat = [], []

    def run(sid, step, jpg, g, tag):
        sess = app.performer.start_session(sid)
        while sess.current_step.step_id != step:
            sess.next()
        t0 = time.perf_counter()
        r = sess.locate(jpg)
        lat.append((time.perf_counter() - t0) * 1000)
        tr = (r.get("guidance") or {}).get("target_region")
        box = [tr["x"], tr["y"], tr["x"] + tr["width"], tr["y"] + tr["height"]] if tr else None
        rows.append({"id": tag, "set": tag.split("|")[0], "judge": judge(box, g), "method": (r.get("match") or {}).get("method"),
                     "locatable": sess.current_step.target_locatable, "error": r.get("error")})

    for it in items:
        if it["kind"] != "live":
            continue
        jpg = (OUT / "img" / f"{it['id']}.jpg").read_bytes()
        run(it["sid"], it["step"], jpg, gt.get(it["id"]), f"live|{it['id']}")
        im = Image.open(io.BytesIO(jpg)).convert("RGB")
        im.thumbnail((896, 896))
        for kind in ("shift", "shift2"):         # 수행자 화면을 다시 다른 시점으로 (정답도 같이 변형)
            w, g2 = warp(im, gt.get(it["id"]), kind)
            b = io.BytesIO()
            w.save(b, "JPEG", quality=88)
            run(it["sid"], it["step"], b.getvalue(), g2, f"live_{kind}|{it['id']}")
    out = {}
    for st in ("live", "live_shift", "live_shift2"):
        R = [r for r in rows if r["set"] == st]
        c = {k: sum(r["judge"] == k for r in R) for k in ("hit", "wrong", "abstain")}
        c["precision"] = round(c["hit"] / max(1, c["hit"] + c["wrong"]), 3)
        c["methods"] = {m: sum(r["method"] == m for r in R) for m in ("sift_homography", "dino_patch", "sift_local", "object_match")}
        out[st] = c
        print(st, c)
    out["latency_ms"] = {"p50": round(statistics.median(lat)), "p95": round(sorted(lat)[int(len(lat) * 0.95) - 1]), "n": len(lat)}
    out["errors"] = [r for r in rows if r["error"]][:5]
    print("latency", out["latency_ms"], "errors", len([r for r in rows if r["error"]]))
    (OUT / ("app_eval_e31.json" if obj is not None else "app_eval_e29.json")).write_text(json.dumps({"summary": out, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
