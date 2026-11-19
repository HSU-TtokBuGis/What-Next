"""E25c — 기록된 스트림 신호(runs/e25_log)로 완료 판정 정책 비교 (모델 재실행 없음).

  ai/.venv/Scripts/python server/scripts/exp_stream_policy.py

Step 하나 = 그 Step 구간 스트림. 정책이 프레임마다 완료 여부를 내고, 연속 2회면 진행.
  correct = 진행 시각 ≥ 완료 장면 − 2초 / wrong = 그보다 앞 (premature = 동작 시작 전) / miss = 진행 못 함(직접 확인으로)
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

AI = Path(__file__).resolve().parents[2]
LOG = AI / "server/runs/e25_log"


def pc(r):
    """p(complete). 공개 evidence는 1순위와 그 확률만 준다 → 1순위가 complete가 아니면 0으로 본다."""
    if r.get("probs"):
        return float(r["probs"].get("complete", 0.0))
    return float(r.get("p_choice") or 0.0) if r.get("choice") == "complete" else 0.0


def top1(r):
    p = r.get("probs") or {}
    return max(p, key=p.get) if p else r.get("choice")


def make_policies(E):
    def d1(th):
        return lambda r, ctx: pc(r) >= th

    def dino_expert(tau):
        def f(r, ctx):
            e = E[r["emb"]]
            c, b = ctx["ref"].get("complete"), ctx["ref"].get("before")
            if c is None or b is None:
                return False
            return float(E[c] @ e - E[b] @ e) > tau
        return f

    def selfcal_on(m, on_min, k=2, smin=0.96):
        """+ 시작 화면은 참고 장면(완료·시작 전) 중 하나와 on_min 이상 비슷할 때만 (장비가 화면에 있을 때) 기준으로 삼는다."""
        def f(r, ctx):
            ref = ctx["ref"]
            if "complete" not in ref:
                return False
            refs = [E[ref["complete"]]] + ([E[ref["before"]]] if "before" in ref else [])
            starts = [x for x in ctx["recs"][:ctx["i"]] if max(float(q @ E[x["emb"]]) for q in refs) >= on_min][:k]
            if len(starts) < k or r in starts:
                return False
            i = ctx["i"]
            if float(E[r["emb"]] @ E[ctx["recs"][i - 1]["emb"]]) < smin:
                return False
            e = E[r["emb"]]
            negs = [E[x["emb"]] for x in starts] + refs[1:]
            sc = float(refs[0] @ e)
            sn = max(float(n @ e) for n in negs)
            ss = max(float(E[x["emb"]] @ e) for x in starts)
            return sc - sn > m and (1.0 - ss) > 0.02
        return f

    def selfcal(m, delta, k=2, need_d1=None):
        """세션 자기 보정: Step이 시작될 때 수행자 화면 k장 = 같은 시점의 '시작 전' 예시.
        완료 참조와의 유사도가 (전수자 시작 전 참조, 세션 시작 frame) 어느 것보다 m 이상 높고, 세션 시작 장면과 delta 이상 달라야 완료."""
        def f(r, ctx):
            if ctx["i"] < k or "complete" not in ctx["ref"]:
                return False
            e = E[r["emb"]]
            negs = [E[x["emb"]] for x in ctx["recs"][:k]]
            if "before" in ctx["ref"]:
                negs.append(E[ctx["ref"]["before"]])
            sc = float(E[ctx["ref"]["complete"]] @ e)
            sn = max(float(n @ e) for n in negs)
            ss = max(float(E[x["emb"]] @ e) for x in ctx["recs"][:k])
            ok = sc - sn > m and (1.0 - ss) > delta
            if ok and need_d1 == "top1":
                ok = top1(r) == "complete"
            elif ok and isinstance(need_d1, float):
                ok = pc(r) >= need_d1
            return ok
        return f

    def stable(pol, smin):
        """앱의 움직임 게이트 근사: 직전 sample과 거의 같은 장면일 때만 판정 (카메라 이동·흔들림 frame 제외)."""
        def f(r, ctx):
            i = ctx["i"]
            if i < 1 or float(E[r["emb"]] @ E[ctx["recs"][i - 1]["emb"]]) < smin:
                return False
            return pol(r, ctx)
        return f

    P = {"d1 p>=0.8 (현재)": d1(0.8), "d1 p>=0.5": d1(0.5), "d1 top1=complete": lambda r, c: top1(r) == "complete"}
    for on in (0.6, 0.7, 0.75):
        P[f"selfcal m=0.04 stable0.96 on≥{on} | d1≥0.8"] = (lambda o: lambda r, c: d1(0.8)(r, c) or selfcal_on(0.04, o)(r, c))(on)
    for tau in (0.0, 0.06):
        P[f"dino 전수자참조 τ={tau}"] = dino_expert(tau)
    for m in (0.02, 0.04, 0.06):
        base = selfcal(m, 0.02)
        P[f"selfcal m={m}"] = base
        for smin in (0.93, 0.96):
            P[f"selfcal m={m} +stable{smin}"] = stable(base, smin)
            P[f"selfcal m={m} +stable{smin} +d1top1"] = stable(selfcal(m, 0.02, need_d1="top1"), smin)
            P[f"selfcal m={m} +stable{smin} | d1≥0.8"] = (lambda b, s: lambda r, c: d1(0.8)(r, c) or stable(b, s)(r, c))(base, smin)
            for v in (0.6, 0.8, 0.9):
                # d1 거부권: d1이 '미완료/진행 중'을 p ≥ v로 확신하면 자기 보정 완료를 막는다
                P[f"selfcal m={m} +stable{smin} veto{v} | d1≥0.8"] = (lambda b, s, v: lambda r, c: d1(0.8)(r, c) or (
                    stable(b, s)(r, c) and not (r.get("choice") in ("incomplete", "in_progress") and float(r.get("p_choice") or 0) >= v)))(base, smin, v)
    return P


def run(policy, groups, refs, confirm=2):
    out = defaultdict(lambda: defaultdict(int))
    detail = []
    for (sid, step, view), rs in groups.items():
        rs = sorted(rs, key=lambda r: r["t"])
        ctx = {"ref": refs.get(f"{sid}/{step}", {}), "recs": rs}
        consec, adv = 0, None
        for i, r in enumerate(rs):
            ctx["i"] = i
            consec = consec + 1 if policy(r, ctx) else 0
            if consec >= confirm:
                adv = r["t"]
                break
        g = rs[0]
        if adv is None:
            res = "miss"
        elif adv >= g["complete_t"] - 2.0:
            res = "correct"
        else:
            res = "premature" if adv < g["start"] else "wrong_early"
        out[view][res] += 1
        detail.append((sid, step, view, res, adv, g["complete_t"]))
    return out, detail


def main():
    import os
    sfx = os.environ.get("E25_SFX", "")
    d = json.loads((LOG / f"log{sfx}.json").read_text(encoding="utf-8"))
    E = np.load(LOG / f"emb{sfx}.npy")
    groups = defaultdict(list)
    for r in d["recs"]:
        groups[(r["sid"], r["step"], r["view"])].append(r)
    n = len({(k[0], k[1]) for k in groups})
    print(f"Step {n}개 × 시점 3")
    res = {}
    for name, pol in make_policies(E).items():
        out, det = run(pol, groups, d["refs"])
        res[name] = {"summary": {v: dict(c) for v, c in out.items()}, "detail": det}
        cells = "  ".join(f"{v}: ✓{out[v]['correct']} ✗{out[v]['wrong_early'] + out[v]['premature']}(pre {out[v]['premature']}) ·{out[v]['miss']}"
                          for v in ("none", "shift", "shift2"))
        print(f"{name:34s} {cells}")
    (LOG / "policies.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    if len(sys.argv) > 1:
        for row in res[sys.argv[1]]["detail"]:
            print(row)


if __name__ == "__main__":
    main()
