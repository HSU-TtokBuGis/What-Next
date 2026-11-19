"""GuidanceResult — Target-Only 시각 안내 (guidance/1, 플랫폼 독립).

Visual Target = "지금 Step에서 사용자가 어디를 보거나 어디에 작업해야 하는가"를 화면에 표시하는 것이다.
"작업 물체가 지금 어디 있는가"를 알려 주는 기능이 아니다.

좌표는 전부 분석한 이미지 기준 정규화 좌표 (IMAGE_NORMALIZED, 원점 좌상단, x·y·width·height ∈ [0, 1]).

  build_guidance(spec, evidence, status, debug=False) → 사용자 guidance (+ debug=True면 "debug")
    spatial_relation  : target_region = reference box + spec이 승인한 상대 영역 (움직이는 target 검출과 무관)
    focus_area_choice : focus_region  = verifier가 실제로 잘라 본 Focus Area
  target_guidance(region_def, ref_box, image_size, ...) → 검증 없이 승인된 target 영역만 (ASSISTED_MANUAL 등)
  build_debug(spec, evidence) → 연구용: raw detector box, 후보 score, verifier가 고른 target, legacy 방향 계산

사용자 guidance 원칙
- detected_region(움직이는 물체 bbox)·arrow·correction(LEFT/RIGHT/UP/DOWN)은 **항상 null**이다.
- 최고 score 후보를 "현재 작업 물체"로 쓰지 않는다. (이전 구현은 verifier가 고른 target이 없으면 targets[0]을 썼다 →
  컵이 없을 때 다른 물체 bbox와 화살표를 그렸다. 이 fallback은 제거했고, debug에서만 명시적으로 표시한다.)
- target 영역의 모양은 reference geometry와 spec 값만으로 정한다 (검출된 target 크기에 따라 흔들리지 않는다).
- 모든 영역은 basis.source로 출처를 남긴다: REFERENCE_RELATIVE | FOCUS_AREA | APPROVED_STATIC_TARGET | HEURISTIC | SEMANTIC_ONLY
"""

GUIDANCE_VERSION = "guidance/1"
COORDINATE_SPACE = "IMAGE_NORMALIZED"
COMPLETE, INCOMPLETE, UNKNOWN = "COMPLETE", "INCOMPLETE", "UNKNOWN"
SPATIAL_FEATURES = ("dx", "dtop", "wr")     # bbox.relative_features: 중심 x 차이, target 윗변 − ref 아랫변, 폭 비 (ref 폭 단위)
TARGET_SOURCES = ("REFERENCE_RELATIVE", "FOCUS_AREA", "APPROVED_STATIC_TARGET", "HEURISTIC", "SEMANTIC_ONLY",
                  "REFERENCE_MATCH")   # REFERENCE_MATCH (9라운드): 전수자 완료 장면에서 확인한 영역을 SIFT/DINOv2 대응으로 옮김


def _clip01(v):
    return min(1.0, max(0.0, v))


def norm_box(box, size, **extra):
    """pixel box (x0, y0, x1, y1) → 정규화 BOX. 이미지 밖은 잘라내고 clipped로 표시."""
    w, h = float(size[0]), float(size[1])
    x0, y0, x1, y1 = (_clip01(box[0] / w), _clip01(box[1] / h), _clip01(box[2] / w), _clip01(box[3] / h))
    if x1 <= x0 or y1 <= y0:
        return None
    clipped = (box[0] < 0 or box[1] < 0 or box[2] > w or box[3] > h)
    return {"type": "BOX", "x": round(x0, 4), "y": round(y0, 4), "width": round(x1 - x0, 4), "height": round(y1 - y0, 4),
            "clipped": clipped, **extra}


def _norm_point(p, size):
    return [round(_clip01(p[0] / size[0]), 4), round(_clip01(p[1] / size[1]), 4)]


def _base(size, kind):
    # detected_region / correction / arrow 키는 계약 호환을 위해 남기되 사용자 guidance에서는 항상 null
    return {"version": GUIDANCE_VERSION, "coordinate_space": COORDINATE_SPACE, "origin": "top_left",
            "frame": {"width": int(size[0]), "height": int(size[1])}, "kind": kind, "policy": "TARGET_ONLY",
            "target_region": None, "detected_region": None, "focus_region": None, "correction": None, "arrow": None,
            "hint": None}


def _clamp(v, lo, hi):
    return min(max(v, lo), hi)


def spatial_target_box(spec, ref_box):
    """reference box + spec 승인 범위 → target을 놓아야 하는 영역 (pixel). 움직이는 target 검출을 쓰지 않는다.

    - 가로: target 중심 허용 범위(complete_feature_range.dx, 없으면 zone_inner.dx) ± 대표 target 폭/2
    - 세로: target 윗변 허용 범위(dtop) ~ + 대표 target 높이
    - 대표 폭 = wr 범위 중간값 × reference 폭. 높이는 spec에 없으므로 대표 폭과 같다고 둔다 (basis에 명시).
    """
    rf = spec.reference_features or {}
    rng = rf.get("complete_feature_range") or rf.get("zone_inner") or {}
    if not all(k in rng for k in SPATIAL_FEATURES):
        return None, None
    rw = max(ref_box[2] - ref_box[0], 1e-6)
    rcx = (ref_box[0] + ref_box[2]) / 2
    w_rep = (rng["wr"][0] + rng["wr"][1]) / 2 * rw
    h_rep = w_rep
    x0, x1 = rcx + rng["dx"][0] * rw - w_rep / 2, rcx + rng["dx"][1] * rw + w_rep / 2
    y0, y1 = ref_box[3] + rng["dtop"][0] * rw, ref_box[3] + rng["dtop"][1] * rw + h_rep
    basis = {"source": "REFERENCE_RELATIVE", "reference_object": (spec.reference_object or {}).get("label"),
             "range": "spec.reference_features." + ("complete_feature_range" if rf.get("complete_feature_range") else "zone_inner"),
             "width": "wr_midpoint", "height": "assumed_equal_to_representative_width", "uses_target_detection": False}
    return (x0, y0, x1, y1), basis


def spatial_guidance(spec, evidence, status):
    size = evidence.get("image_size")
    if not size:
        return None
    g = _base(size, "SPATIAL_TARGET")
    ref = evidence.get("reference")
    if not ref:                                                    # 좌표계를 만들 수 없음 → 영역 없음
        g["hint"] = "SHOW_REFERENCE"
        return g
    box, basis = spatial_target_box(spec, ref["box"])
    if box:
        g["target_region"] = norm_box(box, size, basis=basis)
    g["hint"] = {COMPLETE: "TARGET_IN_PLACE", INCOMPLETE: "PLACE_TARGET_IN_REGION"}.get(status, "CHECK_TARGET_REGION")
    return g


def focus_guidance(spec, evidence, status):
    size = evidence.get("image_size")
    if not size:
        return None
    g = _base(size, "FOCUS_AREA")
    box = evidence.get("focus_area_clipped_px")
    rule = evidence.get("rule")
    if rule == "reference_not_fully_in_frame":                     # 기준이 잘림 → 영역 위치 자체를 믿을 수 없다 → 그리지 않음
        g["hint"] = "SHOW_REQUIRED_REGION"
        return g
    if box and rule in ("required_region_not_fully_in_frame", "required_region_not_observable", "focus_area_out_of_frame"):
        g["focus_region"] = norm_box(box, size, basis={"source": "FOCUS_AREA", "focus_area": "spec.focus_area (reference-relative)",
                                                         "reference_object": (spec.reference_object or {}).get("label")})
        g["hint"] = "SHOW_REQUIRED_REGION"
        return g
    if box:
        g["focus_region"] = norm_box(box, size, basis={"source": "FOCUS_AREA", "focus_area": "spec.focus_area (reference-relative)",
                                                         "reference_object": (spec.reference_object or {}).get("label")})
        g["hint"] = "FOCUS_AREA_OK" if status == COMPLETE else "SHOW_FOCUS_AREA"
    else:
        g["hint"] = "SHOW_REFERENCE"
    return g


BUILDERS = {"spatial_relation": spatial_guidance, "focus_area_choice": focus_guidance}


def build_guidance(spec, evidence, status, debug=False):
    fn = BUILDERS.get(getattr(spec, "verifier_type", None))
    if fn is None or not evidence or status not in (COMPLETE, INCOMPLETE, UNKNOWN):
        return None
    g = fn(spec, evidence, status)
    if g is not None and debug:
        g["debug"] = build_debug(spec, evidence)
    return g


def region_box(region_def, ref_box, image_size):
    """승인된 target 영역 정의 → pixel box. frame=reference(ref 폭 단위, x: ref 왼쪽 변, y: ref 아랫변 원점) | image(정규화)."""
    from .verifiers.object_presence import roi_to_pixels
    box, _ = roi_to_pixels(region_def["box"], region_def.get("frame", "reference"), ref_box, image_size)
    return box


def match_guidance(box, image_size, detail, *, label=None):
    """REFERENCE_MATCH: 참고 장면 영역을 옮긴 결과(0~1 box | None) → guidance/1. 확신 없으면 영역 없음(글자 안내만)."""
    g = _base(image_size, "TARGET_REGION")
    if box is None:
        g["hint"] = "SHOW_REFERENCE"
        return g
    w, h = image_size
    basis = {"source": "REFERENCE_MATCH", "method": detail.get("method"), "uses_target_detection": False,
             **{k: detail[k] for k in ("inliers", "frac") if k in detail}}
    g["target_region"] = norm_box([box[0] * w, box[1] * h, box[2] * w, box[3] * h], image_size, basis=basis, label=label)
    g["hint"] = "LOOK_AT_TARGET" if g["target_region"] else "SHOW_REFERENCE"
    return g


def target_guidance(region_def, ref_box, image_size, *, label=None):
    """검증 없이 Step의 승인된 target 영역만 투영한다 (ASSISTED_MANUAL / 검증 전 표시). ref_box가 없으면 영역 없음."""
    g = _base(image_size, "TARGET_REGION")
    src = region_def.get("source", "SEMANTIC_ONLY")
    if src not in TARGET_SOURCES:
        raise ValueError(f"알 수 없는 target source: {src}")
    if src == "SEMANTIC_ONLY":
        g["hint"] = "SEMANTIC_TARGET"
        return g
    if region_def.get("frame", "reference") == "reference" and ref_box is None:
        g["hint"] = "SHOW_REFERENCE"
        return g
    basis = {"source": src, "reference_object": region_def.get("reference_object"), "from": region_def.get("from"),
             "uses_target_detection": False}
    g["target_region"] = norm_box(region_box(region_def, ref_box, image_size), image_size, basis=basis, label=label)
    g["hint"] = "LOOK_AT_TARGET" if g["target_region"] else "SHOW_REFERENCE"
    return g


# ---------------------------------------------------------------- debug (연구·검증용. 사용자 feature가 아니다)
def build_debug(spec, evidence):
    size = evidence.get("image_size") or [1, 1]
    out = {"note": "debug only — raw detector 결과. 사용자 화면에 쓰지 않는다",
           "raw_detections": [{"label": d.get("label"), "score": round(float(d.get("score", 0)), 3),
                               "box": norm_box(d["box"], size)} for d in (evidence.get("detected_objects") or []) if d.get("box")],
           "selected_target": None, "candidates": [], "legacy_direction": None}
    if getattr(spec, "verifier_type", None) != "spatial_relation":
        return out
    sel = evidence.get("selected")
    if sel and evidence.get("rule") == "target_in_zone":           # verifier가 zone 안에서 확신으로 고른 target만
        out["selected_target"] = {"box": norm_box(sel["box"], size), "score": round(float(sel["score"]), 3)}
    out["candidates"] = [{"box": norm_box(t["box"], size), "score": round(float(t["score"]), 3), "features": t.get("features"),
                          "in_inner": t.get("in_inner"), "in_outer": t.get("in_outer")} for t in evidence.get("targets") or []]
    out["legacy_direction"] = legacy_direction(spec, evidence)
    return out


def legacy_direction(spec, evidence):
    """이전 방향 안내 계산 (debug 전용). 근거 후보가 verifier 선택인지, 단순 최고 score 후보인지 basis에 남긴다."""
    size = evidence.get("image_size")
    ref = evidence.get("reference")
    zone = (spec.reference_features or {}).get("zone_inner") or {}
    sel = evidence.get("selected")
    cands = evidence.get("targets") or []
    tgt, basis = (sel, "verifier_selected") if sel else ((cands[0], "highest_score_candidate_UNSAFE") if cands else (None, None))
    if not (size and ref and tgt and all(k in zone for k in SPATIAL_FEATURES)):
        return None
    f, tbox, rb = tgt.get("features") or {}, tgt["box"], ref["box"]
    rw, rcx = max(rb[2] - rb[0], 1e-6), (rb[0] + rb[2]) / 2
    dx, dtop = zone["dx"], zone["dtop"]
    horizontal = "RIGHT" if f.get("dx", 0) < dx[0] else "LEFT" if f.get("dx", 0) > dx[1] else None
    vertical = "DOWN" if f.get("dtop", 0) < dtop[0] else "UP" if f.get("dtop", 0) > dtop[1] else None
    cx, cy = (tbox[0] + tbox[2]) / 2, (tbox[1] + tbox[3]) / 2
    band_x = (rcx + dx[0] * rw, rcx + dx[1] * rw)
    band_top = (rb[3] + dtop[0] * rw, rb[3] + dtop[1] * rw)
    to = (_clamp(cx, *band_x), _clamp(tbox[1], *band_top) + (tbox[3] - tbox[1]) / 2)
    return {"basis": basis, "horizontal": horizontal, "vertical": vertical,
            "arrow": {"from": _norm_point((cx, cy), size), "to": _norm_point(to, size)} if (horizontal or vertical) else None}


# ---------------------------------------------------------------- 사용자 문구 (Korean). Step 고유 정보는 target_name뿐
def _josa(word, with_final, without_final):
    ch = (word or " ")[-1]
    if "가" <= ch <= "힣":
        return with_final if (ord(ch) - 0xAC00) % 28 else without_final
    return with_final


def compose_message(g, target_name=None):
    """방향·거리 문구 없음. 표시된 영역 기준 안내만."""
    if not g or not g.get("hint"):
        return None
    name = target_name or "대상"
    return {
        "TARGET_IN_PLACE": f"{name}{_josa(name, '이', '가')} 표시된 영역에 있습니다.",
        "PLACE_TARGET_IN_REGION": f"{name}{_josa(name, '을', '를')} 표시된 영역에 놓아 주세요.",
        "CHECK_TARGET_REGION": f"표시된 영역에 {name}{_josa(name, '이', '가')} 잘 보이도록 비춰 주세요.",
        "SHOW_REFERENCE": "기준이 되는 장비 전체가 화면에 보이도록 비춰 주세요.",
        "SHOW_FOCUS_AREA": "표시된 영역의 상태를 확인해 주세요.",
        "SHOW_REQUIRED_REGION": "확인 영역이 카메라에 충분히 보이도록 맞춰 주세요.",
        "FOCUS_AREA_OK": "표시된 영역의 상태가 완료 기준과 일치합니다.",
        "LOOK_AT_TARGET": f"표시된 영역에서 {name}{_josa(name, '을', '를')} 확인하세요.",
        "SEMANTIC_TARGET": f"{name}{_josa(name, '을', '를')} 화면에 비춰 확인하세요.",
    }.get(g["hint"])
