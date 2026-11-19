"""E12 — 시점 맞추기 가설 검증: 전수자 장면과 시점이 가까운 수행자 사진일수록 범용 AI 판정이 맞는가?

  ai/.venv/Scripts/python server/scripts/exp_view_alignment.py [--device cpu]

데이터: E9 iPhone 사진 104장(수행자 시점, 정답 라벨) + E9 판정 확률(p_auto, 자동 생성 기준·d1).
각 사진과 짝 Step의 전수자 '시작 전' 장면(nespresso_auto reference_frames/sNN_before.jpg)에서 같은 검출기로
'coffee machine' 상자를 찾아 alignment.compare 점수를 계산한다 (앱의 view_align/1과 같은 함수).
가설이 맞으면: 양성(완료) 사진에서 정렬 점수가 높은 쪽의 COMPLETE 비율(coverage)이 더 높다.
"""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exp_reference_compare import samples  # noqa: E402
from whatnext.alignment import ViewAligner, _norm_box, compare  # noqa: E402
from whatnext.gdino_detector import GroundingDinoDetector  # noqa: E402

E9 = sorted((AI / "server/runs").glob("exp_e9_auto_criteria_nespresso_anchored_norefine_*"))[-1]   # 채택 초안(정제 없음) = 현재 nespresso_auto
POLICY = 0.80


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", default=None)
    a = ap.parse_args()
    out = AI / "server/runs" / time.strftime("exp_e12_view_alignment_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    rows = json.loads((E9 / "rows.json").read_text(encoding="utf-8"))
    pairs = json.loads((E9 / "summary.json").read_text(encoding="utf-8"))["pairs"]
    paths = {s["id"]: s["path"] for s in samples()}
    det = GroundingDinoDetector(AI / "models/grounding-dino-tiny", candidate_threshold=0.2, text_threshold=0.2, device=a.device,
                                fp16=a.device != "cpu")
    al = ViewAligner(det)
    ref_dir = AI / "server/data/store/skills/nespresso_auto/reference_frames"
    res = []
    for r in rows:
        auto_step = pairs[r["step"]]["auto_step"]
        ref = al.reference(auto_step, ref_dir / f"{auto_step}_before.jpg", "coffee machine")
        img = al._open(str(paths[r["id"]]))
        d = al._box(img, "coffee machine")
        if ref is None or d is None:
            score, hints = None, ["검출 실패"]
        else:
            score, hints = compare(ref, _norm_box(img, d.box))
        res.append({**r, "align_score": score, "aligned": not hints, "hints": hints, "auto_complete": r["p_auto"] >= POLICY})
        print(r["id"], r["step"], "pos" if r["pos"] else "neg", "align", score, hints[:1], "p_auto", r["p_auto"], flush=True)
    pos = [x for x in res if x["pos"] and x["align_score"] is not None]
    med = statistics.median(x["align_score"] for x in pos)
    hi = [x for x in pos if x["align_score"] >= med]
    lo = [x for x in pos if x["align_score"] < med]
    neg = [x for x in res if not x["pos"] and x["align_score"] is not None]
    summ = {"n": len(res), "n_pos_detected": len(pos), "median_align_pos": med,
            "coverage_high_align": f"{sum(x['auto_complete'] for x in hi)}/{len(hi)}",
            "coverage_low_align": f"{sum(x['auto_complete'] for x in lo)}/{len(lo)}",
            "coverage_aligned_flag": f"{sum(x['auto_complete'] for x in pos if x['aligned'])}/{sum(x['aligned'] for x in pos)}",
            "coverage_not_aligned_flag": f"{sum(x['auto_complete'] for x in pos if not x['aligned'])}/{sum(not x['aligned'] for x in pos)}",
            "fc_high_align": f"{sum(x['auto_complete'] for x in neg if x['align_score'] >= med)}/{sum(x['align_score'] >= med for x in neg)}",
            "mean_p_pos_high": round(statistics.mean(x["p_auto"] for x in hi), 3) if hi else None,
            "mean_p_pos_low": round(statistics.mean(x["p_auto"] for x in lo), 3) if lo else None}
    print(json.dumps(summ, ensure_ascii=False, indent=1))
    (out / "rows.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    print("→", out)


if __name__ == "__main__":
    main()
