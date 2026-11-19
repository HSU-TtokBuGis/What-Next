"""실기기 테스트 기록 재생: 휴대폰에서 저장된 화면(--save-frames)을 앱 경로 그대로 다시 돌린다.

  ai/.venv/Scripts/python server/scripts/replay_session.py server/runs/sessions_YYYYMMDD_HHMMSS [--skill-of s1=buds_auto,...]

- "여기" 상자: 저장된 화면마다 PerformerSession.locate → 찾음/방법/지연. 결과를 그림(sheet)으로 그려 사람이 판정한다.
- 판정 기록 요약: Step별 자동 확인 횟수·통과(AI/직접)·d1 선택·자기 보정 규칙·지연 (모델 없이 events.jsonl로).
세션 → Skill: 기본은 기록의 step 구성으로 추정하지 못하므로 --skill-of로 준다 (없으면 lesson_learn 순서만 출력).
"""

import argparse
import collections
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))


def summary(ev):
    by = collections.defaultdict(lambda: {"auto": 0, "claim": 0, "complete": 0, "pass": None, "lat": [], "rules": collections.Counter()})
    for e in ev:
        k = (e.get("session_id"), e.get("step_id"))
        if e["type"] == "check":
            r = by[k]
            r["claim" if e.get("check_mode") == "LESSON_CLAIM" else "auto"] += 1
            r["complete"] += e.get("result") == "COMPLETE"
            if e.get("latency_ms") is not None:
                r["lat"].append(e["latency_ms"])
            r["rules"][(e.get("selfcal") or {}).get("rule") or e.get("rule")] += 1
        elif e.get("action") == "lesson_pass":
            by[k]["pass"] = e.get("kind")
    return by


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session")
    ap.add_argument("--skill-of", default="")
    ap.add_argument("--store", default=str(AI / "server/runs/mobile_store"))
    a = ap.parse_args()
    D = Path(a.session)
    ev = [json.loads(l) for l in open(D / "events.jsonl", encoding="utf-8")]
    print("== 판정 기록 요약 (세션, Step: 자동 확인 / 다 했어요 / COMPLETE / 통과 / 지연 p50)")
    for (sid, st), r in summary(ev).items():
        if sid is None:
            continue
        lat = round(statistics.median(r["lat"])) if r["lat"] else None
        print(f"  {sid} {st}: auto {r['auto']} / claim {r['claim']} / COMPLETE {r['complete']} / pass {r['pass']} / {lat} ms  {dict(r['rules'])}")
    skill_of = dict(x.split("=") for x in a.skill_of.split(",") if "=" in x)
    if not skill_of:
        return
    from whatnext.app import WhatNextApp
    from whatnext.fewshot import DinoEmbedder
    from whatnext.gdino_detector import GroundingDinoDetector
    from whatnext.store import Store
    from whatnext.target_match import ObjectStage, ReferenceRegionMatcher
    det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
    dino = DinoEmbedder(AI / "models/dinov2-base")
    store = Store(Path(tempfile.mkdtemp(prefix="wn_replay_")))
    for sk in set(skill_of.values()):
        store.import_skill_dir(Path(a.store) / "skills" / sk)
    app = WhatNextApp(store, check_service=None, target_matcher=ReferenceRegionMatcher(dino.model, object_stage=ObjectStage(det, dino)))
    app.reload_skills()
    rows, tiles = [], []
    for e in ev:
        f, sk = e.get("frame_file"), skill_of.get(e.get("session_id"))
        if not f or not sk:
            continue
        sess = app.performer.start_session(sk)
        while sess.current_step.step_id != e["step_id"] and sess.next()["moved"]:
            pass
        jpg = (D / f).read_bytes()
        t0 = time.perf_counter()
        r = sess.locate(jpg)
        ms = (time.perf_counter() - t0) * 1000
        tr = (r.get("guidance") or {}).get("target_region")
        rows.append({"frame": f, "skill": sk, "step": e["step_id"], "found": bool(tr), "method": (r.get("match") or {}).get("method"),
                     "ms": round(ms), "locatable": sess.current_step.target_locatable})
        im = Image.open(D / f).convert("RGB")
        im.thumbnail((240, 240))
        if tr:
            ImageDraw.Draw(im).rectangle([tr["x"] * im.width, tr["y"] * im.height, (tr["x"] + tr["width"]) * im.width,
                                          (tr["y"] + tr["height"]) * im.height], outline="red", width=4)
        tile = Image.new("RGB", (250, 270), "white")
        tile.paste(im, (5, 25))
        ImageDraw.Draw(tile).text((4, 4), f"{len(rows)} {sk[:6]} {e['step_id']} {rows[-1]['method'] or '-'}", fill="black")
        tiles.append(tile)
    cols = 6
    sheet = Image.new("RGB", (250 * cols, 270 * max(1, (len(tiles) + cols - 1) // cols)), "white")
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % cols) * 250, (i // cols) * 270))
    out = D / "replay"
    out.mkdir(exist_ok=True)
    sheet.save(out / "locate_sheet.jpg", quality=80)
    (out / "locate_rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")
    loc = [r for r in rows if r["locatable"]]
    print(f"== '여기' 상자: {sum(r['found'] for r in loc)}/{len(loc)}장 찾음, 방법 {dict(collections.Counter(r['method'] for r in loc))}, "
          f"지연 p50 {statistics.median([r['ms'] for r in loc]) if loc else 0:.0f} ms → {out / 'locate_sheet.jpg'}")


if __name__ == "__main__":
    main()
