"""E3 — 장비별 튜닝 없이(좌표·임계값 보정 없음) Step 완료를 판정할 수 있는가: criteria-only vs reference_compare.

  ai/.venv/Scripts/python server/scripts/exp_reference_compare.py [--limit N]

사전 고정 (결과를 보고 바꾸지 않음)
- 모델: d1-2B Q8 (/v1/systemone choice, 4지선다: complete / incomplete / in_progress / not_visible)
- 정책: p(complete) ≥ 0.80 일 때만 COMPLETE. 모든 Step 동일 (Step별 보정 없음)
- 입력: 전체 frame (crop·Focus Area 없음 = 새 장비에서도 그대로 쓸 수 있는 조건)
- A criteria   : [현재 frame] + Step 지시문·완료 기준
- B reference  : [전수자 완료 장면, 현재 frame] + 같은 문구 (reference = 전수자 영상에서 뽑은 Step별 완료 장면)
평가: False COMPLETE(음성인데 COMPLETE) 수, coverage(양성 중 COMPLETE 비율), latency.
데이터 (원본 v2 라벨 그대로, 읽기 전용)
- static_spatial_v1 29장 (iPhone, s01/s04/s06)
- state_head_visibility_v1 159장 → s05(헤드 닫힘): 양성 CLOSED·손 없음 / 음성 OPEN·PARTIAL·NOT_VISIBLE
                                   s02(헤드 열림): 양성 OPEN·손 없음 / 음성 CLOSED·PARTIAL·NOT_VISIBLE   (손 있는 CLOSED/OPEN 제외)
- state_focus_v1 → s11(홀더 비움): 양성 holder=empty·head open / 음성 capsule류·head open
"""

import argparse
import json
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from whatnext.d1_verifier import D1ServerClient  # noqa: E402
from whatnext.procedure import load_procedure  # noqa: E402
from whatnext.verifiers.choice_models import D1ChoiceModel  # noqa: E402
from whatnext.verifiers.focus_area_choice import apply_policy  # noqa: E402
from whatnext.verifiers.reference_compare import DEFAULT_CHOICES, build_state  # noqa: E402
from whatnext.verifiers.spatial_relation import _load_image  # noqa: E402

DATA = AI / "server/data"
REF_DIR = DATA / "skills/reference_frames/nespresso_coffee"
POLICY = {"complete_min_prob": 0.80}
STATE_A_SUFFIX = "사진은 지금 수행자 카메라 화면이다. 사진의 상태만 판단한다."


def samples():
    out = []
    ds = json.loads((DATA / "benchmark/static_spatial_v1/dataset.json").read_text(encoding="utf-8"))
    for s in ds["samples"]:
        if s.get("ground_truth"):
            out.append({"id": s["sample_id"], "set": "static_spatial_v1", "step": s["step_id"],
                        "path": DATA / "benchmark/static_spatial_v1" / s["image"], "pos": s["ground_truth"] == "COMPLETE_EVIDENCE"})
    man = json.loads((DATA / "dev/state_head_visibility_v1/manifest.json").read_text(encoding="utf-8"))
    for it in man["items"]:
        st, hand = it["state_label"], it.get("hand")
        p = AI / it["path"]
        if st == "AMBIGUOUS":
            continue
        for step, pos_state in (("s05", "CLOSED"), ("s02", "OPEN")):
            if st == pos_state and hand not in ("none", None):
                continue
            out.append({"id": f"{it['image_id']}@{step}", "set": "head_visibility", "step": step, "path": p,
                        "pos": st == pos_state, "state": st, "viewpoint": it.get("viewpoint"),
                        "derived": bool(it.get("derived_from"))})
    ann = json.loads((DATA / "dev/state_focus_v1/annotations.json").read_text(encoding="utf-8"))
    for it in ann["samples"]:
        if it.get("head") != "open" or it.get("holder") in ("not_visible", None):
            continue
        out.append({"id": it["frame_id"] + "@s11", "set": "state_focus", "step": "s11", "path": AI / it["image"],
                    "pos": it["holder"] == "empty" and it.get("hand") == "none", "state": it["holder"], "hand": it.get("hand"),
                    "viewpoint": it.get("viewpoint")})
    return [s for s in out if Path(s["path"]).is_file()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-start", action="store_true", help="d1 서버가 이미 떠 있음")
    a = ap.parse_args()
    out = AI / "server/runs" / time.strftime("exp_e3_reference_compare_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    proc = load_procedure(DATA / "procedures/nespresso_coffee.v2.json")
    srv = None
    if not a.no_start:
        import d1_server
        srv = d1_server.start(out / "llama_server.log")
        print(f"d1 ready {d1_server.wait_ready(srv):.1f}s", flush=True)
    model = D1ChoiceModel(D1ServerClient(timeout_s=30))
    choices = {c["id"]: c["description"] for c in DEFAULT_CHOICES}
    choices_a = {k: v.replace("마지막 사진(현재 화면)", "사진").replace("마지막 사진", "사진") for k, v in choices.items()}
    rows, ss = [], samples()
    if a.limit:
        ss = ss[:a.limit]
    refs = {}
    try:
        for i, s in enumerate(ss):
            step = proc.step(s["step"])
            cur = _load_image(str(s["path"]), 768)
            if s["step"] not in refs:
                refs[s["step"]] = _load_image(str(REF_DIR / f"{s['step']}.jpg"), 512)
            row = {k: (str(v) if isinstance(v, Path) else v) for k, v in s.items()}
            for cond in ("A_criteria", "B_reference"):
                if cond == "A_criteria":
                    state = (f"작업 단계: {step.instruction}\n완료 기준: {' / '.join(step.criteria.complete)}\n{STATE_A_SUFFIX}")
                    imgs, ch = [cur], choices_a
                else:
                    state, imgs, ch = build_state(step, 1), [refs[s["step"]], cur], choices
                t0 = time.perf_counter()
                try:
                    dec = model.decide(imgs, state, "현재 상태에 가장 잘 맞는 선택지 하나를 고른다.", ch)
                    label, rule, det = apply_policy(dec["probabilities"], DEFAULT_CHOICES, POLICY)
                    row[cond] = {"label": label, "top1": det["top1"], "p_top1": det["p_top1"],
                                 "p_complete": round(dec["probabilities"]["complete"], 4),
                                 "ms": round((time.perf_counter() - t0) * 1000, 1)}
                except Exception as e:
                    row[cond] = {"label": "ERROR", "error": f"{type(e).__name__}: {e}"[:200]}
            rows.append(row)
            if i % 20 == 0:
                print(i, len(ss), row["id"], row["A_criteria"].get("label"), row["B_reference"].get("label"), flush=True)
    finally:
        if srv is not None:
            srv.terminate()
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")
    summ = summarize(rows)
    (out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summ, ensure_ascii=False, indent=1))
    print("→", out)


def summarize(rows):
    import statistics
    out = {}
    for cond in ("A_criteria", "B_reference"):
        per = {}
        for r in rows:
            k = f"{r['set']}:{r['step']}"
            d = per.setdefault(k, {"pos": 0, "neg": 0, "TP": 0, "FC": 0, "errors": 0, "fc_ids": []})
            lab = r[cond]["label"]
            if lab == "ERROR":
                d["errors"] += 1
                continue
            if r["pos"]:
                d["pos"] += 1
                d["TP"] += lab == "COMPLETE_EVIDENCE"
            else:
                d["neg"] += 1
                if lab == "COMPLETE_EVIDENCE":
                    d["FC"] += 1
                    d["fc_ids"].append(r["id"])
        for d in per.values():
            d["coverage"] = round(d["TP"] / d["pos"], 3) if d["pos"] else None
            d["fc_rate"] = round(d["FC"] / d["neg"], 3) if d["neg"] else None
            d["fc_ids"] = d["fc_ids"][:8]
        ms = [r[cond]["ms"] for r in rows if "ms" in r[cond]]
        tot = {"FC": sum(d["FC"] for d in per.values()), "neg": sum(d["neg"] for d in per.values()),
               "TP": sum(d["TP"] for d in per.values()), "pos": sum(d["pos"] for d in per.values())}
        out[cond] = {"per_step": per, "total": tot,
                     "latency_ms_p50": round(statistics.median(ms), 1) if ms else None,
                     "latency_ms_p90": round(sorted(ms)[int(0.9 * (len(ms) - 1))], 1) if ms else None}
    return out


if __name__ == "__main__":
    main()
