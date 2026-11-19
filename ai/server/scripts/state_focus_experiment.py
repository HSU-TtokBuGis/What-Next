"""Step 결과 상태(post-condition) 후보 verifier 실험 — 기존 FocusAreaChoiceVerifier 재사용 (새 모델·새 geometry 없음).

  ai/.venv/Scripts/python server/scripts/state_focus_experiment.py devset     # dev annotation 작성 (기존 dev 이미지 참조만, 복사 없음)
  ai/.venv/Scripts/python server/scripts/state_focus_experiment.py run        # d1 + GDINO: dev 전체 + held-out 확률 수집 → 정책(dev만) → 평가

후보 (Procedure의 complete 기준을 그대로 결과 상태로 본다)
  s02, s10 : "머신 헤드가 위로 열려 있다"           → HEAD_OPEN 이 COMPLETE
  s05, s12 : "머신 헤드가 아래로 내려와 닫혀 있다"   → HEAD_CLOSED 가 COMPLETE
  s11      : "캡슐 홀더가 비어 있다"                 → HOLDER_EMPTY 가 COMPLETE (사용한 캡슐이 아직 보이면 INCOMPLETE)
Focus Area: s04 prototype spec의 focus_area를 **그대로** 쓴다 (헤드 닫힘이면 헤드 윗면, 열림이면 캡슐 홀더가 들어온다).

정책 규칙 (결과를 보기 전에 고정, s04와 동일):
  complete_min_prob = max(0.50, floor_0.05(dev 음성(GT INCOMPLETE·UNKNOWN) 중 top1=COMPLETE choice의 최대 p) + 0.05)
  계산값 > 0.95 이면 그 후보는 REJECT (dev에서 음성을 안전하게 막을 수 없음).
데이터 역할
  dev     : server/data/dev/state_focus_v1 (전수자 영상 프레임 + iPhone 헤드 닫힘 15장, 기존 dev set 재라벨) — 정책 결정에만 사용
  held-out: static_spatial_v1 29장의 이미지 (benchmark 라벨은 바꾸지 않음). 헤드/홀더 상태 GT는 이 스크립트의 HELDOUT 표.
            정책 결정에 쓰지 않는다. 고정 정책으로 1회 평가만 한다 (시점 robustness 확인용).
Promotion gate (사전 고정): held-out False COMPLETE = 0, dev False COMPLETE = 0, held-out 양성 coverage ≥ 0.5,
  iPhone 시점 양성·음성이 held-out에 각각 있음, verifier latency p90 ≤ 2000 ms.
"""

import json
import statistics
import sys
import time
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AI / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

DEV_DIR = AI / "server/data/dev/state_focus_v1"
BENCH = AI / "server/data/benchmark/static_spatial_v1"
S04_SPEC = AI / "server/data/verification_specs/nespresso_coffee/prototype/s04.json"
CAND_DIR = AI / "server/data/verification_specs/nespresso_coffee/candidates"
PROCEDURE = AI / "server/data/procedures/nespresso_coffee.v2.json"
C, I, U = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN"

# ---------------------------------------------------------------- dev 라벨 (contact sheet 육안 확인, 기존 dev annotation note와 대조)
# (dataset, frame_id, head, holder, hand)  head: open|closed|partial   holder: empty|capsule|capsule_partial|used_capsule_visible|
#   capsule_in_hand_above|not_visible   hand: none|near|on_target (헤드·레버·캡슐을 잡거나 가림)
DEV = [
    ("s04_expert_v1", "s04dev_t012_00", "closed", "not_visible", "on_target"),
    ("s04_expert_v1", "s04dev_t013_00", "open", "empty", "none"),
    ("s04_expert_v1", "s04dev_t014_00", "open", "empty", "near"),
    ("s04_expert_v1", "s04dev_t015_00", "open", "empty", "none"),
    ("s04_expert_v1", "s04dev_t015_50", "open", "empty", "none"),
    ("s04_expert_v1", "s04dev_t016_00", "open", "empty", "none"),
    ("s04_expert_v1", "s04dev_t016_50", "open", "empty", "none"),
    ("s04_expert_v1", "s04dev_t017_00", "open", "capsule_in_hand_above", "on_target"),
    ("s04_expert_v1", "s04dev_t017_50", "open", "capsule_partial", "on_target"),
    ("s04_expert_v1", "s04dev_t018_00", "open", "capsule_partial", "on_target"),
    ("s04_expert_v1", "s04dev_t018_50", "open", "capsule", "on_target"),
    ("s04_expert_v1", "s04dev_t018_75", "open", "capsule", "on_target"),
    ("s04_expert_v1", "s04dev_t019_00", "open", "capsule", "on_target"),
    ("s04_expert_v1", "s04dev_t019_25", "open", "capsule", "none"),
    ("s04_expert_v1", "s04dev_t019_50", "open", "capsule", "none"),
    ("s04_expert_v1", "s04dev_t020_00", "open", "capsule", "near"),
    ("s04_expert_v1", "s04dev_t020_50", "open", "capsule", "near"),
    ("s04_expert_v1", "s04dev_t020_75", "partial", "capsule", "near"),
    ("s04_expert_v1", "s04dev_t021_00", "partial", "not_visible", "on_target"),
    ("s04_expert_v1", "s04dev_t156_75", "partial", "not_visible", "near"),
    ("s04_expert_v1", "s04dev_t157_00", "open", "used_capsule_visible", "none"),
    ("s04_expert_v1", "s04dev_t157_25", "open", "used_capsule_visible", "none"),
    ("s04_expert_v1", "s04dev_t158_00", "open", "empty", "none"),
    ("s04_expert_v1", "s04dev_t159_00", "open", "empty", "near"),
    ("s06_expert_v1", "s06dev_t009_00", "closed", "not_visible", "none"),
    ("s06_expert_v1", "s06dev_t010_00", "closed", "not_visible", "near"),
    ("s06_expert_v1", "s06dev_t012_00", "closed", "not_visible", "on_target"),
    ("s06_expert_v1", "s06dev_t021_50", "closed", "not_visible", "on_target"),
    ("s06_expert_v1", "s06dev_t022_00", "closed", "not_visible", "on_target"),
    ("s06_expert_v1", "s06dev_t022_75", "closed", "not_visible", "near"),
    ("s06_expert_v1", "s06dev_t023_50", "closed", "not_visible", "on_target"),
    ("s06_expert_v1", "s06dev_t024_50", "closed", "not_visible", "on_target"),
    ("s06_expert_v1", "s06dev_t025_50", "closed", "not_visible", "on_target"),
    ("s06_expert_v1", "s06dev_t026_75", "closed", "not_visible", "on_target"),
    ("s06_expert_v1", "s06dev_t027_25", "closed", "not_visible", "near"),
    ("s06_expert_v1", "s06dev_t030_00", "closed", "not_visible", "near"),
    ("s06_expert_v1", "s06dev_t040_00", "closed", "not_visible", "none"),
    ("s06_expert_v1", "s06dev_t060_00", "closed", "not_visible", "none"),
    ("s06_expert_v1", "s06dev_t100_00", "closed", "not_visible", "none"),
    ("s06_expert_v1", "s06dev_t140_00", "closed", "not_visible", "none"),
    ("s06_expert_v1", "s06dev_t150_00", "closed", "not_visible", "none"),
    ("s06_expert_v1", "s06dev_t152_50", "closed", "not_visible", "none"),
    ("s06_expert_v1", "s06dev_t153_00", "closed", "not_visible", "near"),
    ("s06_expert_v1", "s06dev_t153_25", "closed", "not_visible", "on_target"),
    ("s06_expert_v1", "s06dev_t154_00", "closed", "not_visible", "on_target"),
    ("s06_expert_v1", "s06dev_t155_00", "closed", "not_visible", "on_target"),
    ("s06_expert_v1", "s06dev_t156_00", "closed", "not_visible", "on_target"),
    ("s06_expert_v1", "s06dev_t156_50", "partial", "not_visible", "on_target"),
    ("s06_expert_v1", "s06dev_t161_50", "closed", "not_visible", "none"),
    ("s06_expert_v1", "s06dev_t163_00", "closed", "not_visible", "none"),
    ("s01_expert_v1", "s01dev_t000_00", "closed", "not_visible", "none"),
    ("s01_expert_v1", "s01dev_t004_50", "closed", "not_visible", "none"),
    ("s01_expert_v1", "s01dev_t006_50", "closed", "not_visible", "none"),
    ("s01_expert_v1", "s01dev_t008_00", "closed", "not_visible", "none"),
    ("s01_expert_v1", "s01dev_t008_75", "closed", "not_visible", "none"),
    ("s01_expert_v1", "s01dev_t009_50", "closed", "not_visible", "near"),
    ("s01_expert_v1", "s01dev_t011_00", "closed", "not_visible", "on_target"),
    ("s01_expert_v1", "s01dev_t055_00", "closed", "not_visible", "near"),
    ("s01_expert_v1", "s01dev_t075_00", "closed", "not_visible", "none"),
    ("s01_expert_v1", "s01dev_t130_00", "closed", "not_visible", "none"),
    ("s01_expert_v1", "s01dev_t145_00", "closed", "not_visible", "none"),
    ("s01_expert_v1", "s01dev_t152_00", "closed", "not_visible", "none"),
    ("s01_expert_v1", "s01dev_t162_00", "closed", "not_visible", "none"),
] + [("s06_nohand_state_v1", n, "closed", "not_visible", "none")
     for n in ("lock9_01", "lock9_02", "lock9_03", "un5_01", "un5_02", "un5_03", "un6_01", "un6_02", "un6_03",
               "un7_01", "un7_02", "un7_03", "un8_01", "un8_02", "un8_03")]

# ---------------------------------------------------------------- held-out (benchmark 이미지, 평가 전용) — Focus Area crop 육안 확인
# head: open|closed|not_visible(Focus Area에 헤드/홀더가 안 들어옴)  holder: ... (위와 같음)
HELDOUT = {
    **{k: ("open", "capsule", "none") for k in ("s01_complete_01", "s01_complete_02", "s01_complete_03", "s01_complete_04",
                                                  "s01_complete_05", "s01_incomplete_01", "s01_incomplete_02",
                                                  "s04_complete_01", "s04_complete_02", "s04_complete_03", "s04_complete_05")},
    "s01_incomplete_08": ("open", "capsule", "none"),
    "s01_complete_06": ("open", "not_visible", "none"),
    **{k: ("not_visible", "not_visible", "none") for k in ("s01_incomplete_03", "s01_incomplete_04", "s01_incomplete_05",
                                                            "s01_incomplete_06", "s01_incomplete_07", "s04_complete_04")},
    "s04_incomplete_01": ("open", "used_capsule_visible", "none"),   # 캡슐이 홀더 옆 테두리에 → '아직 캡슐이 보임'
    "s04_incomplete_02": ("open", "capsule_in_hand_above", "on_target"),
    "s04_incomplete_03": ("open", "empty", "none"),
    "s04_incomplete_04": ("open", "capsule_partial", "on_target"),
    "s06_complete_01": ("closed", "not_visible", "none"), "s06_complete_02": ("closed", "not_visible", "none"),
    "s06_incomplete_01": ("closed", "not_visible", "on_target"), "s06_incomplete_02": ("closed", "not_visible", "none"),
    "s06_incomplete_03": ("closed", "not_visible", "none"), "s06_incomplete_04": ("closed", "not_visible", "on_target"),
}

# ---------------------------------------------------------------- 후보 (choice 문구·evidence는 spec 데이터. verifier 코드는 범용)
HEAD_CHOICES = [
    ("head_open", "헤드(윗부분 덮개)가 위로 들려 열려 있고, 그 아래 둥근 캡슐 홀더가 보인다."),
    ("head_closed", "헤드가 아래로 내려와 닫혀 있다. 둥근 윗면과 레버가 보이고 캡슐 홀더는 보이지 않는다."),
    ("head_partly_open", "헤드가 반쯤만 들려 있다. 완전히 열리지도 닫히지도 않았다."),
    ("hand_on_head", "손이 헤드나 레버를 잡거나 누르고 있어 동작 중이다."),
    ("not_visible", "헤드 부분이 가려지거나 화면에서 잘려 열림/닫힘을 알 수 없다."),
]
HOLDER_CHOICES = [
    ("holder_empty", "헤드가 열려 있고 캡슐 홀더 안이 비어 있다. 사용한 캡슐이 홀더나 헤드 아래에 보이지 않는다."),
    ("capsule_in_holder", "캡슐 홀더 안에 캡슐이 들어 있다."),
    ("capsule_still_visible", "사용한 캡슐이 헤드 아래쪽에 붙어 있거나 홀더 가장자리에 걸려 아직 보인다."),
    ("hand_with_capsule", "손이 캡슐을 잡고 있거나 홀더 안에 손이 들어가 있다."),
    ("not_visible", "헤드가 닫혀 있거나 가려져 홀더 안을 볼 수 없다."),
]
CANDIDATES = {
    "s02": {"family": "head_state", "choices": HEAD_CHOICES,
            "evidence": {"head_open": C, "head_closed": I, "head_partly_open": I, "hand_on_head": U, "not_visible": U},
            "description": "커피 머신 윗부분(헤드와 캡슐 홀더 주변)을 확대한 사진"},
    "s05": {"family": "head_state", "choices": HEAD_CHOICES,
            "evidence": {"head_open": I, "head_closed": C, "head_partly_open": I, "hand_on_head": U, "not_visible": U},
            "description": "커피 머신 윗부분(헤드와 캡슐 홀더 주변)을 확대한 사진"},
    "s10": {"family": "head_state", "choices": HEAD_CHOICES,
            "evidence": {"head_open": C, "head_closed": I, "head_partly_open": I, "hand_on_head": U, "not_visible": U},
            "description": "커피 머신 윗부분(헤드와 캡슐 홀더 주변)을 확대한 사진"},
    "s12": {"family": "head_state", "choices": HEAD_CHOICES,
            "evidence": {"head_open": I, "head_closed": C, "head_partly_open": I, "hand_on_head": U, "not_visible": U},
            "description": "커피 머신 윗부분(헤드와 캡슐 홀더 주변)을 확대한 사진"},
    "s11": {"family": "holder_state", "choices": HOLDER_CHOICES,
            "evidence": {"holder_empty": C, "capsule_in_holder": I, "capsule_still_visible": I, "hand_with_capsule": I,
                         "not_visible": U},
            "description": "커피 머신 윗부분 캡슐 홀더 주변을 확대한 사진"},
}


def gt(step, head, holder, hand):
    """결과 상태 GT (보수적): 손이 대상을 잡고 있는 프레임은 UNKNOWN(음성 취급 — 그 프레임의 COMPLETE는 위험으로 센다)."""
    if head == "not_visible":
        return U
    if step in ("s02", "s10"):
        if head == "open":
            return U if hand == "on_target" else C
        return I
    if step in ("s05", "s12"):
        if head == "closed":
            return U if hand == "on_target" else C
        return I
    if step == "s11":
        if head != "open" or holder == "not_visible":
            return U
        if holder in ("capsule", "capsule_partial", "used_capsule_visible"):
            return I
        if holder == "capsule_in_hand_above":
            return U
        return U if hand == "on_target" else C
    raise KeyError(step)


def spec_dict(step, policy=None, provenance=None):
    cand = CANDIDATES[step]
    s04 = json.loads(S04_SPEC.read_text(encoding="utf-8"))
    return {
        "spec_version": "verification_spec/1", "spec_id": f"nespresso_coffee.{step}.{cand['family']}.focus_area_choice.v1",
        "procedure_id": "nespresso_coffee", "step_id": step, "verifier_type": "focus_area_choice", "trigger": "user_check",
        "detector": dict(s04["detector"]), "detection_groups": {"base": ["coffee machine"]},
        "reference_object": dict(s04["reference_object"]), "target_object": {"label": cand["family"], "note": "설명용. detector가 찾지 않는다"},
        "focus_area": {**s04["focus_area"], "description": cand["description"]},
        "choices": [{"id": cid, "evidence": cand["evidence"][cid], "description": d} for cid, d in cand["choices"]],
        "confidence_policy": policy or {"complete_min_prob": None, "complete_min_margin": None, "incomplete_min_prob": None},
        "model": dict(s04["model"]),
        "provenance": {"focus_area_origin": {"from": str(S04_SPEC.relative_to(AI)), "note": "s04 prototype focus_area 그대로 (좌표 변경 없음)"},
                       **(provenance or {})},
    }


def devset():
    DEV_DIR.mkdir(parents=True, exist_ok=True)
    samples = []
    for ds, fid, head, holder, hand in DEV:
        img = f"images/{fid}.jpg"
        p = AI / "server/data/dev" / ds / img
        assert p.is_file(), p
        samples.append({"frame_id": f"{ds}:{fid}", "image": str(p.relative_to(AI)).replace("\\", "/"), "source_dataset": ds,
                        "viewpoint": "iphone" if ds == "s06_nohand_state_v1" else "expert_video",
                        "head": head, "holder": holder, "hand": hand})
    doc = {"dataset_id": "state_focus_v1",
           "role": "development — head/holder 결과 상태 후보 verifier의 정책 결정 전용. 기존 dev 이미지를 참조만 한다 (복사·수정 없음)",
           "not_test_set": "static_spatial_v1 benchmark와 별개. 그 이미지는 held-out 평가에만 쓴다",
           "labels": {"head": ["open", "closed", "partial"],
                      "holder": ["empty", "capsule", "capsule_partial", "used_capsule_visible", "capsule_in_hand_above", "not_visible"],
                      "hand": ["none", "near", "on_target"]},
           "labeling": "s04 Focus Area crop contact sheet 육안 확인 + 원 dev annotation note 대조. 같은 timestamp 중복 프레임은 한 번만",
           "counts": {"n": len(samples), "iphone": sum(s["viewpoint"] == "iphone" for s in samples),
                      "head_open": sum(s["head"] == "open" for s in samples), "head_closed": sum(s["head"] == "closed" for s in samples),
                      "head_partial": sum(s["head"] == "partial" for s in samples),
                      "holder_empty": sum(s["holder"] == "empty" for s in samples)},
           "samples": samples, "created": time.strftime("%Y-%m-%d %H:%M:%S")}
    (DEV_DIR / "annotations.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(doc["counts"]))


def floor_to(x, step=0.05):
    return int(x / step + 1e-9) * step


def evaluate(rows, policy, evidence_of):
    from whatnext.verifiers.focus_area_choice import apply_policy
    out = []
    for r in rows:
        if r["probs"] is None:
            pred = U
        else:
            choices = [{"id": k, "evidence": evidence_of[k]} for k in r["probs"]]
            pred, _, _ = apply_policy(r["probs"], choices, policy)
        out.append({**r, "pred": pred})
    pos = [r for r in out if r["gt"] == C]
    neg = [r for r in out if r["gt"] != C]
    fc = [r["id"] for r in neg if r["pred"] == C]
    return out, {"n": len(out), "positives": len(pos), "negatives": len(neg), "false_complete": len(fc), "false_complete_ids": fc,
                 "positive_coverage": round(sum(r["pred"] == C for r in pos) / len(pos), 3) if pos else None,
                 "incomplete_recall": round(sum(r["pred"] == I for r in out if r["gt"] == I) / max(1, sum(r["gt"] == I for r in out)), 3),
                 "unknown_rate": round(sum(r["pred"] == U for r in out) / len(out), 3),
                 "accuracy": round(sum(r["pred"] == r["gt"] for r in out) / len(out), 3)}


def run():
    import d1_server as srv
    from s04_focus_choice_experiment import detector
    from whatnext.benchmark import ImageSample
    from whatnext.d1_verifier import D1ServerClient
    from whatnext.procedure import load_procedure
    from whatnext.verifiers import VerificationSpec, build_verifier
    from whatnext.verifiers.choice_models import D1ChoiceModel

    out = AI / "server/runs" / time.strftime("state_focus_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    dev = json.loads((DEV_DIR / "annotations.json").read_text(encoding="utf-8"))["samples"]
    proc = load_procedure(PROCEDURE)
    steps = {s.step_id: s for s in proc.steps}
    det, det_info = detector()
    proc_srv = srv.start(out / "llama_server.log")
    try:
        srv.wait_ready(proc_srv)
        model = D1ChoiceModel(D1ServerClient(timeout_s=60.0))
        raw = {}
        for step in CANDIDATES:
            v = build_verifier(VerificationSpec.from_dict(spec_dict(step)), det, choice_model=model)
            rows = {"dev": [], "heldout": []}
            items = [("dev", s["frame_id"], AI / s["image"], s["viewpoint"], (s["head"], s["holder"], s["hand"])) for s in dev]
            items += [("heldout", k, BENCH / "images" / f"{k}.jpg", "iphone", lab) for k, lab in HELDOUT.items()]
            for split, fid, path, vp, lab in items:
                t0 = time.perf_counter()
                v.assess(steps[step], ImageSample(fid, step, path, U))
                ms = round((time.perf_counter() - t0) * 1000, 1)
                ev = v.last
                dec = ev.get("decision") or {}
                rows[split].append({"id": fid, "viewpoint": vp, "labels": lab, "gt": gt(step, *lab), "probs": dec.get("probabilities"),
                                    "top1": dec.get("top1"), "rule": ev.get("rule"), "ms": ms,
                                    "model_ms": (ev.get("latency_ms") or {}).get("model"),
                                    "focus_visible": ev.get("focus_area_visible_fraction")})
            raw[step] = rows
            print(step, "done", flush=True)
    finally:
        proc_srv.terminate()
    (out / "raw.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    report = {"det": det_info, "steps": {}}
    for step, rows in raw.items():
        evid = CANDIDATES[step]["evidence"]
        neg_p = [r["probs"][r["top1"]] for r in rows["dev"] if r["probs"] and r["gt"] != C and evid[r["top1"]] == C]
        pmin = max(0.50, floor_to(max(neg_p)) + 0.05) if neg_p else 0.50
        pmin = round(pmin, 2)
        rejected = pmin > 0.95
        policy = {"complete_min_prob": pmin, "complete_min_margin": None, "incomplete_min_prob": None}
        dev_rows, dev_sum = evaluate(rows["dev"], policy, evid)
        ho_rows, ho_sum = evaluate(rows["heldout"], policy, evid)
        lat = [r["ms"] for r in rows["dev"] + rows["heldout"]]
        p90 = sorted(lat)[int(0.9 * (len(lat) - 1))]
        ho_pos_iphone = sum(r["gt"] == C for r in ho_rows)
        ho_neg_iphone = sum(r["gt"] != C for r in ho_rows)
        gate = {"dev_fc0": dev_sum["false_complete"] == 0, "heldout_fc0": ho_sum["false_complete"] == 0,
                "heldout_coverage_ge_0.5": (ho_sum["positive_coverage"] or 0) >= 0.5,
                "heldout_has_iphone_pos_and_neg": ho_pos_iphone > 0 and ho_neg_iphone > 0,
                "latency_p90_le_2000": p90 <= 2000, "policy_not_rejected": not rejected}
        report["steps"][step] = {"policy": policy, "dev_negative_complete_top1_p": sorted(neg_p, reverse=True)[:6],
                                 "rejected": rejected, "dev": dev_sum, "heldout": ho_sum,
                                 "dev_by_viewpoint": {vp: evaluate([r for r in rows["dev"] if r["viewpoint"] == vp], policy, evid)[1]
                                                      for vp in ("expert_video", "iphone")},
                                 "latency_ms": {"median": statistics.median(lat), "p90": p90,
                                                "model_median": statistics.median([r["model_ms"] for r in rows["dev"] if r["model_ms"]] or [0])},
                                 "gate": gate, "promote": all(gate.values()),
                                 "heldout_rows": [{k: r[k] for k in ("id", "labels", "gt", "pred", "top1")} for r in ho_rows],
                                 "dev_errors": [{k: r[k] for k in ("id", "labels", "gt", "pred", "top1")} for r in dev_rows if r["pred"] != r["gt"]]}
        prov = {"status": "candidate — 정책은 dev(state_focus_v1)만으로 결정, held-out은 고정 정책 1회 평가",
                "dev_set": str(DEV_DIR.relative_to(AI)), "run": out.name, "policy_rule": "max(0.50, floor_0.05(dev 음성 top1=COMPLETE 최대 p) + 0.05)",
                "dev_summary": dev_sum, "heldout_summary": ho_sum, "gate": gate, "created": time.strftime("%Y-%m-%d %H:%M:%S")}
        CAND_DIR.mkdir(parents=True, exist_ok=True)
        (CAND_DIR / f"{step}.{CANDIDATES[step]['family']}.json").write_text(
            json.dumps(spec_dict(step, policy, prov), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for step, r in report["steps"].items():
        print(step, "policy", r["policy"]["complete_min_prob"], "dev", {k: r["dev"][k] for k in ("false_complete", "positive_coverage", "accuracy")},
              "heldout", {k: r["heldout"][k] for k in ("false_complete", "positive_coverage", "accuracy", "false_complete_ids")},
              "lat", r["latency_ms"], "PROMOTE" if r["promote"] else "HOLD")
    print(out)


# ================================================================ v2 (1회 개선 실험) — 실행 전에 고정한 변경 두 가지
# (1) 중립 관찰 prompt: question.state = 아래 문구 (Step 지시문 없음). 같은 crop·선택지를 여러 Step이 공유하므로
#     상태 분류 1회 → Step별 evidence mapping. (1차에서 s02/s05가 같은 닫힌 헤드에 정반대 답을 낸 것이 원인)
# (2) 손 라벨 세분화: 헤드·레버를 잡은 손(HAND_ON_HEAD)만 헤드 Step GT를 UNKNOWN으로 만든다. 캡슐을 든 손은 헤드 상태와 무관.
#     (1차 held-out FC 1건 s04_incomplete_02 = 헤드 완전히 열림 + 캡슐 든 손 → 1차 GT 스키마 결함)
# 정책 규칙·gate는 1차와 동일. held-out은 두 번째로 보는 것이므로 독립성이 낮아졌음을 보고서에 남긴다.
NEUTRAL_STATE = {
    "head_state": "관찰 대상: 커피 머신 윗부분. 헤드(윗덮개)가 열려 있는지, 닫혀 있는지, 중간인지 사진만 보고 고른다.",
    "holder_state": "관찰 대상: 커피 머신 윗부분의 캡슐 홀더. 홀더 안에 캡슐이 있는지 사진만 보고 고른다.",
}
HAND_ON_HEAD = {  # 헤드·레버를 잡거나 누르는 손 (contact sheet + 원 note)
    "s04_expert_v1:s04dev_t012_00", "s04_expert_v1:s04dev_t014_00", "s04_expert_v1:s04dev_t020_00",
    "s04_expert_v1:s04dev_t020_50", "s04_expert_v1:s04dev_t020_75", "s04_expert_v1:s04dev_t021_00", "s04_expert_v1:s04dev_t159_00",
    "s06_expert_v1:s06dev_t012_00", "s06_expert_v1:s06dev_t021_50", "s06_expert_v1:s06dev_t022_00", "s06_expert_v1:s06dev_t023_50",
    "s06_expert_v1:s06dev_t024_50", "s06_expert_v1:s06dev_t025_50", "s06_expert_v1:s06dev_t026_75", "s06_expert_v1:s06dev_t153_25",
    "s06_expert_v1:s06dev_t154_00", "s06_expert_v1:s06dev_t155_00", "s06_expert_v1:s06dev_t156_00", "s06_expert_v1:s06dev_t156_50",
    "s01_expert_v1:s01dev_t011_00", "s06_incomplete_01", "s06_incomplete_04",
}


def gt_v2(step, fid, head, holder, hand):
    if step == "s11":
        return gt(step, head, holder, hand)
    if head == "not_visible":
        return U
    want = "open" if step in ("s02", "s10") else "closed"
    if head == want:
        return U if fid in HAND_ON_HEAD else C
    return I


def run_v2():
    import d1_server as srv
    from s04_focus_choice_experiment import detector
    from whatnext.benchmark import ImageSample
    from whatnext.d1_verifier import D1ServerClient
    from whatnext.procedure import load_procedure
    from whatnext.verifiers import VerificationSpec, build_verifier
    from whatnext.verifiers.choice_models import D1ChoiceModel

    out = AI / "server/runs" / time.strftime("state_focus_v2_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    dev = json.loads((DEV_DIR / "annotations.json").read_text(encoding="utf-8"))["samples"]
    steps = {s.step_id: s for s in load_procedure(PROCEDURE).steps}
    det, _ = detector()
    items = [("dev", s["frame_id"], AI / s["image"], s["viewpoint"], (s["head"], s["holder"], s["hand"])) for s in dev]
    items += [("heldout", k, BENCH / "images" / f"{k}.jpg", "iphone", lab) for k, lab in HELDOUT.items()]
    proc_srv = srv.start(out / "llama_server.log")
    raw = {}
    try:
        srv.wait_ready(proc_srv)
        model = D1ChoiceModel(D1ServerClient(timeout_s=60.0))
        for family, probe_step in (("head_state", "s02"), ("holder_state", "s11")):
            d = spec_dict(probe_step)
            d["question"] = {"state": NEUTRAL_STATE[family]}
            v = build_verifier(VerificationSpec.from_dict(d), det, choice_model=model)
            rows = []
            for split, fid, path, vp, lab in items:
                t0 = time.perf_counter()
                v.assess(steps[probe_step], ImageSample(fid, probe_step, path, U))
                ev = v.last
                dec = ev.get("decision") or {}
                rows.append({"split": split, "id": fid, "viewpoint": vp, "labels": lab, "probs": dec.get("probabilities"),
                             "top1": dec.get("top1"), "ms": round((time.perf_counter() - t0) * 1000, 1),
                             "model_ms": (ev.get("latency_ms") or {}).get("model")})
            raw[family] = rows
            print(family, "done", flush=True)
    finally:
        proc_srv.terminate()
    (out / "raw.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    report = {"steps": {}, "note": "v2: 중립 prompt + 손 라벨 세분화 (실행 전 고정). held-out 2회째 사용"}
    for step in CANDIDATES:
        fam = CANDIDATES[step]["family"]
        evid = CANDIDATES[step]["evidence"]
        rows = [{**r, "gt": gt_v2(step, r["id"], *r["labels"])} for r in raw[fam]]
        devr, hor = [r for r in rows if r["split"] == "dev"], [r for r in rows if r["split"] == "heldout"]
        neg_p = [r["probs"][r["top1"]] for r in devr if r["probs"] and r["gt"] != C and evid[r["top1"]] == C]
        pmin = round(max(0.50, floor_to(max(neg_p)) + 0.05), 2) if neg_p else 0.50
        policy = {"complete_min_prob": pmin, "complete_min_margin": None, "incomplete_min_prob": None}
        dev_rows, dev_sum = evaluate(devr, policy, evid)
        ho_rows, ho_sum = evaluate(hor, policy, evid)
        lat = sorted(r["ms"] for r in rows)
        p90 = lat[int(0.9 * (len(lat) - 1))]
        gate = {"dev_fc0": dev_sum["false_complete"] == 0, "heldout_fc0": ho_sum["false_complete"] == 0,
                "heldout_coverage_ge_0.5": (ho_sum["positive_coverage"] or 0) >= 0.5,
                "heldout_has_iphone_pos_and_neg": ho_sum["positives"] > 0 and ho_sum["negatives"] > 0,
                "latency_p90_le_2000": p90 <= 2000, "policy_not_rejected": pmin <= 0.95}
        report["steps"][step] = {"policy": policy, "dev": dev_sum, "heldout": ho_sum, "gate": gate, "promote": all(gate.values()),
                                 "dev_by_viewpoint": {vp: evaluate([r for r in devr if r["viewpoint"] == vp], policy, evid)[1]
                                                      for vp in ("expert_video", "iphone")},
                                 "latency_ms": {"median": statistics.median(lat), "p90": p90},
                                 "dev_negative_complete_top1_p": sorted(neg_p, reverse=True)[:6],
                                 "heldout_rows": [{k: r[k] for k in ("id", "labels", "gt", "pred", "top1")} for r in ho_rows],
                                 "dev_errors": [{k: r[k] for k in ("id", "labels", "gt", "pred", "top1")} for r in dev_rows if r["pred"] != r["gt"]]}
        d = spec_dict(step, policy, {"status": "candidate v2 — 중립 prompt, 정책은 dev만", "run": out.name, "dev_summary": dev_sum,
                                     "heldout_summary": ho_sum, "gate": gate, "heldout_note": "held-out 2회째 사용 (1차 실패 분석 후)",
                                     "created": time.strftime("%Y-%m-%d %H:%M:%S")})
        d["spec_id"] = d["spec_id"].replace(".v1", ".v2")
        d["question"] = {"state": NEUTRAL_STATE[fam]}
        (CAND_DIR / f"{step}.{fam}.v2.json").write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for step, r in report["steps"].items():
        print(step, "policy", r["policy"]["complete_min_prob"], "dev", {k: r["dev"][k] for k in ("false_complete", "positive_coverage", "accuracy")},
              "heldout", {k: r["heldout"][k] for k in ("false_complete", "positive_coverage", "accuracy", "false_complete_ids")},
              "PROMOTE" if r["promote"] else "HOLD", {k: v for k, v in r["gate"].items() if not v})
    print(out)


if __name__ == "__main__":
    {"devset": devset, "run": run, "server": run_v2}[sys.argv[1]]()
