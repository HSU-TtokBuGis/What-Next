"""E20 — 장비 인식 고도화: 다각도 등록(전수자 영상 전체) + DINOv2 crop 특징. 4개 Skill.

  ai/.venv/Scripts/python server/scripts/exp_recognition_mv.py

테스트: (1) 각 영상의 정답 Step 중간 시각 frame + 증강 1 (E11과 같은 방식) — 등록 frame은 테스트 시각 ±2초를 제외해 고른다
        (2) 네스프레소 iPhone 104장 (독립: 다른 날·다른 시점·다른 카메라) → 정답 nespresso_auto
변형: A 현재(참고 장면만·색) / B +다각도 등록(색) / C B + DINOv2 (가중 0.5) / D 다각도 + DINOv2만
"""

import json
import random
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp_multi_object import GT, STORE, augment  # noqa: E402
from whatnext.expert.media import frame_at, probe  # noqa: E402
from whatnext.expert.recog_enroll import enroll_views  # noqa: E402
from whatnext.fewshot import DinoEmbedder  # noqa: E402
from whatnext.gdino_detector import GroundingDinoDetector  # noqa: E402
from whatnext.recognition import SkillRecognizer, primary_label  # noqa: E402

SKILLS = ("nespresso_auto", "dyson_auto", "buds_auto", "printer_auto")


def main():
    out = AI / "server/runs" / time.strftime("exp_e20_recognition_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    rng = random.Random(11)
    det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
    emb = DinoEmbedder(AI / "models/dinov2-small")
    tests, enroll = [], {}
    for sid in SKILLS:
        skill = json.loads((STORE / sid / "skill.json").read_text(encoding="utf-8"))
        video = AI / GT[sid]["video"]
        dur = probe(video)["duration"]
        ts = [sum(g["t"]) / 2 for g in GT[sid]["steps"]]
        for t in ts:
            f = frame_at(video, t)
            tests += [(sid, "video", f), (sid, "video", augment(f, rng))]
        label = primary_label(skill.get("equipment_en"))
        views = enroll_views(video, label, det, lambda t: frame_at(video, t), dur, every=3.0, exclude=[(t - 2, t + 2) for t in ts])
        vdir = out / "views" / sid
        vdir.mkdir(parents=True)
        paths = []
        for i, (t, jpg, sc) in enumerate(views):
            p = vdir / f"v{i:02d}.jpg"
            p.write_bytes(jpg)
            paths.append(p)
        enroll[sid] = {"label": label, "title": skill.get("title"), "refs": sorted((STORE / sid / "reference_frames").glob("*.jpg")),
                       "views": paths}
        print(sid, label, "다각도 등록", len(paths), "장", flush=True)
    items = json.loads((AI / "server/runs/e15_bench/manifest.json").read_text(encoding="utf-8"))
    for it in items:
        if it["set"] == "nespresso_iphone":
            tests.append(("nespresso_auto", "iphone", (AI / "server/runs/e15_bench/data" / it["file"]).read_bytes()))
    variants = {"A_current_color": dict(views=False, embedder=None, w=0.0),
                "B_multiview_color": dict(views=True, embedder=None, w=0.0),
                "C_multiview_color+dino": dict(views=True, embedder=emb, w=0.5),
                "D_multiview_dino": dict(views=True, embedder=emb, w=1.0)}
    report = {}
    for name, v in variants.items():
        rec = SkillRecognizer(det, embedder=v["embedder"], w_dino=v["w"])
        for sid, e in enroll.items():
            rec.add_skill(sid, e["title"], e["label"], e["refs"], crop_paths=e["views"] if v["views"] else ())
        res = {}
        for sid, kind, img in tests:
            r = rec.recognize(img)
            got = r["skill_id"] or ("AMBIGUOUS" if r["ambiguous"] else "NONE")
            key = f"{sid}/{kind}"
            res.setdefault(key, {"correct": 0, "wrong": 0, "none": 0, "n": 0, "wrong_as": {}})
            res[key]["n"] += 1
            if got == sid:
                res[key]["correct"] += 1
            elif got in ("NONE", "AMBIGUOUS"):
                res[key]["none"] += 1
            else:
                res[key]["wrong"] += 1
                res[key]["wrong_as"][got] = res[key]["wrong_as"].get(got, 0) + 1
        report[name] = res
        tot = {k: sum(x[k] for x in res.values()) for k in ("correct", "wrong", "none", "n")}
        print(f"== {name}: 정답 {tot['correct']}/{tot['n']} 오인식 {tot['wrong']} 보류 {tot['none']}", flush=True)
        for k, x in res.items():
            print(f"   {k:22s} {x['correct']}/{x['n']} 오인식 {x['wrong']} {x['wrong_as']} 보류 {x['none']}", flush=True)
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("→", out)


if __name__ == "__main__":
    main()
