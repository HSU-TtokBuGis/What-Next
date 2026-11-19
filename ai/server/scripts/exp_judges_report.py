"""E28 보고서: exp_judges.py rows → 판정 정책별 (완료 직후 통과 / 아직 안 함 통과 / 동작 중 통과), 시점별.

  ai/.venv/Scripts/python server/scripts/exp_judges_report.py server/runs/e28_judges_.../rows.json
"""

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")


def j(r, name, mode, conf=0.8, need_change=False):
    d = r.get(f"{name}_{mode}") or {}
    ok = d.get("state") == "complete" and d.get("conf", 0) >= conf
    return ok and (d.get("changed") is True or not need_change)


def neg(r, name, mode, conf=0.8):
    d = r.get(f"{name}_{mode}") or {}
    return d.get("state") == "not_complete" and d.get("conf", 0) >= conf


def cur(r):
    return (r.get("claim") or {}).get("status") == "COMPLETE"


def main():
    rows = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    L, Q = "lfm3-vl-2b", "qwen3-vl-8b"
    P = {
        "현재 (자기 보정 OR d1)": cur,
        "현재 + 손이 화면 가운데면 보류": lambda r: cur(r) and not r["hand_center"],
        "LFM3 1장": lambda r: j(r, L, "single"),
        "LFM3 전후 2장": lambda r: j(r, L, "pair", need_change=True),
        "8B 1장": lambda r: j(r, Q, "single"),
        "8B 1장 conf≥0.9": lambda r: j(r, Q, "single", 0.9),
        "8B 전후 2장": lambda r: j(r, Q, "pair", need_change=True),
        "현재 OR 8B 1장": lambda r: cur(r) or j(r, Q, "single"),
        "현재 OR 8B 전후": lambda r: cur(r) or j(r, Q, "pair", need_change=True),
        "현재, 8B 1장이 not_complete면 거부": lambda r: cur(r) and not neg(r, Q, "single"),
        "현재, 8B 전후가 not_complete면 거부": lambda r: cur(r) and not neg(r, Q, "pair"),
        "(현재 OR 8B 1장), 손 보류": lambda r: (cur(r) or j(r, Q, "single")) and not r["hand_center"],
        "(현재 AND 8B 1장 not 거부) OR 8B 전후": lambda r: (cur(r) and not neg(r, Q, "single")) or j(r, Q, "pair", need_change=True),
        "현재 OR LFM3 전후": lambda r: cur(r) or j(r, L, "pair", need_change=True),
        "현재, LFM3 1장 not_complete면 거부": lambda r: cur(r) and not neg(r, L, "single"),
    }
    print("정책 | 완료 직후 | 아직 안 함(잘못) | 동작 중 | phone 완료 직후 | phone 아직 안 함")
    print("---|---|---|---|---|---")
    for name, f in P.items():
        cells = []
        for lab in ("pos", "notdone", "during"):
            xs = [r for r in rows if r["label"] == lab]
            cells.append(f"{sum(map(f, xs))}/{len(xs)}")
        for lab in ("pos", "notdone"):
            xs = [r for r in rows if r["label"] == lab and r["view"] == "phone"]
            cells.append(f"{sum(map(f, xs))}/{len(xs)}")
        print(f"{name} | " + " | ".join(cells))
    for name in (L, Q):
        for mode in ("single", "pair"):
            ms = sorted((r.get(f"{name}_{mode}") or {}).get("ms", 0) for r in rows if r.get(f"{name}_{mode}"))
            if ms:
                print(f"지연 {name} {mode}: p50 {ms[len(ms) // 2]} ms, p95 {ms[int(len(ms) * .95)]} ms")
    hc = {lab: sum(r["hand_center"] for r in rows if r["label"] == lab) for lab in ("pos", "notdone", "during")}
    print("손이 화면 가운데:", hc)


if __name__ == "__main__":
    main()
