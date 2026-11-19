"""E8 — 전수자 영상 self-calibration이 실제 수행자 사진(iPhone)에서 정확도를 올리는가.

  ai/.venv/Scripts/python server/scripts/exp_selfcal.py

보정: 전수자 영상만 사용 (v2 Procedure의 observation_range = Step 구간). 사람 라벨 없음.
평가: iPhone 사진만 (static_spatial_v1 29장 + head_visibility/state_focus의 iPhone 시점). 전수자 영상 frame은 평가에서 제외(누수 방지).
대상 이름(영어)은 전수자 파이프라인이 낸 이름과 같은 수준으로 고정: s01 cup / s02·s05 machine lid / s04·s11 capsule holder, 장비 coffee machine.
조건 (사전 고정)
  A fixed     : 전체 frame, p(complete) ≥ 0.80              (E3 기본형)
  B selfcal   : 전체 frame, Step별 자동 임계값 (REJECT면 COMPLETE 없음)
  C focus     : 자동 Focus Area crop + Step별 자동 임계값 (Focus Area 실패 시 B)
  D spatial   : s01만, 자동 공간 zone (대상-장비 상대 기하)
"""

import io
import json
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_server  # noqa: E402
from exp_reference_compare import samples  # noqa: E402
from whatnext.d1_verifier import D1ServerClient  # noqa: E402
from whatnext.expert import calibrate as C  # noqa: E402
from whatnext.expert import media  # noqa: E402
from whatnext.expert.references import mediapipe_hand_counter  # noqa: E402
from whatnext.gdino_detector import GroundingDinoDetector  # noqa: E402
from whatnext.llm import OpenAICompatClient  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers import bbox  # noqa: E402
from whatnext.verifiers.choice_models import D1ChoiceModel  # noqa: E402
from whatnext.verifiers.object_presence import roi_to_pixels  # noqa: E402
from whatnext.verifiers.reference_compare import DEFAULT_CHOICES  # noqa: E402

VIDEO = AI / "test/inputs/test1_nespressoMachine.mp4"
TARGET = {"s01": "cup", "s02": "machine lid", "s04": "capsule holder", "s05": "machine lid", "s11": "capsule holder"}
EQUIP = "coffee machine"
EV = {c["id"]: c["evidence"] for c in DEFAULT_CHOICES}
CHOICES = {c["id"]: c["description"].replace("마지막 사진(현재 화면)", "사진").replace("마지막 사진", "사진") for c in DEFAULT_CHOICES}


def pil(src, max_edge):
    from PIL import Image, ImageOps
    im = Image.open(io.BytesIO(src)) if isinstance(src, (bytes, bytearray)) else Image.open(src)
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((max_edge, max_edge))
    return im


class Scorer:
    def __init__(self, det, model):
        self.det, self.model = det, model

    def state(self, step):
        return (f"작업 단계: {step.instruction}\n완료 기준: {' / '.join(step.criteria.complete)}\n"
                "사진은 지금 수행자 카메라 화면이다. 사진의 상태만 판단한다.")

    def p_full(self, step, src):
        d = self.model.decide(pil(src, 768), self.state(step), "현재 상태에 가장 잘 맞는 선택지 하나를 고른다.", CHOICES)
        return d["probabilities"]

    def p_focus(self, step, src, fa):
        im = pil(src, 2048)
        small = im.copy()
        small.thumbnail((1024, 1024))
        dets, _ = self.det.detect(small, [EQUIP])
        r = max((d for d in dets if d.label == EQUIP), key=lambda d: d.score, default=None)
        if r is None or r.score < 0.3:
            return None
        s = im.size[0] / small.size[0]
        box, _ = roi_to_pixels(fa, "reference", tuple(v * s for v in r.box), im.size)
        c = (max(0, box[0]), max(0, box[1]), min(im.size[0], box[2]), min(im.size[1], box[3]))
        if c[2] <= c[0] or c[3] <= c[1] or bbox.area(c) / max(bbox.area(box), 1e-6) < 0.5:
            return None
        crop = im.crop(tuple(round(v) for v in c))
        crop.thumbnail((768, 768))
        return self.model.decide(crop, self.state(step), "현재 상태에 가장 잘 맞는 선택지 하나를 고른다.", CHOICES)["probabilities"]


def p_complete(probs):
    """COMPLETE evidence choice가 top1일 때의 p, 아니면 0 (apply_policy와 같은 의미)."""
    if probs is None:
        return None
    top = max(probs, key=probs.get)
    return probs[top] if EV[top] == "COMPLETE_EVIDENCE" else 0.0


def main():
    out = AI / "server/runs" / time.strftime("exp_e8_selfcal_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    proc_obj = load_procedure(AI / "server/data/procedures/nespresso_coffee.v2.json")
    proc = json.loads((AI / "server/data/procedures/nespresso_coffee.v2.json").read_text(encoding="utf-8"))
    dur = media.probe(VIDEO)["duration"]
    hands = mediapipe_hand_counter(AI / "models/mediapipe-hand-landmarker/hand_landmarker.task")
    det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
    srv = None
    if not OpenAICompatClient(model_server.url("d1-2b")).health():
        srv = model_server.start("d1-2b", out / "d1.log")
        model_server.wait_ready("d1-2b", srv)
    sc = Scorer(det, D1ChoiceModel(D1ServerClient(timeout_s=20)))
    frame_fn = lambda t: media.frame_at(VIDEO, t, 1280)  # noqa: E731
    report, rows = {}, []
    test = [s for s in samples() if s["step"] in TARGET and s.get("viewpoint") != "expert_video"
            and not s.get("derived") and "expert" not in str(s["path"]).replace("\\", "/").split("/")[-3]]
    try:
        for sid, target in TARGET.items():
            step_d = next(s for s in proc["steps"] if s["step_id"] == sid)
            step = proc_obj.step(sid)
            ts = C.sample_times(proc, step_d, dur)
            pos = [f for f in C.collect_frames(frame_fn, ts["pos"], hands) if f[2] == 0]
            neg = C.collect_frames(frame_fn, ts["neg_before"], hands) + \
                [f for f in C.collect_frames(frame_fn, ts["neg_progress"], hands) if f[2] > 0]
            rep = {"times": ts, "n_pos": len(pos), "n_neg": len(neg)}
            # B: full frame calibration
            pf = [p_complete(sc.p_full(step, f[1])) for f in pos]
            nf = [p_complete(sc.p_full(step, f[1])) for f in neg]
            okB, thrB, rB = C.choice_policy(pf, nf)
            rep["B_full"] = {"ok": okB, **rB}
            # C: focus area
            pos_pairs = C.locate_pairs(det, pos, target, EQUIP)
            fa = C.focus_area_from(pos_pairs)
            okC, thrC, rC = False, None, {"reason": "Focus Area 검출 실패"}
            if fa:
                fa_box = {"x": fa["x"], "y": fa["y"]}
                pc = [p_complete(sc.p_focus(step, f[1], fa_box)) for f in pos]
                nc = [p_complete(sc.p_focus(step, f[1], fa_box)) for f in neg]
                pc, nc = [p for p in pc if p is not None], [p for p in nc if p is not None]
                okC, thrC, rC = C.choice_policy(pc, nc)
            rep["C_focus"] = {"ok": okC, "focus_area": fa, **rC}
            # D: spatial (s01)
            if sid == "s01":
                neg_pairs = C.locate_pairs(det, neg, target, EQUIP)
                okD, zone, rD = C.spatial_zone_from(pos_pairs, neg_pairs)
                rep["D_spatial"] = {"ok": okD, "zone": zone, **rD}
            report[sid] = rep
            print(sid, "B", okB, thrB, rB["reason"], "| C", okC, thrC, rC.get("reason"), "| fa", fa, flush=True)
            # 평가
            for s in [x for x in test if x["step"] == sid]:
                full = p_complete(sc.p_full(step, str(s["path"])))
                foc = p_complete(sc.p_focus(step, str(s["path"]), {"x": fa["x"], "y": fa["y"]})) if fa else None
                row = {"id": s["id"], "step": sid, "pos": s["pos"], "set": s["set"], "p_full": full, "p_focus": foc,
                       "A": full >= 0.80, "B": okB and full >= thrB,
                       "C": (okC and foc is not None and foc >= thrC) if fa else (okB and full >= thrB)}
                if sid == "s01" and rep["D_spatial"]["ok"]:
                    from whatnext.verifiers.spatial_relation import base_decision
                    from whatnext.verifiers.spec import VerificationSpec
                    spec = VerificationSpec.from_dict({"spec_version": "verification_spec/1", "verifier_type": "spatial_relation",
                                                       "target_object": {"label": target, "complete_min_score": 0.45, "candidate_min_score": 0.3},
                                                       "reference_object": {"label": EQUIP, "min_score": 0.3},
                                                       "relation": {"type": "target_zone", "features": ["dx", "dtop", "wr"]},
                                                       "reference_features": zone})
                    im = pil(str(s["path"]), 1024)
                    dets, _ = det.detect(im, [EQUIP, target])
                    lab, _ev, _ = base_decision(spec, dets)
                    row["D"] = lab == "COMPLETE_EVIDENCE"
                rows.append(row)
    finally:
        if srv is not None:
            srv.terminate()
    summ = {}
    for cond in ("A", "B", "C", "D"):
        per = {}
        for r in rows:
            if cond not in r:
                continue
            d = per.setdefault(r["step"], {"TP": 0, "pos": 0, "FC": 0, "neg": 0})
            if r["pos"]:
                d["pos"] += 1
                d["TP"] += bool(r[cond])
            else:
                d["neg"] += 1
                d["FC"] += bool(r[cond])
        tot = {k: sum(v[k] for v in per.values()) for k in ("TP", "pos", "FC", "neg")}
        summ[cond] = {"per_step": per, "total": tot}
    (out / "calibration.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    for c, v in summ.items():
        print(c, v["total"], {k: f"{x['TP']}/{x['pos']} FC {x['FC']}/{x['neg']}" for k, x in v["per_step"].items()})
    print("→", out)


if __name__ == "__main__":
    main()
