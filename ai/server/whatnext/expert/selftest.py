"""승인 전 자체 검사 — AI가 확인할 Step의 판정 규칙을 전수자 영상 자신에게 먼저 돌려 본다 (E11).

E11: 새 물체(다이슨·버즈·프린터)에서 범용 판정은 완료 장면을 거의 확인하지 못했고(coverage 0/48),
프린터 '전원 코드' Step은 기준 문구가 모호해("콘센트가 케이블과 연결") 그 Step을 하기 전 장면(USB만 꽂힌 상태)을
'완료'로 판정했다 (FC 2/16). 큰 모델(Qwen3-VL-8B)도 같은 기준에 속았다 (E13 FC 4/16) → 원인은 모델이 아니라 기준.

규칙 (거부권만 — AI 주장을 늘리지 않고 줄이기만 한다)
  전수자 영상에서 그 Step을 시작하기 전 장면(시작 −2.0 / −1.2 / −0.5 초)을 판정해 하나라도 COMPLETE면
  → 전수자 시점에서도 '안 한 상태'를 '완료'로 보는 규칙이다 → 수행자 시점에서는 더 믿을 수 없다
  → capability를 ASSISTED_MANUAL(완료 장면 비교 + 직접 확인)로 내리고, 전수자에게 기준을 고치라고 알린다.
  완료 직후 장면 판정(coverage)은 참고로만 기록한다 (E8: 전수자 시점의 coverage는 수행자 시점으로 옮겨지지 않음).
"""

import time

from ..benchmark import ImageSample
from ..paths import AI_ROOT
from ..performer import CHECK_CAPS, RESULT_OF_LABEL, ApprovedSkill
from . import media

BEFORE_OFFSETS = (2.0, 1.2, 0.5)
AFTER_OFFSETS = (0.5, 1.5)


def selftest_skill(store, skill_id, check_service, *, frame_fn=None, apply=True):
    """반환 report. apply=True면 거부된 Step의 capability를 skill.json에서 내린다 (승인 전 draft에만)."""
    t_start = time.perf_counter()
    skill = store.read_json(skill_id, "skill.json")
    proc = store.read_json(skill_id, "procedure.json")
    sk = ApprovedSkill.load(store.skill_path(skill_id))
    video = AI_ROOT / (proc.get("source") or {}).get("video", "")
    dur = (proc.get("source") or {}).get("video_duration_sec") or 1e9
    frame_fn = frame_fn or (lambda t: media.frame_at(video, t))
    steps = {s["step_id"]: s for s in proc["steps"]}
    report = {"skill_id": skill_id, "steps": {}, "vetoed": []}
    for st in sk.steps:
        if st.capability not in CHECK_CAPS or st.check_input != "frame":
            continue
        r0, r1 = steps[st.step_id]["evidence"]["observation_range"]
        step = sk.procedure.step(st.step_id)

        def judge(t):
            res = check_service.request_check(sk.procedure.procedure_id, step,
                                              ImageSample(f"selftest:{st.step_id}:{t}", st.step_id, frame_fn(t), ""),
                                              spec_id=st.verification_spec_id)
            return RESULT_OF_LABEL.get(getattr(res, "label", None), "UNKNOWN")
        before = [(round(max(0.2, r0 - d), 2), judge(max(0.2, r0 - d))) for d in BEFORE_OFFSETS if r0 - d > 0.1]
        after = [(round(min(dur - 0.2, r1 + d), 2), judge(min(dur - 0.2, r1 + d))) for d in AFTER_OFFSETS]
        fc = [t for t, s in before if s == "COMPLETE"]
        rep = {"capability": st.capability, "before": before, "after": after, "false_complete_on_before": len(fc),
               "complete_on_after": sum(s == "COMPLETE" for _, s in after)}
        report["steps"][st.step_id] = rep
        if fc:
            report["vetoed"].append(st.step_id)
            if apply:
                b = skill["steps"][st.step_id]
                b["capability_before_selftest"] = b.get("capability")
                b.pop("verification_spec_id", None)
                b.update(capability="ASSISTED_MANUAL", observe_seconds=b.get("observe_seconds"),
                         capability_reason=f"자체 검사: 이 Step을 하기 전 장면({', '.join(f'{t}s' for t in fc)})을 AI가 '완료'로 판정 → "
                                           "기준이 모호함. 완료 장면과 비교해 직접 확인 (전수자가 기준을 고치면 다시 AI 확인 가능)")
    report["latency_s"] = round(time.perf_counter() - t_start, 2)
    report["at"] = time.time()
    if apply:
        skill.setdefault("review", {})["selftest"] = report
        store.write_json(skill_id, "skill.json", skill)
    return report
