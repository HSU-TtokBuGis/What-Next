"""E31 — "여기"를 장면이 아니라 '물체'로 찾기 (실기기 테스트: 배경이 다른 곳에서 장면 매칭이 22장 중 4장만 찾음).

  1) 전수자 참고 장면에서 작업 대상 모습(완료 장면 상자 crop + 시작 전 장면에서 같은 이름으로 검출한 crop)을 만든다
  2) 수행자 화면에서 GDINO로 대상 이름(name_en) 후보 상자를 찾는다
  3) 후보 crop을 DINOv2로 대상 모습과 비교 → 가장 닮은 후보가 sim ≥ τ 이고 2등보다 δ 이상 높을 때만 그린다
     (이름만으로 찾으면 엉뚱한 물체를 잡는다 — v2 컵 사례 / E26 정밀도 0.62. 닮음 비교로 막는다)

평가
  real : 2026-11-16 휴대폰 테스트 저장 화면 (버즈 s01·s03) → 결과를 그림으로 그려 사람이 판정 (sheet)
  e26  : 같은 영상 세트(정답 있음) — 현재 매칭기가 그리지 않은 화면에서 맞음/잘못

  ai/.venv/Scripts/python server/scripts/exp_target_object.py --session server/runs/sessions_20261116_231733
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
STORE = AI / "server/runs/mobile_store/skills"


class ObjectLocator:
    def __init__(self, detector, embedder, *, tau=0.55, delta=0.05, det_thr=0.2):
        self.det, self.emb, self.tau, self.delta, self.det_thr = detector, embedder, tau, delta, det_thr
        self._refs = {}

    @staticmethod
    def _crop(im, b, pad=0.1):
        w, h = im.size
        bw, bh = b[2] - b[0], b[3] - b[1]
        return im.crop((max(0, int(b[0] - bw * pad)), max(0, int(b[1] - bh * pad)), min(w, int(b[2] + bw * pad)), min(h, int(b[3] + bh * pad))))

    def refs(self, key, complete_path, box, before_path, name):
        if key not in self._refs:
            c = Image.open(complete_path).convert("RGB")
            w, h = c.size
            crops = [self._crop(c, [box[0] * w, box[1] * h, box[2] * w, box[3] * h], 0.0)]
            if before_path and Path(before_path).is_file():
                b = Image.open(before_path).convert("RGB")
                dets, _ = self.det.detect(b, [name])
                dets = [d for d in dets if d.score >= self.det_thr]
                if dets:
                    e0 = self.emb.encode(crops)[0]
                    cand = [self._crop(b, d.box) for d in dets]
                    sims = self.emb.encode(cand) @ e0
                    crops.append(cand[int(np.argmax(sims))])
            self._refs[key] = self.emb.encode(crops)
        return self._refs[key]

    def locate(self, refs, name, im):
        dets, _ = self.det.detect(im, [name])
        dets = [d for d in dets if d.score >= self.det_thr]
        if not dets:
            return None, {"n": 0}
        sims = (self.emb.encode([self._crop(im, d.box) for d in dets]) @ refs.T).max(1)
        order = np.argsort(-sims)
        best = float(sims[order[0]])
        second = float(sims[order[1]]) if len(order) > 1 else 0.0
        d = {"n": len(dets), "sim": round(best, 3), "second": round(second, 3), "det_score": round(float(dets[order[0]].score), 3)}
        if best < self.tau or best - second < self.delta:
            return None, {**d, "reject": "weak"}
        bx = dets[order[0]].box
        w, h = im.size
        return [bx[0] / w, bx[1] / h, bx[2] / w, bx[3] / h], d


def target_info(sid, st):
    sk = json.loads((STORE / sid / "skill.json").read_text(encoding="utf-8"))
    proc = {s["step_id"]: s for s in json.loads((STORE / sid / "procedure.json").read_text(encoding="utf-8"))["steps"]}
    t = (sk.get("targets") or {}).get(((sk["steps"].get(st) or {}).get("target") or {}).get("region") or "")
    if not (t and t.get("status") == "confirmed"):
        return None
    vt = proc[st].get("visual_target") or {}
    return {"complete": AI / t["image"], "box": t["box"], "before": STORE / sid / "reference_frames" / f"{st}_before.jpg",
            "name": vt.get("name_en") or vt.get("name") or sk.get("equipment_en", "object")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--skill-of", default="s1=buds_auto,s3=buds_auto")
    a = ap.parse_args()
    from whatnext.fewshot import DinoEmbedder
    from whatnext.gdino_detector import GroundingDinoDetector
    det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.15, text_threshold=0.15)
    emb = DinoEmbedder(AI / "models/dinov2-base")
    out = AI / "server/runs" / time.strftime("e31_object_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    skill_of = dict(x.split("=") for x in a.skill_of.split(","))
    D = Path(a.session)
    ev = [json.loads(l) for l in open(D / "events.jsonl", encoding="utf-8")]
    loc = ObjectLocator(det, emb)
    rows, tiles = [], []
    for e in ev:
        if not e.get("frame_file") or e["session_id"] not in skill_of:
            continue
        sid, st = skill_of[e["session_id"]], e["step_id"]
        ti = target_info(sid, st)
        if ti is None:
            continue
        refs = loc.refs((sid, st), ti["complete"], ti["box"], ti["before"], ti["name"])
        im = Image.open(D / e["frame_file"]).convert("RGB")
        im.thumbnail((896, 896))
        t0 = time.perf_counter()
        b, d = loc.locate(refs, ti["name"], im)
        ms = (time.perf_counter() - t0) * 1000
        rows.append({"frame": e["frame_file"], "step": st, "box": b, **d, "ms": round(ms)})
        t = im.copy()
        dr = ImageDraw.Draw(t)
        if b:
            dr.rectangle([b[0] * t.width, b[1] * t.height, b[2] * t.width, b[3] * t.height], outline="red", width=6)
        t.thumbnail((240, 240))
        tile = Image.new("RGB", (250, 270), "white")
        tile.paste(t, (5, 25))
        ImageDraw.Draw(tile).text((4, 4), f"{len(rows)} {st} sim={d.get('sim')} 2nd={d.get('second')}", fill="black")
        tiles.append(tile)
    cols = 6
    sheet = Image.new("RGB", (250 * cols, 270 * ((len(tiles) + cols - 1) // cols)), "white")
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % cols) * 250, (i // cols) * 270))
    sheet.save(out / "real_sheet.jpg", quality=80)
    (out / "real_rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")
    print("real: found", sum(1 for r in rows if r["box"]), "/", len(rows), " p50 ms", sorted(r["ms"] for r in rows)[len(rows) // 2])
    for i, r in enumerate(rows, 1):
        print(i, r["step"], "FOUND" if r["box"] else "none", {k: r.get(k) for k in ("n", "sim", "second", "det_score", "reject")})
    # E26 세트: 현재 매칭기가 그리지 않은 화면에서
    from exp_target_eval import OUT, judge, warp
    items = {it["id"]: it for it in json.loads((OUT / "items.json").read_text(encoding="utf-8"))}
    gt = json.loads((OUT / "gt.json").read_text(encoding="utf-8"))
    e29 = json.loads((sorted((AI / "server/runs").glob("e29_target_*"))[-1] / "rows.json").read_text(encoding="utf-8"))
    res = []
    for r in e29:
        it = items[r["id"]]
        ti = target_info(it["sid"], it["step"])
        if ti is None:
            continue
        cur = r["sift+_loc3"] if r["cur"] == "abstain" and (r["pred"]["sift+_loc3"]["detail"].get("inliers") or 0) >= 20 else r["cur"]
        im0 = Image.open(OUT / "img" / f"{r['id']}.jpg").convert("RGB")
        im0.thumbnail((896, 896))
        im, g = (im0, gt.get(r["id"])) if r["set"] == "live" else warp(im0, gt.get(r["id"]), r["set"])
        refs = loc.refs((it["sid"], it["step"]), ti["complete"], ti["box"], ti["before"], ti["name"])
        b, d = loc.locate(refs, ti["name"], im)
        res.append({"id": r["id"], "set": r["set"], "cur": cur, "obj": judge(b, g), **d})
    for st in ("live", "shift", "shift2"):
        R = [x for x in res if x["set"] == st]
        both = [x["cur"] if x["cur"] != "abstain" else x["obj"] for x in R]
        print(f"e26 {st}: 현재 {sum(x['cur'] == 'hit' for x in R)}/{sum(x['cur'] == 'wrong' for x in R)}  "
              f"물체 단독 {sum(x['obj'] == 'hit' for x in R)}/{sum(x['obj'] == 'wrong' for x in R)}  "
              f"현재→물체 {both.count('hit')}/{both.count('wrong')} (맞음/잘못, {len(R)}장)")
    (out / "e26_rows.json").write_text(json.dumps(res, ensure_ascii=False, indent=0), encoding="utf-8")
    print("out:", out)


if __name__ == "__main__":
    main()
