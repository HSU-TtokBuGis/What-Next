"""E27 — '해볼게요' 순간의 수행자 작업 전 화면(U)을 기준으로 완료를 판정하는 방식 비교 (튜토리얼 모드).

휴대폰 실기기 테스트(2026-11-15, 버즈): AI 완료 0회. selfcal(E25)은 F(현재)를 U(같은 카메라의 시작 화면)와 직접 비교한다:
    old:   cos(F,C) − max cos(F, {U, U2, B}) > 0.04
시점이 전수자와 다르면 cos(F,C)는 늘 낮고 cos(F,U)는 늘 높아(같은 카메라·조명) 거의 통과하지 못한다.
새 규칙은 '전수자 완료 장면 쪽으로 얼마나 움직였나'를 수행자 자기 기준선에서 잰다 (시점 차이는 양쪽에 같이 들어가 상쇄):
    delta: [cos(F,C) − cos(U,C)] − [cos(F,B) − cos(U,B)]
    roi:   같은 식을 작업 위치 영역(전수자 확인 상자 → SIFT/DINOv2로 수행자 화면에 옮김)만 잘라서
평가: 4개 Skill × GT Step, 시점 none/shift/shift2/phone(강한 확대·회전·어두움·흐림).
  양성 = 완료 직후 화면, 음성 = 작업 전 정지 화면 + 동작 초반(손이 들어온) 화면.

  ai/.venv/Scripts/python server/scripts/exp_pair_verify.py
"""

import io
import json
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp_multi_object import GT, match_steps  # noqa: E402
from exp_stream_walk import FPS, extract, shift2_view, shift_view  # noqa: E402

SKILLS = ["nespresso_auto", "dyson_auto", "buds_auto", "printer_auto"]
STORE = AI / "server/runs/mobile_store/skills"


def phone_view(jpg):
    """다른 사람이 다른 자리에서 든 휴대폰: 더 확대·회전 12°·어두움·흐림·재압축."""
    im = Image.open(io.BytesIO(jpg)).convert("RGB")
    w, h = im.size
    im = im.rotate(12, resample=Image.BILINEAR, expand=False)
    cw, ch = int(w * 0.66), int(h * 0.66)
    x0, y0 = int(w * 0.20), int(h * 0.14)
    im = im.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h), Image.BILINEAR)
    im = ImageEnhance.Brightness(im).enhance(0.72)
    im = ImageEnhance.Color(im).enhance(1.2)
    im = im.filter(ImageFilter.GaussianBlur(1.2))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=70)
    return b.getvalue()


VIEWS = {"none": lambda j: j, "shift": shift_view, "shift2": shift2_view, "phone": phone_view}


def crop(im, box, expand=1.6, min_side=0.3):
    w, h = im.size
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    bw, bh = max((box[2] - box[0]) * expand, min_side), max((box[3] - box[1]) * expand, min_side)
    x0, y0, x1, y1 = max(0, cx - bw / 2), max(0, cy - bh / 2), min(1, cx + bw / 2), min(1, cy + bh / 2)
    return im.crop((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)))


def main():
    from whatnext.fewshot import DinoEmbedder
    from whatnext.target_match import ReferenceRegionMatcher
    dino = DinoEmbedder(AI / "models/dinov2-base")
    matcher = ReferenceRegionMatcher(dino.model)
    enc = lambda im: dino.encode([im])[0]  # noqa: E731
    out = AI / "server/runs" / time.strftime("e27_pair_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    rows = []
    tmp = Path(tempfile.mkdtemp(prefix="e27_"))
    for sid in SKILLS:
        sd = STORE / sid
        proc = json.loads((sd / "procedure.json").read_text(encoding="utf-8"))
        skill = json.loads((sd / "skill.json").read_text(encoding="utf-8"))
        gts = GT[sid]["steps"]
        frames = extract(AI / proc["source"]["video"], tmp / sid)
        dur = len(frames) / FPS
        gid = dict(zip([s["step_id"] for s in proc["steps"]], match_steps(proc["steps"], gts)))
        gby = {g["id"]: g for g in gts}
        order = [g["id"] for g in gts]
        for s in proc["steps"]:
            st = s["step_id"]
            g = gby.get(gid.get(st))
            C, B = sd / "reference_frames" / f"{st}.jpg", sd / "reference_frames" / f"{st}_before.jpg"
            if g is None or not C.is_file() or not B.is_file():
                continue
            nxt = order.index(g["id"]) + 1
            nstart = gby[order[nxt]]["t"][0] if nxt < len(order) else dur
            gs, ge, ct = g["t"][0], g["t"][1], g["complete_t"]
            pos_t = [t for t in (ct + 0.5, ct + 1.5) if t < nstart - 0.1] or [min(ct, nstart - 0.25)]
            prev_ct = 0.0
            if order.index(g["id"]) > 0:
                pg = gby[order[order.index(g["id"]) - 1]]
                prev_ct = max(pg["complete_t"], pg["t"][1])
            # 아직 안 함: 이전 Step 완료 뒤 ~ 이번 동작 전 (U는 그 1초 전). 동작 중: 시작 ~ 완료 1초 전
            t_u = max(prev_ct + 0.25, gs - 1.5) if gs - prev_ct > 1.0 else max(0.0, gs - 0.5)
            neg_t = [("notdone", min(t_u + 1.0, gs - 0.1))]
            ce = min(ct, ge) - 1.0
            if ce > gs + 0.5:
                neg_t += [("during", gs + 0.4 * (ce - gs)), ("during", gs + 0.8 * (ce - gs))]
            tb = (skill["steps"].get(st, {}).get("target") or {}).get("region")
            tgt = (skill.get("targets") or {}).get(tb) if tb else None
            box = tgt["box"] if tgt and tgt.get("status") == "confirmed" else None
            cim, bim = Image.open(C).convert("RGB"), Image.open(B).convert("RGB")
            eC, eB = enc(cim), enc(bim)
            rC = rB = None
            if box:
                rC = enc(crop(cim, box))
                bb, _ = matcher.locate(str(C), box, bim)
                rB = enc(crop(bim, bb or box))
            fr = lambda t: frames[min(len(frames) - 1, int(t * FPS))].read_bytes()  # noqa: E731
            for vname, vf in VIEWS.items():
                def load(t):
                    im = Image.open(io.BytesIO(vf(fr(t)))).convert("RGB")
                    e = enc(im)
                    re_, hit = None, None
                    if box:
                        lb, det = matcher.locate(str(C), box, im)
                        hit = det.get("method")
                        re_ = enc(crop(im, lb)) if lb else None
                    return e, re_, hit
                eU, rU, hU = load(t_u)
                eU2, _, _ = load(t_u + 0.25)
                for label, t in [("pos", x) for x in pos_t] + [(n, x) for n, x in neg_t]:
                    eF, rF, hF = load(t)
                    old = float(eC @ eF) - max(float(eU @ eF), float(eU2 @ eF), float(eB @ eF))
                    delta = (float(eF @ eC) - float(eU @ eC)) - (float(eF @ eB) - float(eU @ eB))
                    roi = None
                    if box and rU is not None and rF is not None:
                        roi = (float(rF @ rC) - float(rU @ rC)) - (float(rF @ rB) - float(rU @ rB))
                    raw = {"cFC": float(eF @ eC), "cFB": float(eF @ eB), "cUC": float(eU @ eC), "cUB": float(eU @ eB),
                           "cFU": float(eF @ eU), "cFU2": float(eF @ eU2)}
                    if box and rU is not None and rF is not None:
                        raw.update(rFC=float(rF @ rC), rFB=float(rF @ rB), rUC=float(rU @ rC), rUB=float(rU @ rB), rFU=float(rF @ rU))
                    rows.append({"raw": {k: round(v, 5) for k, v in raw.items()},
                                 "skill": sid, "step": st, "cap": skill["steps"].get(st, {}).get("capability"),
                                 "view": vname, "label": label, "t": round(t, 2), "t_u": round(t_u, 2),
                                 "change": round(1 - float(eU @ eF), 4), "old": round(old, 4), "delta": round(delta, 4),
                                 "roi": None if roi is None else round(roi, 4), "roi_hit_u": hU, "roi_hit_f": hF})
            print(sid, st, "done", flush=True)
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")
    report(rows, out)


def rate(rows, key, thr, change_min=0.02):
    def ok(r):
        v = r.get(key)
        if key == "roi+delta":                       # 영역이 있으면 영역, 없으면 전체
            v = r["roi"] if r["roi"] is not None else r["delta"]
        return v is not None and v > thr and r["change"] > change_min
    pos = [r for r in rows if r["label"] == "pos"]
    neg = [r for r in rows if r["label"] != "pos"]
    return sum(map(ok, pos)), len(pos), sum(map(ok, neg)), len(neg)


def report(rows, out):
    lines = ["# E27 결과", "", "방식 | 기준 | 시점 | 양성 통과 | 음성 통과(잘못)", "---|---|---|---|---"]
    summary = {}
    for key, thrs in [("old", [0.04]), ("delta", [0.0, 0.01, 0.02, 0.03, 0.05]), ("roi", [0.0, 0.02, 0.03, 0.05, 0.08]),
                      ("roi+delta", [0.02, 0.03, 0.05])]:
        for thr in thrs:
            for v in ["none", "shift", "shift2", "phone", "all"]:
                rs = [r for r in rows if v == "all" or r["view"] == v]
                tp, P, fp, N = rate(rs, key, thr)
                summary[f"{key}@{thr}/{v}"] = [tp, P, fp, N]
                lines.append(f"{key} | {thr} | {v} | {tp}/{P} | {fp}/{N}")
    hits = [r["roi_hit_f"] for r in rows if r["roi_hit_f"] is not None or r["roi"] is not None]
    lines.append("")
    lines.append(f"영역 찾기(양·음성 화면): {sum(1 for h in hits if h)}/{len(hits)}")
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=0), encoding="utf-8")
    print("\n".join(lines))
    print("out:", out)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--report":
        rows = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        report(rows, Path(sys.argv[2]).parent)
    else:
        main()
