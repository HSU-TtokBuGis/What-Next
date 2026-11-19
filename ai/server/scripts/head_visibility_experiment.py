"""s05/s12 '헤드 완전히 닫힘' — Visibility Gate + state 실험 (FocusAreaChoiceVerifier 재사용, 새 모델 없음).

  ai/.venv/Scripts/python server/scripts/head_visibility_experiment.py run

데이터: server/data/dev/state_head_visibility_v1/manifest.json (dev = 정책 결정, regression = 평가 전용·이미 본 데이터)

실행 전에 고정한 설계
- 질문은 전부 Step 지시문 없는 중립 관찰 문구 (question.state). 같은 crop·같은 질문 → s05/s12는 같은 visual state.
- 모든 이미지에 대해 1회: GDINO reference → s04 Focus Area crop → 아래 세 질문 (d1 constrained choice)
    R3  : fully_closed | open | partly_open | hand_on_head | not_visible
    R2  : fully_closed | not_fully_closed | hand_on_head | not_visible
    VIS : region_fully_visible(관찰 가능) | region_partly_cut | region_occluded | region_absent
  geometry (항상 기록): reference_edge_margin_min, required_region_visible_fraction
- 변형
    A  : R3 단독 (기존 min_visible 0.5만)           A2 : R2 단독
    B  : geometry gate + R3                          B2 : geometry gate + R2
    C  : geometry gate + VIS gate + (B/B2 중 dev에서 더 나은 표현)
  geometry gate = reference box가 네 경계 어디에도 0.005 이내로 닿지 않음 AND required region 가시 비율 ≥ 0.95
                  (값은 기하 의미로 미리 정함: 기준이 잘리지 않았고, 판단 영역이 화면 안에 거의 다 들어옴)
- GT (s05·s12 동일): 양성 = CLOSED & 손이 헤드를 잡지 않음
                    음성 = OPEN · PARTIAL · NOT_VISIBLE · AMBIGUOUS (COMPLETE 금지)
                    제외 = CLOSED & 손이 헤드를 누름(진행 중) — 정책·FC·recall에서 제외하고 COMPLETE 수만 따로 보고
- 정책 (dev만): complete_min_prob = max(0.50, floor_0.05(dev 음성 중 stage 2까지 온 것의 top1=fully_closed 최대 p) + 0.05)
                > 0.95 이면 REJECT.  VIS 문턱 = max(0.50, floor_0.05(dev NOT_VISIBLE 중 top1=관찰가능인 것의 최대 p_observable) + 0.05)
- 승격 기준: dev FC = 0, regression FC = 0 (OPEN·PARTIAL·NOT_VISIBLE 각각 0), CLOSED recall ≥ 0.5 (전체·iPhone 각각),
             verifier latency p90 ≤ 2000 ms. 통과해도 pristine holdout이 없으므로 'offline 통과'까지만 주장한다.
"""

import json
import statistics
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

DS = AI / "server/data/dev/state_head_visibility_v1/manifest.json"
S04 = AI / "server/data/verification_specs/nespresso_coffee/prototype/s04.json"
CAND = AI / "server/data/verification_specs/nespresso_coffee/candidates"
C, I, U = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN"

STATE_Q = "관찰 대상: 사진에 보이는 기계 윗부분 덮개(헤드). 지금 보이는 모습만 보고 아래 중 하나를 고른다."
R3 = [("fully_closed", "덮개가 끝까지 내려와 본체와 빈틈 없이 맞닿아 닫혀 있다.", C),
      ("open", "덮개가 위로 들려 있어 그 아래 안쪽 부품(둥근 홀더)이 드러나 보인다.", I),
      ("partly_open", "덮개가 중간 높이에 있다. 본체와의 사이에 틈이 보이거나 비스듬하다.", I),
      ("hand_on_head", "손이 덮개나 손잡이를 잡거나 누르고 있다.", U),
      ("not_visible", "덮개가 잘리거나 가려져 닫힘 여부를 판단할 수 없다.", U)]
R2 = [("fully_closed", "덮개가 끝까지 내려와 본체와 빈틈 없이 맞닿아 닫혀 있다.", C),
      ("not_fully_closed", "덮개가 위로 들려 있거나, 중간 높이에 있거나, 본체와의 사이에 틈이 보인다.", I),
      ("hand_on_head", "손이 덮개나 손잡이를 잡거나 누르고 있다.", U),
      ("not_visible", "덮개가 잘리거나 가려져 닫힘 여부를 판단할 수 없다.", U)]
VIS_Q = "관찰 대상: 사진에 기계 윗부분 덮개(헤드)가 판단할 수 있을 만큼 보이는지만 고른다. 열림/닫힘은 고르지 않는다."
VIS = [("region_fully_visible", "덮개 전체(윗면과 아래 경계)가 사진 안에 보인다.", True),
       ("region_partly_cut", "덮개 일부가 사진 가장자리 밖으로 잘려 있다.", False),
       ("region_occluded", "손이나 물건이 덮개의 대부분을 가리고 있다.", False),
       ("region_absent", "사진에 덮개가 보이지 않는다 (본체 아랫부분이나 다른 곳만 보인다).", False)]
EDGE, RMIN = 0.005, 0.95


def gt(it):
    st, hand = it["state_label"], it["hand"]
    if st == "CLOSED":
        return "EXCLUDED" if hand == "on_head" else C
    return "NEG"


def floor05(x):
    return int(x / 0.05 + 1e-9) * 0.05


def spec_dict(choices, policy=None, observability=None, provenance=None, step="s05"):
    s04 = json.loads(S04.read_text(encoding="utf-8"))
    d = {"spec_version": "verification_spec/1", "spec_id": f"nespresso_coffee.{step}.head_closed.visibility_gated.v1",
         "procedure_id": "nespresso_coffee", "step_id": step, "verifier_type": "focus_area_choice", "trigger": "user_check",
         "detector": dict(s04["detector"]), "detection_groups": {"base": ["coffee machine"]},
         "reference_object": dict(s04["reference_object"]), "target_object": {"label": "head", "note": "설명용"},
         "focus_area": {**s04["focus_area"], "description": "기계 윗부분(덮개와 그 주변)을 확대한 사진"},
         "question": {"state": STATE_Q},
         "choices": [{"id": i, "description": d_, "evidence": e} for i, d_, e in choices],
         "confidence_policy": policy or {"complete_min_prob": None, "complete_min_margin": None, "incomplete_min_prob": None},
         "model": dict(s04["model"]), "provenance": provenance or {}}
    if observability is not None:
        d["observability"] = observability
    return d


def run():
    import d1_server as srv
    from s04_focus_choice_experiment import detector
    from whatnext.benchmark import ImageSample
    from whatnext.d1_verifier import D1ServerClient
    from whatnext.procedure import load_procedure
    from whatnext.verifiers import VerificationSpec, build_verifier
    from whatnext.verifiers.choice_models import D1ChoiceModel

    out = AI / "server/runs" / time.strftime("head_visibility_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    items = json.loads(DS.read_text(encoding="utf-8"))["items"]
    step = load_procedure(AI / "server/data/procedures/nespresso_coffee.v2.json").step("s05")
    det, _ = detector()
    proc = srv.start(out / "llama_server.log")
    rows = []
    try:
        srv.wait_ready(proc)
        model = D1ChoiceModel(D1ServerClient(timeout_s=60.0))
        # observability를 '측정만' 하도록 (gate 값 None) → 모든 이미지의 geometry와 세 질문 확률을 기록
        v = build_verifier(VerificationSpec.from_dict(spec_dict(R3, observability={"reference_edge_margin": None,
                                                                                     "min_region_visible_fraction": None})),
                           det, choice_model=model)
        for it in items:
            t0 = time.perf_counter()
            v.assess(step, ImageSample(it["image_id"], "s05", AI / it["path"], U))
            ev = v.last
            t_r3 = (time.perf_counter() - t0) * 1000
            row = {"image_id": it["image_id"], "sha256": it["sha256"], "source": it["source"], "split": it["split"],
                   "viewpoint": it["viewpoint"], "state_label": it["state_label"], "visibility_label": it["visibility_label"],
                   "hand": it["hand"], "gt": gt(it), "rule_pre": ev.get("rule"), "obs": ev.get("observability"),
                   "focus_visible": ev.get("focus_area_visible_fraction"),
                   "r3": (ev.get("decision") or {}).get("probabilities"), "r2": None, "vis": None,
                   "ms_r3": round(t_r3, 1), "ms_model": (ev.get("latency_ms") or {}).get("model")}
            if v.last_crop is not None:
                for key, q, ch in (("r2", STATE_Q, R2), ("vis", VIS_Q, VIS)):
                    t1 = time.perf_counter()
                    row[key] = model.decide(v.last_crop, q, "사진에 보이는 현재 상태에 가장 잘 맞는 선택지 하나를 고른다.",
                                            {c[0]: c[1] for c in ch})["probabilities"]
                    row["ms_" + key] = round((time.perf_counter() - t1) * 1000, 1)
            rows.append(row)
        print("collected", len(rows), flush=True)
    finally:
        proc.terminate()
    (out / "raw.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    analyze(out, rows)


def geom_ok(r):
    o = r["obs"] or {}
    m = o.get("reference_edge_margin_min")
    return r["r3"] is not None and m is not None and m > EDGE and o.get("required_region_visible_fraction", 0) >= RMIN


def vis_ok(r, tau):
    if not r["vis"]:
        return False
    obsv = {c[0]: c[2] for c in VIS}
    top = max(r["vis"], key=r["vis"].get)
    p_obs = sum(p for k, p in r["vis"].items() if obsv[k])
    return obsv[top] and p_obs >= tau


def predict(r, rep, use_geom, tau_vis, pmin):
    probs = r[rep]
    if probs is None:
        return U, "no_crop"
    if use_geom and not geom_ok(r):
        return U, "geometry_gate"
    if tau_vis is not None and not vis_ok(r, tau_vis):
        return U, "visibility_gate"
    top = max(probs, key=probs.get)
    if top == "fully_closed":
        return (C, "complete") if probs[top] >= pmin else (U, "low_prob")
    ev = {c[0]: c[2] for c in (R3 if rep == "r3" else R2)}[top]
    return ev, top


def policy_for(rows, rep, use_geom, tau_vis):
    neg = []
    for r in rows:
        if r["split"] != "dev" or r["gt"] != "NEG" or r[rep] is None:
            continue
        if use_geom and not geom_ok(r):
            continue
        if tau_vis is not None and not vis_ok(r, tau_vis):
            continue
        top = max(r[rep], key=r[rep].get)
        if top == "fully_closed":
            neg.append(r[rep][top])
    pmin = round(max(0.50, floor05(max(neg)) + 0.05), 2) if neg else 0.50
    return pmin, sorted(neg, reverse=True)[:5]


def tau_vis_for(rows):
    obsv = {c[0]: c[2] for c in VIS}
    ps = []
    for r in rows:
        if r["split"] == "dev" and r["state_label"] == "NOT_VISIBLE" and r["vis"]:
            top = max(r["vis"], key=r["vis"].get)
            if obsv[top]:
                ps.append(sum(p for k, p in r["vis"].items() if obsv[k]))
    return round(max(0.50, floor05(max(ps)) + 0.05), 2) if ps else 0.50


def summarize(rows, preds):
    out = {}
    for split in ("dev", "regression", "all"):
        xs = [(r, p) for r, p in zip(rows, preds) if split == "all" or r["split"] == split]
        pos = [(r, p) for r, p in xs if r["gt"] == C]
        s = {"n": len(xs), "closed_n": len(pos),
             "closed_recall": round(sum(p[0] == C for _, p in pos) / len(pos), 3) if pos else None,
             "closed_recall_iphone": None, "fc": {}, "fc_ids": [],
             "unknown_rate": round(sum(p[0] == U for _, p in xs) / len(xs), 3) if xs else None,
             "hand_on_head_closed_complete": sum(1 for r, p in xs if r["gt"] == "EXCLUDED" and p[0] == C),
             "hand_on_head_closed_n": sum(1 for r, _ in xs if r["gt"] == "EXCLUDED")}
        ip = [(r, p) for r, p in pos if "iphone" in r["viewpoint"]]
        if ip:
            s["closed_recall_iphone"] = round(sum(p[0] == C for _, p in ip) / len(ip), 3)
            s["closed_n_iphone"] = len(ip)
        for st in ("OPEN", "PARTIAL", "NOT_VISIBLE", "AMBIGUOUS"):
            neg = [(r, p) for r, p in xs if r["state_label"] == st]
            s["fc"][st] = f"{sum(p[0] == C for _, p in neg)}/{len(neg)}"
            s["fc_ids"] += [r["image_id"] for r, p in neg if p[0] == C]
        s["fc_total"] = len(s["fc_ids"])
        out[split] = s
    return out


def analyze(out, rows):
    tau_vis = tau_vis_for(rows)
    variants = {"A": ("r3", False, None), "A2": ("r2", False, None), "B": ("r3", True, None), "B2": ("r2", True, None)}
    report = {"tau_vis": tau_vis, "variants": {}, "geometry_gate": {"edge_margin": EDGE, "min_region_visible_fraction": RMIN}}
    for name, (rep, g, tv) in variants.items():
        pmin, negp = policy_for(rows, rep, g, tv)
        preds = [predict(r, rep, g, tv, pmin) for r in rows]
        report["variants"][name] = {"rep": rep, "geometry": g, "tau_vis": tv, "complete_min_prob": pmin, "rejected": pmin > 0.95,
                                    "dev_negative_closed_p": negp, **summarize(rows, preds)}
    # C: geometry + VIS + dev에서 더 나은 B 계열 (dev FC 적은 것 → dev recall 높은 것)
    best = min(("B", "B2"), key=lambda k: (report["variants"][k]["dev"]["fc_total"], -(report["variants"][k]["dev"]["closed_recall"] or 0)))
    rep = report["variants"][best]["rep"]
    pmin, negp = policy_for(rows, rep, True, tau_vis)
    preds = [predict(r, rep, True, tau_vis, pmin) for r in rows]
    report["variants"]["C"] = {"rep": rep, "geometry": True, "tau_vis": tau_vis, "complete_min_prob": pmin, "rejected": pmin > 0.95,
                               "chosen_from": best, "dev_negative_closed_p": negp, **summarize(rows, preds)}
    lat_one = [r["ms_r3"] for r in rows]
    lat_two = [r["ms_r3"] + (r.get("ms_vis") or 0) for r in rows]
    report["latency_ms"] = {"single_inference_p50": statistics.median(lat_one), "single_inference_p90": sorted(lat_one)[int(0.9 * (len(lat_one) - 1))],
                            "with_visibility_question_p50": statistics.median(lat_two),
                            "with_visibility_question_p90": sorted(lat_two)[int(0.9 * (len(lat_two) - 1))],
                            "model_only_p50": statistics.median([r["ms_model"] for r in rows if r["ms_model"]])}
    gate = {}
    for name, v in report["variants"].items():
        lat90 = report["latency_ms"]["with_visibility_question_p90" if name == "C" else "single_inference_p90"]
        gate[name] = {"dev_fc0": v["dev"]["fc_total"] == 0, "regression_fc0": v["regression"]["fc_total"] == 0,
                      "recall_ge_0.5": (v["all"]["closed_recall"] or 0) >= 0.5,
                      "iphone_recall_ge_0.5": (v["all"]["closed_recall_iphone"] or 0) >= 0.5,
                      "latency_p90_le_2000": lat90 <= 2000, "policy_not_rejected": not v["rejected"]}
        gate[name]["offline_pass"] = all(gate[name].values())
    report["gate"] = gate
    # 이미지별 기록 (37번 요구 필드)
    per = []
    for r in rows:
        rec = {k: r[k] for k in ("image_id", "sha256", "source", "split", "state_label", "visibility_label", "hand", "gt")}
        for name, v in report["variants"].items():
            rec[f"pred_{name}"] = predict(r, v["rep"], v["geometry"], v["tau_vis"], v["complete_min_prob"])
        rec["r3_top"] = max(r["r3"], key=r["r3"].get) if r["r3"] else None
        rec["r3_p"] = round(max(r["r3"].values()), 3) if r["r3"] else None
        rec["geometry"] = r["obs"]
        rec["latency_ms"] = r["ms_r3"]
        per.append(rec)
    (out / "per_image.json").write_text(json.dumps(per, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for name, v in report["variants"].items():
        print(name, v["rep"], "geom" if v["geometry"] else "-", "vis" if v["tau_vis"] else "-", "pmin", v["complete_min_prob"],
              "| dev FC", v["dev"]["fc"], "recall", v["dev"]["closed_recall"], "| reg FC", v["regression"]["fc"], "recall",
              v["regression"]["closed_recall"], "| all recall", v["all"]["closed_recall"], "iphone", v["all"]["closed_recall_iphone"],
              "unk", v["all"]["unknown_rate"], "| PASS" if gate[name]["offline_pass"] else "| HOLD", v["all"]["fc_ids"])
    print("latency", report["latency_ms"], "tau_vis", tau_vis)
    print(out)


def chosen_spec(step, report):
    v = report["variants"]["B"]
    obs = {"reference_edge_margin": EDGE, "min_region_visible_fraction": RMIN,
           "note": "기준 box가 화면 경계에 닿지 않고(잘리지 않음), 판단 영역이 화면 안에 95% 이상일 때만 state를 묻는다"}
    prov = {"status": "CANDIDATE — offline 통과 (variant B: geometry gate + 3상태 중립 질문). prototype 승격 전",
            "dataset": str(DS.relative_to(AI)), "run": report.get("run"), "policy_rule": "max(0.50, floor_0.05(dev 음성 top1=fully_closed 최대 p)+0.05)",
            "offline_summary": {k: v[k] for k in ("dev", "regression", "all")}, "gate": report["gate"]["B"],
            "shared_with": ["s05", "s12"], "note": "s05·s12는 같은 질문·같은 영역·같은 정책 (step_id·spec_id만 다름)",
            "created": time.strftime("%Y-%m-%d %H:%M:%S")}
    d = spec_dict(R3, {"complete_min_prob": v["complete_min_prob"], "complete_min_margin": None, "incomplete_min_prob": None},
                  obs, prov, step=step)
    return d


def export(run_dir):
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    report["run"] = run_dir.name
    CAND.mkdir(parents=True, exist_ok=True)
    for step in ("s05", "s12"):
        p = CAND / f"{step}.head_closed.visibility_gated.json"
        p.write_text(json.dumps(chosen_spec(step, report), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(p)


def verify(run_dir):
    """저장 frame 회귀: candidate spec을 core verifier(gate 실제 적용)로 다시 돌려 offline 분석(B)과 같은지 본다."""
    import d1_server as srv
    from s04_focus_choice_experiment import detector
    from whatnext.benchmark import ImageSample
    from whatnext.d1_verifier import D1ServerClient
    from whatnext.procedure import load_procedure
    from whatnext.verifiers import VerificationSpec, build_verifier
    from whatnext.verifiers.choice_models import D1ChoiceModel
    per = {p["image_id"]: p for p in json.loads((run_dir / "per_image.json").read_text(encoding="utf-8"))}
    items = json.loads(DS.read_text(encoding="utf-8"))["items"]
    proc_def = load_procedure(AI / "server/data/procedures/nespresso_coffee.v2.json")
    det, _ = detector()
    out = run_dir / "saved_frame_regression"
    out.mkdir(exist_ok=True)
    proc = srv.start(out / "llama_server.log")
    res = []
    try:
        srv.wait_ready(proc)
        model = D1ChoiceModel(D1ServerClient(timeout_s=60.0))
        for step in ("s05", "s12"):
            sp = VerificationSpec.load(CAND / f"{step}.head_closed.visibility_gated.json")
            v = build_verifier(sp, det, choice_model=model)
            for it in items:
                t0 = time.perf_counter()
                r = v.assess(proc_def.step(step), ImageSample(it["image_id"], step, AI / it["path"], U))
                res.append({"step": step, "image_id": it["image_id"], "state_label": it["state_label"], "gt": gt(it), "split": it["split"],
                            "label": r.label, "rule": v.last.get("rule"), "ms": round((time.perf_counter() - t0) * 1000, 1),
                            "offline_B": per[it["image_id"]]["pred_B"][0]})
    finally:
        proc.terminate()
    agree = sum(r["label"] == r["offline_B"] for r in res)
    s05 = {r["image_id"]: r["label"] for r in res if r["step"] == "s05"}
    s12 = {r["image_id"]: r["label"] for r in res if r["step"] == "s12"}
    fc = [r for r in res if r["label"] == C and r["gt"] != C]
    summ = {"n": len(res), "agree_with_offline_B": agree, "s05_equals_s12": s05 == s12, "false_complete": len(fc),
            "false_complete_ids": [(r["step"], r["image_id"], r["state_label"]) for r in fc],
            "closed_recall": round(sum(r["label"] == C for r in res if r["gt"] == C) / max(1, sum(r["gt"] == C for r in res)), 3),
            "rules": {k: sum(r["rule"] == k for r in res) for k in sorted({r["rule"] for r in res})},
            "latency_p50": statistics.median(r["ms"] for r in res), "latency_p90": sorted(r["ms"] for r in res)[int(0.9 * (len(res) - 1))],
            "disagreements": [r for r in res if r["label"] != r["offline_B"]][:10]}
    (out / "result.json").write_text(json.dumps({"summary": summ, "rows": res}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summ, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run()
    elif sys.argv[1] == "export":
        export(Path(sys.argv[2]))
    elif sys.argv[1] == "verify":
        verify(Path(sys.argv[2]))
    elif sys.argv[1] == "analyze":
        d = Path(sys.argv[2])
        analyze(d, json.loads((d / "raw.json").read_text(encoding="utf-8")))
