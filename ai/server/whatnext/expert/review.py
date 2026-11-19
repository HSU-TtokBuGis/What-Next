"""전수자 검토·승인 — AI 초안(draft) → 전수자가 고친 내용 반영 → 승인(approved). 승인된 Skill만 수행자에게 보인다.

  review_view(store, skill_id)                     → 검토 화면 데이터 (Step, 근거 발화, 참고 장면, 검증 경고)
  apply_edits(store, skill_id, edits, editor)      → Step 문구·기준·주의 수정, Step 삭제 (원본 AI 초안은 history에 보존)
  approve_skill(store, skill_id, approver)         → error가 없을 때만 승인. 수정된 Step은 review.status=expert_edited
"""

import copy
import time

from .validate import criteria_lint_codes, validate_draft
from .stt import Transcript

EDITABLE = ("instruction", "complete", "in_progress", "target", "where", "tip")


class ReviewError(ValueError):
    pass


def review_view(store, skill_id):
    skill, proc, rep = store.read_json(skill_id, "skill.json"), store.read_json(skill_id, "procedure.json"), store.read_json(skill_id, "report.json")
    if skill is None:
        raise KeyError(f"skill 없음: {skill_id}")
    steps = []
    for s in proc["steps"]:
        b = skill["steps"].get(s["step_id"], {})
        steps.append({"step_id": s["step_id"], "order": s["order"], "instruction": s["instruction"],
                      "target": s["visual_target"].get("name"), "where": s["visual_target"].get("where"),
                      "complete": s["criteria"]["complete"], "in_progress": s["criteria"]["in_progress"],
                      "mistakes": s["criteria"]["mistakes"], "verification_type": s["verification"]["type"],
                      "capability": b.get("capability"), "capability_reason": b.get("capability_reason"),
                      "source_speech": s["evidence"].get("source_speech"), "observation_range": s["evidence"].get("observation_range"),
                      "tip": s["evidence"].get("tip"), "review": s.get("review"),
                      "lint": criteria_lint_codes(s["criteria"]["complete"]),      # 수정할 때마다 다시 점검 (앱 경고 표시)
                      "reference_image_url": f"/api/skills/{skill_id}/steps/{s['step_id']}/reference.jpg"})
    return {"skill_id": skill_id, "title": proc["title"], "status": skill.get("status"), "equipment": skill.get("equipment"),
            "steps": steps, "validation": (rep or {}).get("validation"), "report": {k: (rep or {}).get(k) for k in
                                                                                    ("timings", "models", "total_sec", "structure_problems", "temporal_calibration")}}


def apply_edits(store, skill_id, edits, editor="expert"):
    """edits = {"title"?: str, "steps": {step_id: {"instruction"?, "complete"?: [..], ..., "delete"?: bool,
                 "mistakes"?: [{"description","correction","severity"}]}}}"""
    proc, skill = store.read_json(skill_id, "procedure.json"), store.read_json(skill_id, "skill.json")
    if skill.get("status") == "approved":
        raise ReviewError("이미 승인된 Skill이다 (새 버전으로 수정)")
    before = copy.deepcopy(proc)
    if edits.get("title"):
        proc["title"] = edits["title"].strip()
        skill["title"] = proc["title"]
    for sid, e in (edits.get("steps") or {}).items():
        s = next((x for x in proc["steps"] if x["step_id"] == sid), None)
        if s is None:
            raise ReviewError(f"없는 step: {sid}")
        if e.get("delete"):
            s["_delete"] = True
            continue
        if "instruction" in e:
            s["instruction"] = str(e["instruction"]).strip()
        for k in ("complete", "in_progress"):
            if k in e:
                s["criteria"][k] = [c.strip() for c in e[k] if c and c.strip()]
        if "target" in e:
            s["visual_target"]["name"] = e["target"]
        if "where" in e:
            s["visual_target"]["where"] = e["where"]
        if "tip" in e:
            s["evidence"]["tip"] = e["tip"]
        if "mistakes" in e:
            s["criteria"]["mistakes"] = [{"id": f"{sid}_m{j + 1}", "description": m["description"], "correction": m["correction"],
                                          "severity": m.get("severity", "minor"), "origin": "expert"} for j, m in enumerate(e["mistakes"])]
        s["review"] = {"status": "expert_edited", "by": editor, "at": time.time()}
    kept = [s for s in proc["steps"] if not s.pop("_delete", False)]
    removed = {s["step_id"] for s in proc["steps"]} - {s["step_id"] for s in kept}
    for i, s in enumerate(kept):          # step_id는 유지(참고 장면·spec 파일명), order만 다시 매긴다
        s["order"] = i + 1
    proc["steps"] = kept
    for sid in removed:
        skill["steps"].pop(sid, None)
    skill["review"].setdefault("history", []).append({"at": time.time(), "by": editor, "edited": sorted((edits.get("steps") or {}).keys()),
                                                     "removed": sorted(removed), "previous_titles": before["title"]})
    store.write_json(skill_id, "procedure.draft_ai.json", before) if store.read_json(skill_id, "procedure.draft_ai.json") is None else None
    store.write_json(skill_id, "procedure.json", proc)
    store.write_json(skill_id, "skill.json", skill)
    return review_view(store, skill_id)


def approve_skill(store, skill_id, approver="expert", *, criteria_confirmed=False):
    """criteria_confirmed: 전수자가 'AI 자동 확인 Step의 완료 기준(말하지 않은 조건 포함)을 확인했다'고 체크.
    E7: AI 초안은 발화에 충실해 암묵적 기준('추출구 바로 아래')이 빠지고, 범용 확인이 그 기준대로 False COMPLETE를 냈다.
    → 자동 확인 Step이 하나라도 수정·확인 없이 남아 있으면 승인하지 않는다."""
    proc, skill = store.read_json(skill_id, "procedure.json"), store.read_json(skill_id, "skill.json")
    unchecked = [s["step_id"] for s in proc["steps"]
                 if skill["steps"].get(s["step_id"], {}).get("capability") in ("AI_ASSIST", "AUTO_VERIFY")
                 and s.get("review", {}).get("status") != "expert_edited"]
    if unchecked and not criteria_confirmed:
        raise ReviewError(f"AI가 자동 확인할 Step {len(unchecked)}개({', '.join(unchecked)})의 완료 기준을 확인해 주세요 "
                          "(전수자가 말하지 않은 조건까지). 확인했으면 criteria_confirmed=true로 승인")
    tr = store.read_json(skill_id, "knowledge/transcript.json")
    obs = store.read_json(skill_id, "knowledge/observations.json") or []
    dur = (proc.get("source") or {}).get("video_duration_sec") or 1e9
    v = validate_draft(proc, obs, Transcript.from_dict(tr) if tr else None, dur)
    if v["errors"]:
        raise ReviewError("승인 불가 (수정 필요): " + "; ".join(v["errors"][:5]))
    for s in proc["steps"]:
        if s.get("review", {}).get("status") == "ai_draft":
            s["review"] = {"status": "expert_approved", "by": approver, "at": time.time()}
    proc["status"] = "approved"
    proc["version"] = proc["version"].replace("-draft", "")
    skill["status"] = "approved"
    skill["review"].update(status="approved", approved_by=approver, approved_at=time.time(), warnings_at_approval=v["warnings"])
    store.write_json(skill_id, "procedure.json", proc)
    store.write_json(skill_id, "skill.json", skill)
    return {"skill_id": skill_id, "status": "approved", "warnings": v["warnings"]}
