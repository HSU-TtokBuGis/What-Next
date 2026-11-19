"""Stage E — Step별 검증 capability 자동 배정 + 범용 verification spec 생성 (장비별 좌표·임계값을 사람이 넣지 않는다).

capability 단계 (docs/visual_check_review.md)
- AUTO_VERIFY     : 데이터로 검증·승격된 specialized spec (예: nespresso s01·s04). 3상태 결과를 그대로 보여준다.
- AI_ASSIST       : 자동 생성된 범용 spec. **COMPLETE를 확신할 때만 '확인됨'을 말하고, 그 외에는 '직접 확인'으로 넘긴다**
                    (INCOMPLETE를 단정하지 않는다 → False Guidance 방지). 사용자 직접 확인으로 진행 가능.
- ASSISTED_MANUAL : 자동 판정 없음. 영역 표시·전수자 완료 장면·기준 문구로 보조.
- MANUAL_ONLY     : 카메라로 볼 수 없는 상태 (non_visual).

배정 규칙
- static_state / spatial_relation → AI_ASSIST (criteria_choice: d1 닫힌 선택지, 전체 frame, p ≥ 0.80일 때만 COMPLETE)
  · E3 근거: 범용 d1 criteria-only = False COMPLETE 2/236(0.8%), coverage 30% → '확인됨'은 믿을 만하지만 자주 말하지 못함.
- temporal_state + 흐름/움직임 → 전수자 영상으로 self-calibration (진행 중 구간 vs 끝난 뒤 구간의 ROI 움직임 에너지)
  · 분리되면(AUC ≥ 0.9, 겹침 작음) AI_ASSIST temporal_roi(motion_stop), 아니면 ASSISTED_MANUAL
- temporal_state + 깜빡임/표시등 → ASSISTED_MANUAL (E4: 휴대 촬영에서 표시등 위치·작은 진폭 때문에 분리 실패)
- procedural_action → ASSISTED_MANUAL (순간 행동, 결과는 다음 Step에서 보인다)
- non_visual → MANUAL_ONLY
"""

import re
import numpy as np

BLINK_WORDS = ("깜빡", "점멸", "불빛", "표시등", "램프", "LED", "led", "점등")
MODEL = {"provider": "d1", "name": "d1-2b-q8_0", "max_edge": 768}


def signal_kind(step):
    text = " ".join([step["instruction"], *step["criteria"]["complete"], *step["criteria"]["in_progress"],
                     step["visual_target"].get("name", "")])
    return "blink" if any(w in text for w in BLINK_WORDS) else "motion"


def criteria_spec(skill_id, step, refs=None):
    sid = step["step_id"]
    spec = {"spec_version": "verification_spec/1", "spec_id": f"{skill_id}.{sid}.criteria_choice.auto1",
            "procedure_id": skill_id, "step_id": sid, "verifier_type": "criteria_choice", "trigger": "user_check",
            "model": dict(MODEL), "confidence_policy": {"complete_min_prob": 0.80},
            "provenance": {"status": "AUTO (전수자 파이프라인 생성, 장비별 보정 없음)",
                           "basis": "E3: d1 criteria-only 범용 정책 — FC 2/236, coverage 0.30 (nespresso 평가셋)"}}
    if refs:
        spec["reference_images"] = {k: v for k, v in refs.items() if v}
    return spec


def calibrate_motion(windows_active, windows_still):
    """전수자 영상 window 특징 → 임계값. 반환 (ok, thresholds, report)."""
    a = [w["energy"] for w in windows_active if w]
    s = [w["energy"] for w in windows_still if w]
    if len(a) < 3 or len(s) < 2:
        return False, None, {"reason": "보정 window 부족", "n_active": len(a), "n_still": len(s)}
    auc = sum((x > y) + 0.5 * (x == y) for x in a for y in s) / (len(a) * len(s))
    still_max = float(min(np.percentile(s, 90), np.percentile(a, 10)))
    active_min = float(max(np.percentile(a, 25), still_max * 1.15))
    rep = {"auc": round(auc, 3), "n_active": len(a), "n_still": len(s), "active_p10_p50": [round(float(np.percentile(a, q)), 3) for q in (10, 50)],
           "still_p50_p90": [round(float(np.percentile(s, q)), 3) for q in (50, 90)]}
    ok = auc >= 0.9 and still_max < float(np.percentile(a, 50))
    return ok, {"still_max": round(still_max, 3), "active_min": round(active_min, 3)}, rep


def temporal_spec(skill_id, step, roi, thresholds, report, equipment_en):
    sid = step["step_id"]
    return {"spec_version": "verification_spec/1", "spec_id": f"{skill_id}.{sid}.temporal_roi.auto1",
            "procedure_id": skill_id, "step_id": sid, "verifier_type": "temporal_roi", "trigger": "user_check",
            "target_object": {"label": roi["label"]}, "reference_object": {"label": roi["label"], "min_score": 0.25},
            "focus_area": {"frame": "reference", "box": roi["box"], "description": roi.get("description", "")},
            "temporal": {"signal": "motion_stop", "min_window_sec": 2.0, "require_active_first": True,
                         "still_windows_required": 2, **thresholds},
            "provenance": {"status": "AUTO (전수자 영상 self-calibration)", "calibration": report,
                           "equipment": equipment_en}}


MOMENTARY_RE = re.compile(r"(눌린 상태|누른 상태|눌려 있|누르고 있|누르는 동안|버튼이 눌|작동 중|작동하고 있|활성화된|활성화되어|"
                          r"켜진 것으로 보|소리가|바람이 나오|냉풍이 나오|쏘이)")
HAND_RE = re.compile(r"(손가락|손이 |손으로|손에 |손에서|손바닥|잡고 있|들고 있|들려 있|만지고)")
INDICATOR_RE = re.compile(r"(불빛|불이|불은|표시등|램프|LED|led|점등|깜빡|녹색 불|빨간 불|초록 불|하얀 불|"
                          r"표시가 (보|켜|들어|나타)|완료 표시|충전 표시)")
# E25: 버튼·스위치를 '누르는' Step은 누른 뒤 모습이 누르기 전과 같다 (다이슨 냉풍 스위치·온도 버튼: 스트림에서 완료 장면과 구분 불가).
PRESS_RE = re.compile(r"(버튼|스위치)[을를]?\s*(\S+\s+)?(누르|누릅|눌러|눌러주|눌러서)")


def assign(proc, *, refs=None, temporal_calibrations=None):
    """반환 (bindings{step_id: {...}}, specs[list]). temporal_calibrations: {step_id: (ok, thresholds, report, roi)}."""
    skill_id = proc["procedure_id"]
    bindings, specs = {}, []
    for s in proc["steps"]:
        v, sid = s["verification"], s["step_id"]
        b = {"target": {"label": s["visual_target"].get("name") or None}}
        if v["type"] == "non_visual":
            b.update(capability="MANUAL_ONLY", capability_reason="카메라로 볼 수 없는 상태 — 사용자가 직접 확인")
        elif v["type"] in ("static_state", "spatial_relation") and MOMENTARY_RE.search(" ".join(s["criteria"]["complete"])):
            b.update(capability="ASSISTED_MANUAL",
                     capability_reason="누르는 동안만 유지되거나 화면에 남지 않는 상태(버튼 눌림·작동 중·모드 활성) — 사진으로 확인할 수 없음. "
                                       "표시 위치를 보고 직접 확인 (E15: 새 물체 다이슨 버튼 Step 판정 0/28)")
        elif v["type"] in ("static_state", "spatial_relation") and PRESS_RE.search(s["instruction"]):
            b.update(capability="ASSISTED_MANUAL",
                     capability_reason="버튼·스위치 누르기 — 누른 뒤 모습이 누르기 전과 같아 사진으로 확인할 수 없음 (E25). 결과를 보고 직접 확인")
        elif v["type"] in ("static_state", "spatial_relation") and HAND_RE.search(" ".join(s["criteria"]["complete"])):
            b.update(capability="ASSISTED_MANUAL",
                     capability_reason="완료 기준이 손·행동을 묘사함 (결과 상태가 아님) — 작업 중 장면을 완료로 볼 위험. 전수자가 기준을 고치면 AI 확인 가능")
        elif v["type"] in ("static_state", "spatial_relation") and INDICATOR_RE.search(" ".join(s["criteria"]["complete"])):
            b.update(capability="ASSISTED_MANUAL", observe_seconds=2,
                     capability_reason="완료 기준이 작은 표시등·불빛 — 범용 판정 입력(640px)에서 표시등이 몇 픽셀이라 보이지 않음 (E11 버즈) — 표시 위치를 보고 직접 확인")
        elif v["type"] in ("static_state", "spatial_relation"):
            spec = criteria_spec(skill_id, s)
            specs.append(spec)
            b.update(capability="AI_ASSIST", verification_spec_id=spec["spec_id"],
                     capability_reason="범용 AI 확인 (확신할 때만 '확인됨', 그 외에는 직접 확인)")
        elif v["type"] == "temporal_state":
            kind = signal_kind(s)
            cal = (temporal_calibrations or {}).get(sid)
            if kind == "motion" and cal and cal[0]:
                spec = temporal_spec(skill_id, s, cal[3], cal[1], cal[2], proc["source"].get("equipment_en", ""))
                specs.append(spec)
                b.update(capability="AI_ASSIST", verification_spec_id=spec["spec_id"],
                         capability_reason=f"시간 변화 자동 확인 (전수자 영상 보정 AUC {cal[2].get('auc')})")
            else:
                why = ("표시등 깜빡임은 휴대 촬영에서 자동 판정이 불안정 (E4)" if kind == "blink"
                       else f"전수자 영상 보정 실패: {(cal or (None, None, {'reason': '보정 안 함'}))[2]}")
                b.update(capability="ASSISTED_MANUAL", capability_reason=f"{why} — 표시 영역을 2초 이상 지켜보고 직접 확인",
                         observe_seconds=3)
        else:
            b.update(capability="ASSISTED_MANUAL", capability_reason="순간 행동 — 결과는 다음 단계에서 확인")
        bindings[sid] = b
    return bindings, specs
