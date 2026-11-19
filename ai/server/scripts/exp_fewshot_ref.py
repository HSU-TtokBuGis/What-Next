"""E14 — Step별 few-shot 참조 판정 (DINOv2) : 전수자 영상 하나로 수행자 사진을 판정할 수 있는가 + 쓸수록 좋아지는가.

  ai/.venv/Scripts/python server/scripts/exp_fewshot_ref.py [--models dinov2-small dinov2-base] [--seeds 20]

독립 평가: 네스프레소 iPhone 104장 (수행자 시점, 정답 라벨, E9와 같은 표본) — 참조·기준값에는 쓰지 않는다.
참조 (전수자 영상 test1_nespressoMachine.mp4, nespresso_auto Step 구간)
  양성 = Step 끝 +0.3/+0.8/+1.3/+1.8/+2.3초,  음성 = Step 시작 −0.3/−0.8/−1.3/−2.0초  (각 + 증강 2장)
기준값 τ = 보정용 음성(시작 −2.6/−3.2초 + 증강, 참조와 다른 시각)의 최대 점수 → '전수자 영상의 안 한 상태'를 하나도 완료라 하지 않는 값
변형: 화면 전체 vs 대상 crop(GDINO, 수행자 frame에서 직접) × dinov2-small/base
플라이휠: 수행자 확인 사진 k장(양성 k + 음성 k)을 참조에 더하고 나머지로 평가 (seed 반복). τ = max(보정 음성, 추가 음성 LOO 점수)
비교: d1-2B (E9, 같은 사진·자동 기준, p ≥ 0.8)
"""

import argparse
import json
import random
import statistics
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp_multi_object import augment  # noqa: E402
from exp_reference_compare import samples  # noqa: E402
from whatnext.expert.media import frame_at  # noqa: E402
from whatnext.fewshot import DinoEmbedder, StepReferenceModel, crop_target, open_rgb  # noqa: E402
from whatnext.gdino_detector import GroundingDinoDetector  # noqa: E402

E9 = sorted((AI / "server/runs").glob("exp_e9_auto_criteria_nespresso_anchored_norefine_*"))[-1]   # 채택 초안(정제 없음) = 현재 nespresso_auto
VIDEO = AI / "test/inputs/test1_nespressoMachine.mp4"
POS_OFF, NEG_OFF, CAL_OFF = (0.3, 0.8, 1.3, 1.8, 2.3), (0.3, 0.8, 1.3, 2.0), (2.6, 3.2)


def auc(pos, neg):
    if not pos or not neg:
        return None
    return round(sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg)), 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["dinov2-small", "dinov2-base"])
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--ks", type=int, nargs="+", default=[1, 2, 3, 5, 8, 10])
    a = ap.parse_args()
    out = AI / "server/runs" / time.strftime("exp_e14_fewshot_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    rows = json.loads((E9 / "rows.json").read_text(encoding="utf-8"))
    pairs = json.loads((E9 / "summary.json").read_text(encoding="utf-8"))["pairs"]
    paths = {s["id"]: s["path"] for s in samples()}
    proc = json.loads((AI / "server/data/store/skills/nespresso_auto/procedure.json").read_text(encoding="utf-8"))
    by_id = {s["step_id"]: s for s in proc["steps"]}
    order = [s["step_id"] for s in proc["steps"]]
    det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2)
    rng = random.Random(3)

    def labels_for(st):
        vt = st.get("visual_target") or {}
        return [x for x in (vt.get("name_en"), "coffee machine") if x]

    # 참조·보정 frame (전수자 영상)
    ref = {}
    for e9_step, p in pairs.items():
        st = by_id[p["auto_step"]]
        t0, t1 = st["evidence"]["observation_range"]
        i = order.index(st["step_id"])
        nxt = by_id[order[i + 1]]["evidence"]["observation_range"][0] if i + 1 < len(order) else t1 + 3
        lim = max(nxt + 1.0, t1 + 1.0)
        pos_t = [min(t1 + d, lim) for d in POS_OFF]
        grab = lambda ts: [f for t in ts for f in [frame_at(VIDEO, max(0.2, t))] for f in [f] + [augment(f, rng) for _ in range(2)]]  # noqa: E731
        ref[e9_step] = {"labels": labels_for(st), "pos": grab(pos_t), "neg": grab([t0 - d for d in NEG_OFF]),
                        "cal": grab([t0 - d for d in CAL_OFF]), "auto_step": st["step_id"]}
        print(e9_step, "→", st["step_id"], "labels", ref[e9_step]["labels"], "pos", len(ref[e9_step]["pos"]), flush=True)

    report = {"d1_e9": {}, "variants": {}}
    for s in pairs:
        r = [x for x in rows if x["step"] == s]
        report["d1_e9"][s] = {"coverage": f"{sum(x['p_auto'] >= 0.8 for x in r if x['pos'])}/{sum(x['pos'] for x in r)}",
                              "fc": f"{sum(x['p_auto'] >= 0.8 for x in r if not x['pos'])}/{sum(not x['pos'] for x in r)}",
                              "auc": auc([x["p_auto"] for x in r if x["pos"]], [x["p_auto"] for x in r if not x["pos"]])}
    test_imgs = {x["id"]: open_rgb(str(paths[x["id"]])) for x in rows}

    for mname in a.models:
        emb = DinoEmbedder(AI / "models" / mname)
        for mode in ("full", "crop"):
            prep = (lambda im, lb: im) if mode == "full" else (lambda im, lb: crop_target(im, det, lb)[0])  # noqa: E731
            key = f"{mname}/{mode}"
            res = {"steps": {}, "flywheel": {}}
            tot = {"tp": 0, "p": 0, "fp": 0, "n": 0}
            for s, R in ref.items():
                m = StepReferenceModel(emb)
                m.add([prep(open_rgb(f), R["labels"]) for f in R["pos"]], True)
                m.add([prep(open_rgb(f), R["labels"]) for f in R["neg"]], False)
                cal = [m.score(prep(open_rgb(f), R["labels"])) for f in R["cal"]]
                tau = max(cal)
                rs = [x for x in rows if x["step"] == s]
                E = {x["id"]: emb.encode([prep(test_imgs[x["id"]], R["labels"])])[0] for x in rs}
                sc = {i: m.score_embedding(e) for i, e in E.items()}
                pos = [sc[x["id"]] for x in rs if x["pos"]]
                neg = [sc[x["id"]] for x in rs if not x["pos"]]
                tp, fp = sum(v > tau for v in pos), sum(v > tau for v in neg)
                tot["tp"] += tp; tot["p"] += len(pos); tot["fp"] += fp; tot["n"] += len(neg)  # noqa: E702
                res["steps"][s] = {"auc": auc(pos, neg), "tau": round(tau, 4), "coverage": f"{tp}/{len(pos)}", "fc": f"{fp}/{len(neg)}"}
                # 플라이휠: 수행자 확인 사진 k장씩 추가
                fw = {}
                P = [x["id"] for x in rs if x["pos"]]
                N = [x["id"] for x in rs if not x["pos"]]
                for k in a.ks:
                    if len(P) <= k or len(N) <= k:
                        continue
                    cov, fcs = [], []
                    for seed in range(a.seeds):
                        rr = random.Random(seed)
                        ap_, an_ = rr.sample(P, k), rr.sample(N, k)
                        m2 = StepReferenceModel(emb)
                        m2.pos, m2.neg = m.pos.copy(), m.neg.copy()
                        import numpy as np
                        m2.pos = np.vstack([m2.pos] + [E[i][None] for i in ap_])
                        m2.neg = np.vstack([m2.neg] + [E[i][None] for i in an_])
                        loo = []
                        for i in an_:                       # 추가한 음성은 자기 자신을 빼고 점수
                            m3 = StepReferenceModel(emb)
                            m3.pos = m2.pos
                            m3.neg = np.vstack([m.neg] + [E[j][None] for j in an_ if j != i]) if k > 1 else m.neg
                            loo.append(m3.score_embedding(E[i]))
                        cal2 = [m2.score(prep(open_rgb(f), R["labels"])) for f in R["cal"]] if seed == 0 else cal2  # noqa: F821
                        tau2 = max(cal2 + loo)
                        restP = [i for i in P if i not in ap_]
                        restN = [i for i in N if i not in an_]
                        cov.append(sum(m2.score_embedding(E[i]) > tau2 for i in restP) / len(restP))
                        fcs.append(sum(m2.score_embedding(E[i]) > tau2 for i in restN) / len(restN))
                    fw[k] = {"coverage_mean": round(statistics.mean(cov), 3), "fc_mean": round(statistics.mean(fcs), 3),
                             "fc_max": round(max(fcs), 3)}
                res["flywheel"][s] = fw
                print(key, s, res["steps"][s], "flywheel", fw, flush=True)
            res["total"] = {"coverage": f"{tot['tp']}/{tot['p']}", "fc": f"{tot['fp']}/{tot['n']}"}
            report["variants"][key] = res
            print("==", key, res["total"], flush=True)
        del emb
    d1 = {"coverage": f"{sum(x['p_auto'] >= 0.8 for x in rows if x['pos'])}/{sum(x['pos'] for x in rows)}",
          "fc": f"{sum(x['p_auto'] >= 0.8 for x in rows if not x['pos'])}/{sum(not x['pos'] for x in rows)}"}
    report["d1_e9_total"] = d1
    print("== d1-2B (E9)", d1, report["d1_e9"])
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("→", out)


if __name__ == "__main__":
    main()
