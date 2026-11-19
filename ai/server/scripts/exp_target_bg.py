"""E33 — "여기" 상자가 물체 옆에 그려지는 문제 (2026-11-18 휴대폰 시연).

원인 가설: 전수자와 수행자가 같은 무늬 배경(나무 바닥)에 있으면 SIFT 변환이 물체가 아니라 바닥에 맞는다.
   → 상자가 '전수자 영상에서 물체가 있던 바닥 자리'로 옮겨진다.
대책: RANSAC 대응점 중 참고 장면의 작업 위치 상자 안에 있는 점(on_target)이 min_on_target 이상일 때만 SIFT 결과를 쓴다.
     모자라면 다음 단계(DINOv2 → 국소 SIFT → 물체 단위)로 넘어간다.

세트
  live / live_shift / live_shift2 : E26 (같은 영상 다른 시각 54장 + 시점 변형, 사람 정답)
  phone                           : 2026-11-18 iPhone 시연 버즈 s01~s03 80장 (정답 = GDINO 'earbuds case' 최고 점수 상자, 눈으로 확인)

  ai/.venv/Scripts/python server/scripts/exp_target_bg.py [--gt-only] [--thr 0,4,6,8,10]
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
PHONES = {"phone": AI / "server/runs/sessions_20261118_211323",        # 오늘 시연 (전수자와 같은 나무 바닥)
          "phone_1116": AI / "server/runs/sessions_20261116_231733",   # 13라운드 실기기 (침대·다른 바닥)
          "phone_1115": AI / "server/runs/sessions_20261115_213223"}
RES = AI / "server/runs/e33_target_bg"


def phone_items():
    out = []
    for name, d in PHONES.items():
        ev = [json.loads(line) for line in open(d / "events.jsonl", encoding="utf-8")]
        out += [{"set": name, "id": f"{name}/{Path(e['frame_file']).stem}", "file": d / e["frame_file"], "step": e["step_id"]}
                for e in ev if e.get("frame_file") and e["step_id"] in ("s01", "s02", "s03") and (d / e["frame_file"]).is_file()
                and not (name == "phone_1116" and e.get("session_id") == "s2")]   # 1116 s2 = 네스프레소 레슨
    return out


def phone_gt(items, det):
    """케이스 위치 정답: GDINO 최고 점수 상자 (점수 0.3 미만이면 '안 보임' = None). 그림으로 눈 확인."""
    from PIL import Image, ImageDraw
    gt, sheet = {}, []
    for it in items:
        im = Image.open(it["file"]).convert("RGB")
        dets, _ = det.detect(im, ["earbuds case"])
        best = max(dets, key=lambda d: d.score) if dets else None
        W, H = im.size
        if best is not None and best.score >= 0.3:
            x0, y0, x1, y1 = best.box
            gt[it["id"]] = [x0 / W, y0 / H, x1 / W, y1 / H]
        else:
            gt[it["id"]] = None
        t = im.resize((148, 320))
        d = ImageDraw.Draw(t)
        if gt[it["id"]]:
            b = gt[it["id"]]
            d.rectangle([b[0] * 148, b[1] * 320, b[2] * 148, b[3] * 320], outline=(255, 0, 0), width=3)
        sheet.append(t)
    cols = 16
    S = Image.new("RGB", (148 * cols, 320 * ((len(sheet) + cols - 1) // cols)))
    for i, t in enumerate(sheet):
        S.paste(t, ((i % cols) * 148, (i // cols) * 320))
    S.save(RES / "phone_gt_sheet.jpg", quality=80)
    return gt


def main():
    RES.mkdir(parents=True, exist_ok=True)
    thrs = [int(x) for x in (sys.argv[sys.argv.index("--thr") + 1].split(",") if "--thr" in sys.argv else ["0", "4", "6", "8", "10"])]
    from PIL import Image
    from whatnext.app import WhatNextApp
    from whatnext.fewshot import DinoEmbedder
    from whatnext.gdino_detector import GroundingDinoDetector
    from whatnext.store import Store
    from whatnext.target_match import ObjectStage, ReferenceRegionMatcher
    det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
    pitems = phone_items()
    gt_path = RES / "phone_gt.json"
    pgt = json.loads(gt_path.read_text(encoding="utf-8")) if gt_path.exists() else {}
    pgt = {(k if "/" in k else f"phone/{k}"): v for k, v in pgt.items()}
    todo = [it for it in pitems if it["id"] not in pgt or "--regt" in sys.argv]
    if todo:
        pgt.update(phone_gt(todo, det))
        gt_path.write_text(json.dumps(pgt, indent=1), encoding="utf-8")
    print("phone gt:", sum(v is not None for v in pgt.values()), "/", len(pgt))
    if "--gt-only" in sys.argv:
        return

    items = json.loads((OUT / "items.json").read_text(encoding="utf-8"))
    gt = json.loads((OUT / "gt.json").read_text(encoding="utf-8"))
    store = Store(Path(tempfile.mkdtemp(prefix="wn_e33_")))
    for sid in SKILLS:
        store.import_skill_dir(AI / "server/data/store/skills" / sid)
    dino = DinoEmbedder(AI / "models/dinov2-base")
    matcher = ReferenceRegionMatcher(dino.model, object_stage=ObjectStage(det, dino))
    app = WhatNextApp(store, check_service=None, target_matcher=matcher)
    for sid in SKILLS:
        if (store.read_json(sid, "skill.json") or {}).get("status") != "approved":
            app.approve(sid, {"criteria_confirmed": True, "selftest": False})
    app.reload_skills()

    cases = []                                         # (set, sid, step, jpg, gt, id)
    for it in items:
        if it["kind"] != "live":
            continue
        jpg = (OUT / "img" / f"{it['id']}.jpg").read_bytes()
        cases.append(("live", it["sid"], it["step"], jpg, gt.get(it["id"]), it["id"]))
        im = Image.open(io.BytesIO(jpg)).convert("RGB")
        im.thumbnail((896, 896))
        for kind in ("shift", "shift2"):
            w, g2 = warp(im, gt.get(it["id"]), kind)
            b = io.BytesIO()
            w.save(b, "JPEG", quality=88)
            cases.append((f"live_{kind}", it["sid"], it["step"], b.getvalue(), g2, it["id"]))
    for it in pitems:
        cases.append((it["set"], "buds_auto", it["step"], it["file"].read_bytes(), pgt.get(it["id"]), it["id"]))

    summary, allrows = {}, []
    for thr in thrs:
        matcher.min_on_target = thr
        rows, lat = [], []
        for setname, sid, step, jpg, g, cid in cases:
            sess = app.performer.start_session(sid)
            while sess.current_step.step_id != step:
                sess.next()
            t0 = time.perf_counter()
            r = sess.locate(jpg)
            lat.append((time.perf_counter() - t0) * 1000)
            tr = (r.get("guidance") or {}).get("target_region")
            box = [tr["x"], tr["y"], tr["x"] + tr["width"], tr["y"] + tr["height"]] if tr else None
            m = r.get("match") or {}
            rows.append({"thr": thr, "set": setname, "id": cid, "step": step, "judge": judge(box, g), "method": m.get("method"),
                         "on_target": m.get("on_target"), "inliers": m.get("inliers"), "box": box})
        s = {}
        for st in ("live", "live_shift", "live_shift2", *PHONES):
            R = [r for r in rows if r["set"] == st]
            c = {k: sum(r["judge"] == k for r in R) for k in ("hit", "wrong", "abstain")}
            c["precision"] = round(c["hit"] / max(1, c["hit"] + c["wrong"]), 3)
            c["methods"] = {mm: sum(r["method"] == mm for r in R) for mm in ("sift_homography", "dino_patch", "sift_local", "object_match")}
            s[st] = c
        s["latency_ms"] = {"p50": round(statistics.median(lat)), "p95": round(sorted(lat)[int(len(lat) * 0.95) - 1])}
        summary[thr] = s
        allrows += rows
        print("thr", thr, json.dumps(s, ensure_ascii=False))
    (RES / "eval.json").write_text(json.dumps({"summary": summary, "rows": allrows}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
