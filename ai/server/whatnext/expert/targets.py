"""작업 위치 영역 (Visual Target, 9라운드 E26) — 전수자 쪽: 완료 장면에서 영역을 제안하고 전수자가 확인·수정한다.

제안: VLM grounding (Qwen3-VL-8B 등, Step 지시문·대상·위치 설명) → 없으면 GDINO 이름 검출.
  E26b (완료 장면 27장, 사람 정답 대비): Qwen3-VL-8B 맞음 18·틀림 4·안 보임 5 / GDINO 15·12·0 / LFM3-VL-2B 4·3·20.
  → 자동 제안은 **틀릴 수 있다**: status=proposed로 두고, 전수자가 [확인]하거나 다시 그린 것만 수행자 화면에 쓴다.
수행자 쪽은 whatnext/target_match.py (SIFT → DINOv2, 확신 없으면 그리지 않음).
"""

import time

from PIL import Image

from ..llm import complete_json

SCHEMA = {"type": "object", "properties": {"visible": {"type": "boolean"},
          "box": {"type": "array", "items": {"type": "integer"}}}, "required": ["visible", "box"]}
PROMPT = """사진은 작업 단계를 끝낸 장면이다.
작업 단계: {instr}
대상: {name} ({name_en}) / 위치: {where}
수행자가 이 단계에서 **보고 손으로 작업하는 곳**(대상 부품·자리)을 감싸는 상자를 [x0, y0, x1, y1]로 답한다.
좌표는 사진 왼쪽 위 (0,0), 오른쪽 아래 (1000,1000) 기준 정수. 사람 손은 상자에 넣지 않는다.
그 곳이 사진에 보이지 않으면 visible=false, box=[]. JSON만."""


def _valid(b):
    return len(b) == 4 and all(0 <= v <= 1 for v in b) and b[2] - b[0] > 0.01 and b[3] - b[1] > 0.01


def propose_one(image, step, *, client=None, detector=None):
    """반환 {box(0~1)|None, proposed_by, visible}."""
    vt = step.get("visual_target") or {}
    if client is not None:
        try:
            d = complete_json(client, PROMPT.format(instr=step["instruction"], name=vt.get("name"), name_en=vt.get("name_en"),
                                                    where=vt.get("where")), SCHEMA, images=[image], max_tokens=120)
            b = [v / 1000 for v in (d.get("box") or [])]
            if d.get("visible") and _valid(b):
                return {"box": [round(v, 4) for v in b], "proposed_by": "vlm", "visible": True}
            return {"box": None, "proposed_by": "vlm", "visible": False}
        except Exception as e:  # noqa: BLE001 — VLM 실패 → 검출기로
            err = f"{type(e).__name__}: {e}"[:120]
        else:
            err = None
    else:
        err = None
    label = vt.get("name_en") or vt.get("name")
    if detector is not None and label:
        dets, _ = detector.detect(image, [label])
        dets = [x for x in dets if x.score >= 0.35]
        if dets:
            x = max(dets, key=lambda x: x.score)
            w, h = image.size
            b = [x.box[0] / w, x.box[1] / h, x.box[2] / w, x.box[3] / h]
            if _valid(b):
                return {"box": [round(v, 4) for v in b], "proposed_by": "detector", "visible": True, "score": round(x.score, 3)}
    return {"box": None, "proposed_by": "none", "visible": False, **({"error": err} if err else {})}


def propose_targets(proc, ref_dir, *, client=None, detector=None):
    out = {}
    for s in proc["steps"]:
        p = ref_dir / f"{s['step_id']}.jpg"
        if not p.is_file():
            continue
        im = Image.open(p).convert("RGB")
        im.thumbnail((896, 896))
        out[s["step_id"]] = propose_one(im, s, client=client, detector=detector)
    return out


def apply_proposals(skill, proc, proposals, image_rel):
    """skill.json에 REFERENCE_MATCH 영역(status=proposed)과 Step 연결을 넣는다. image_rel(step_id) → 완료 장면 경로."""
    skill.setdefault("targets", {})
    names = {s["step_id"]: (s.get("visual_target") or {}).get("name") for s in proc["steps"]}
    for sid, p in proposals.items():
        if not p.get("box"):
            continue
        tid = f"t_{sid}"
        skill["targets"][tid] = {"source": "REFERENCE_MATCH", "frame": "image", "box": p["box"], "image": image_rel(sid),
                                 "status": "proposed", "proposed_by": p["proposed_by"], "proposed_at": time.time()}
        b = skill["steps"].setdefault(sid, {})
        b["target"] = {"region": tid, "label": (b.get("target") or {}).get("label") or names.get(sid)}
    return skill


def set_target(skill, step_id, action, *, box=None, image_rel=None, label=None, editor="expert"):
    """전수자 확인·수정: confirm(제안 그대로) / set(다시 그린 상자, 바로 확인) / remove(영역 없음 — 글자 안내만)."""
    tid = f"t_{step_id}"
    targets = skill.setdefault("targets", {})
    b = skill["steps"].setdefault(step_id, {})
    if action == "remove":
        targets.pop(tid, None)
        b["target"] = {"label": (b.get("target") or {}).get("label") or label}
        return None
    if action == "set":
        if not box or not _valid([float(v) for v in box]):
            raise ValueError("box는 [x0,y0,x1,y1] (0~1, x0<x1, y0<y1)")
        cur = targets.get(tid) or {"source": "REFERENCE_MATCH", "frame": "image", "image": image_rel}
        cur.update(box=[round(float(v), 4) for v in box], status="confirmed", proposed_by=cur.get("proposed_by", "expert"),
                   edited_by=editor, confirmed_at=time.time())
        targets[tid] = cur
    elif action == "confirm":
        if tid not in targets:
            raise ValueError("확인할 제안 영역이 없다 (먼저 그려 주세요)")
        targets[tid].update(status="confirmed", confirmed_by=editor, confirmed_at=time.time())
    else:
        raise ValueError(f"알 수 없는 action: {action}")
    b["target"] = {"region": tid, "label": (b.get("target") or {}).get("label") or label}
    return targets[tid]
