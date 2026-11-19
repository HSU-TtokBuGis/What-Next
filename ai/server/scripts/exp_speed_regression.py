"""E10b — 속도 최적화(GDINO fp16 + 전처리 640 + JPEG 축소 디코딩)가 v2 검증 spec 판정을 바꾸는가.

  ai/.venv/Scripts/python server/scripts/exp_speed_regression.py
static_spatial_v1 s01(spatial_relation)·s04(focus_area_choice) 전 사진을 old/new 설정으로 판정해 label 일치·정확도·지연 비교.
"""
import json
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_server  # noqa: E402
from whatnext.benchmark import ImageSample  # noqa: E402
from whatnext.d1_verifier import D1ServerClient  # noqa: E402
from whatnext.gdino_detector import GroundingDinoDetector  # noqa: E402
from whatnext.llm import OpenAICompatClient  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import build_verifier  # noqa: E402
from whatnext.verifiers.choice_models import D1ChoiceModel  # noqa: E402
from whatnext.verifiers.spec import VerificationSpec  # noqa: E402
import whatnext.verifiers.spatial_relation as SR  # noqa: E402

D = AI / "server/data/benchmark/static_spatial_v1"


def old_loader(path, max_edge):
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((max_edge, max_edge))
        return im.copy()


def main():
    out = AI / "server/runs" / time.strftime("exp_e10b_speed_regression_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    srv = None
    if not OpenAICompatClient(model_server.url("d1-2b")).health():
        srv = model_server.start("d1-2b", out / "d1.log")
        model_server.wait_ready("d1-2b", srv)
    proc = load_procedure(AI / "server/data/procedures/nespresso_coffee.v2.json")
    ds = json.loads((D / "dataset.json").read_text(encoding="utf-8"))
    cm = D1ChoiceModel(D1ServerClient(timeout_s=20))
    res = {}
    try:
        for name, kw, loader in (("old", {"fp16": False, "shortest_edge": None}, old_loader), ("new", {}, SR._load_image)):
            det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2, **kw)
            rows = []
            for sid, sp in (("s01", "prototype/s01.json"), ("s04", "prototype/s04.json")):
                spec = VerificationSpec.load(AI / "server/data/verification_specs/nespresso_coffee" / sp)
                v = build_verifier(spec, det, image_loader=loader, **({"choice_model": cm} if spec.verifier_type == "focus_area_choice" else {}))
                v.assess(proc.step(sid), ImageSample("w", sid, str(D / "images/s01_complete_01.jpg"), ""))   # 예열
                for s in [x for x in ds["samples"] if x["step_id"] == sid and x.get("ground_truth")]:
                    t = time.perf_counter()
                    r = v.assess(proc.step(sid), ImageSample(s["sample_id"], sid, str(D / s["image"]), ""))
                    rows.append({"id": s["sample_id"], "step": sid, "gt": s["ground_truth"], "label": r.label,
                                 "ms": round((time.perf_counter() - t) * 1000, 1)})
            res[name] = rows
            del det
    finally:
        if srv is not None:
            srv.terminate()
    import statistics
    summ = {}
    for name, rows in res.items():
        summ[name] = {"correct": sum(r["label"] == r["gt"] for r in rows), "n": len(rows),
                      "false_complete": sum(r["label"] == "COMPLETE_EVIDENCE" and r["gt"] != "COMPLETE_EVIDENCE" for r in rows),
                      "ms_p50": statistics.median(r["ms"] for r in rows), "ms_max": max(r["ms"] for r in rows)}
    summ["label_agreement"] = sum(a["label"] == b["label"] for a, b in zip(res["old"], res["new"])) / len(res["old"])
    summ["changed"] = [(a["id"], a["label"], b["label"]) for a, b in zip(res["old"], res["new"]) if a["label"] != b["label"]]
    (out / "summary.json").write_text(json.dumps({"summary": summ, "rows": res}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summ, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
