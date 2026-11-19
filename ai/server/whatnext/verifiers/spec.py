"""VerificationSpec — Approved Step 하나를 '어떤 범용 verifier로, 어떤 object·관계·reference로' 검증할지 기술하는 config.

verifier 코드는 범용이고, 장비·Step별 차이는 전부 이 spec(JSON)과 reference data에 있다.
schema (spec_version "verification_spec/1"):
  verifier_type      : 등록된 verifier 이름 (예: spatial_relation)
  detector           : {"labels": [...], ...}  — 비우면 object/gate label에서 자동 구성
  target_object      : {"label", "complete_min_score", "candidate_min_score"}
  reference_object   : {"label", "min_score"}   (없을 수 있음: 예 object_presence의 전체 이미지 기준)
  relation           : {"type": "target_zone", "features": [...]}  — bbox.relative_features 중 사용할 feature
  reference_features : {"zone_inner": {feature: [lo, hi]}, "zone_outer": {...}, ...}
  safety_gates       : [{"type": "object_interaction", "actor": ..., "target": ..., "thresholds": {...},
                         "id", "detection_group", "on_strong", "on_ambiguous", "on_unknown_strong"}]
  detection_groups   : (선택) {"base": [labels], "<group>": [labels]} — detector 호출 단위.
                       있으면 base verifier는 "base" group 결과만 쓰고, gate는 자기 detection_group 결과(actor)와
                       base의 target box를 쓴다 → gate 추가/제거가 base 결과를 바꾸지 않는다.
                       없으면 모든 label을 한 번에 검출한다 (shared query, 기존 동작).
  provenance         : 출처·calibration 기록 (판정에 쓰지 않음)
focus_area_choice 전용 (target_object 생략 가능, safety_gates 불가):
  focus_area         : {"frame": "reference"|"image", "box": {"x": [lo, hi], "y": [lo, hi]}, "description",
                        "min_visible_fraction"}  — 좌표 규약은 object_presence ROI와 같다
  choices            : [{"id", "description", "evidence": COMPLETE_EVIDENCE|INCOMPLETE_EVIDENCE|UNKNOWN}]
  confidence_policy  : {"complete_min_prob", "complete_min_margin", "incomplete_min_prob"} (null = 미적용)
  model              : {"provider", "max_edge", ...}  — choice model 이름 (StepCheckService가 주입)
  question           : (선택) {"instructions", "state"} — 비우면 범용 기본 문구. state = Step 지시문 대신 쓸 중립 관찰 문구
  observability      : (선택) state 판정 전 '판단에 필요한 영역이 충분히 관찰 가능한가' gate. 없으면 기존 동작.
                        {"reference_edge_margin": 0.005,        # reference box가 이미지 경계에 이 비율 이내로 닿으면
                                                                 #   기준이 잘린 것 → 상대 영역 신뢰 불가 → UNKNOWN
                         "min_region_visible_fraction": 0.95,   # required region(focus_area)이 화면 안에 들어온 비율
                         "visibility_question": {"state", "choices": [{"id", "description", "observable": bool}],
                                                 "min_prob"}}  # (선택) 같은 crop에 semantic 관찰 가능성 질문 1회
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

SPEC_VERSION = "verification_spec/1"
FINAL_LABELS = ("COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN")
TRIGGERS = ("continuous", "user_check")


class SpecError(ValueError):
    pass


def _range_ok(r):
    return isinstance(r, (list, tuple)) and len(r) == 2 and all(isinstance(v, (int, float)) for v in r) and r[0] < r[1]


def _validate_focus_area_choice(d):
    fa = d.get("focus_area") or {}
    if fa.get("frame") not in ("reference", "image"):
        raise SpecError("focus_area_choice: focus_area.frame은 reference|image")
    box = fa.get("box") or {}
    if not (_range_ok(box.get("x")) and _range_ok(box.get("y"))):
        raise SpecError("focus_area_choice: focus_area.box {x: [lo, hi], y: [lo, hi]} 필요 (lo < hi)")
    if fa["frame"] == "reference" and not (d.get("reference_object") or {}).get("label"):
        raise SpecError("focus_area_choice: frame=reference이면 reference_object.label 필요")
    choices = d.get("choices") or []
    ids = [c.get("id") for c in choices]
    if len(choices) < 2 or not all(ids) or len(set(ids)) != len(ids):
        raise SpecError("focus_area_choice: choices는 2개 이상, id는 비어 있지 않고 서로 달라야 한다")
    for c in choices:
        if not c.get("description") or c.get("evidence") not in FINAL_LABELS:
            raise SpecError(f"focus_area_choice: choice에 description과 evidence({FINAL_LABELS}) 필요: {c}")
    evs = {c["evidence"] for c in choices}
    if FINAL_LABELS[0] not in evs or evs == {FINAL_LABELS[0]}:
        raise SpecError("focus_area_choice: COMPLETE choice와 COMPLETE가 아닌 choice가 모두 필요")
    for k, v in (d.get("confidence_policy") or {}).items():
        if k not in ("complete_min_prob", "complete_min_margin", "incomplete_min_prob"):
            raise SpecError(f"focus_area_choice: 알 수 없는 confidence_policy 키: {k}")
        if v is not None and not (isinstance(v, (int, float)) and 0.0 <= v <= 1.0):
            raise SpecError(f"focus_area_choice: confidence_policy.{k}는 null 또는 0–1")
    if not (d.get("model") or {}).get("provider"):
        raise SpecError("focus_area_choice: model.provider 필요")
    if d.get("safety_gates"):
        raise SpecError("focus_area_choice: safety_gates 미지원 (trigger=user_check 절차 사용)")
    obs = d.get("observability")
    if obs is not None:
        unknown = set(obs) - {"reference_edge_margin", "min_region_visible_fraction", "visibility_question", "note"}
        if unknown:
            raise SpecError(f"focus_area_choice: 알 수 없는 observability 키: {sorted(unknown)}")
        for k in ("reference_edge_margin", "min_region_visible_fraction"):
            v = obs.get(k)
            if v is not None and not (isinstance(v, (int, float)) and 0.0 <= v <= 1.0):
                raise SpecError(f"focus_area_choice: observability.{k}는 null 또는 0–1")
        vq = obs.get("visibility_question")
        if vq is not None:
            cs = vq.get("choices") or []
            if len(cs) < 2 or not all(c.get("id") and c.get("description") and isinstance(c.get("observable"), bool) for c in cs):
                raise SpecError("observability.visibility_question.choices: id·description·observable(bool) 필요, 2개 이상")
            if not any(c["observable"] for c in cs) or all(c["observable"] for c in cs):
                raise SpecError("observability.visibility_question: observable=true / false choice가 모두 필요")
            mp = vq.get("min_prob")
            if mp is not None and not (isinstance(mp, (int, float)) and 0.0 <= mp <= 1.0):
                raise SpecError("observability.visibility_question.min_prob는 null 또는 0–1")


def _validate_reference_compare(d):
    """reference_compare: 전수자 파이프라인이 자동 생성하는 범용 spec. 장비별 좌표·임계값이 필요 없다."""
    refs = d.get("reference_images") or {}
    if not refs.get("complete"):
        raise SpecError("reference_compare: reference_images.complete(전수자 완료 장면) 필요")
    if set(refs) - {"complete", "before"}:
        raise SpecError(f"reference_compare: reference_images 키는 complete/before만: {sorted(refs)}")
    if not (d.get("model") or {}).get("provider"):
        raise SpecError("reference_compare: model.provider 필요")
    if d.get("choices"):
        evs = {c.get("evidence") for c in d["choices"]}
        if FINAL_LABELS[0] not in evs or evs == {FINAL_LABELS[0]} or not evs <= set(FINAL_LABELS):
            raise SpecError("reference_compare: choices에 COMPLETE와 COMPLETE가 아닌 evidence가 모두 필요")
    if d.get("focus_area"):
        fa = d["focus_area"]
        if fa.get("frame") != "reference" or not (_range_ok((fa.get("box") or {}).get("x")) and _range_ok((fa.get("box") or {}).get("y"))):
            raise SpecError("reference_compare: focus_area는 frame=reference + box{x,y}")
        if not (d.get("reference_object") or {}).get("label"):
            raise SpecError("reference_compare: focus_area를 쓰면 reference_object.label 필요")


def _validate_temporal_roi(d):
    """temporal_roi: recent window(여러 frame)의 ROI 신호로 시간 상태(깜빡임 멈춤, 흐름 멈춤)를 판정한다."""
    t = d.get("temporal") or {}
    if t.get("signal") not in ("blink_stop", "motion_stop"):
        raise SpecError("temporal_roi: temporal.signal은 blink_stop | motion_stop")
    roi = d.get("focus_area") or {}
    if roi.get("frame") not in ("reference", "image") or not (_range_ok((roi.get("box") or {}).get("x")) and _range_ok((roi.get("box") or {}).get("y"))):
        raise SpecError("temporal_roi: focus_area(ROI) {frame, box{x,y}} 필요")
    if roi["frame"] == "reference" and not (d.get("reference_object") or {}).get("label"):
        raise SpecError("temporal_roi: frame=reference이면 reference_object.label 필요")
    if float(t.get("min_window_sec", 2.0)) <= 0:
        raise SpecError("temporal_roi: min_window_sec > 0")


@dataclass(frozen=True)
class VerificationSpec:
    verifier_type: str
    target_object: dict
    reference_object: dict | None = None
    relation: dict = field(default_factory=dict)
    reference_features: dict = field(default_factory=dict)
    safety_gates: tuple = ()
    detector: dict = field(default_factory=dict)
    procedure_id: str | None = None
    step_id: str | None = None
    spec_id: str | None = None
    provenance: dict = field(default_factory=dict)
    detection_groups: dict = field(default_factory=dict)
    trigger: str = "continuous"   # continuous | user_check (사용자가 [상태 확인]을 누를 때만 1회 실행)
    focus_area: dict = field(default_factory=dict)
    choices: tuple = ()
    confidence_policy: dict = field(default_factory=dict)
    model: dict = field(default_factory=dict)
    question: dict = field(default_factory=dict)
    observability: dict | None = None
    reference_images: dict = field(default_factory=dict)   # reference_compare: {"complete": path, "before": path}
    temporal: dict = field(default_factory=dict)           # temporal_roi: {"signal", "min_window_sec", ...}

    def base_labels(self):
        """base verifier용 detector label. detection_groups가 없으면 shared query (모든 label)."""
        return list(self.detection_groups["base"]) if self.detection_groups else self.detection_labels()

    def detection_labels(self):
        """한 번의 detector 호출로 찾을 label 목록 (순서 유지, 중복 제거)."""
        labels = list(self.detector.get("labels") or [])
        for x in (self.reference_object or {}).get("label"), self.target_object.get("label"):
            if x:
                labels.append(x)
        for g in self.safety_gates:
            labels += [g.get("actor"), g.get("target")]
        out = []
        for lb in labels:
            if lb and lb not in out:
                out.append(lb)
        return out

    @classmethod
    def from_dict(cls, d):
        if d.get("spec_version") != SPEC_VERSION:
            raise SpecError(f"spec_version은 {SPEC_VERSION}이어야 한다: {d.get('spec_version')!r}")
        if d.get("verifier_type") == "focus_area_choice":
            _validate_focus_area_choice(d)
        elif d.get("verifier_type") == "reference_compare":
            _validate_reference_compare(d)
        elif d.get("verifier_type") == "criteria_choice":
            if not (d.get("model") or {}).get("provider"):
                raise SpecError("criteria_choice: model.provider 필요")
        elif d.get("verifier_type") == "temporal_roi":
            _validate_temporal_roi(d)
        elif not (d.get("target_object") or {}).get("label"):
            raise SpecError("target_object.label 필요")
        if d.get("trigger", "continuous") not in TRIGGERS:
            raise SpecError(f"trigger는 {TRIGGERS} 중 하나: {d.get('trigger')!r}")
        if d.get("verifier_type") == "object_presence":
            rel, rf = d.get("relation") or {}, d.get("reference_features") or {}
            if rel.get("type") != "inside_roi" or rel.get("roi_frame", "reference") not in ("reference", "image"):
                raise SpecError("object_presence: relation {type: inside_roi, roi_frame: reference|image} 필요")
            missing = [k for k in ("roi_inner", "roi_outer", "size_inner", "size_outer") if k not in rf]
            if missing:
                raise SpecError(f"object_presence: reference_features에 {missing} 필요")
            if rel.get("roi_frame", "reference") == "reference" and not (d.get("reference_object") or {}).get("label"):
                raise SpecError("object_presence: roi_frame=reference이면 reference_object.label 필요")
        for g in d.get("safety_gates", ()):
            for k in ("type", "actor", "target"):
                if not g.get(k):
                    raise SpecError(f"safety_gate.{k} 필요: {g}")
            for k in ("on_strong", "on_ambiguous"):
                if g.get(k, "INCOMPLETE_EVIDENCE" if k == "on_strong" else "UNKNOWN") not in FINAL_LABELS[1:]:
                    raise SpecError(f"safety_gate.{k}는 INCOMPLETE_EVIDENCE 또는 UNKNOWN만 가능 (gate는 COMPLETE를 만들지 않는다)")
            if g.get("on_unknown_strong") not in (None, "INCOMPLETE_EVIDENCE"):
                raise SpecError("safety_gate.on_unknown_strong는 INCOMPLETE_EVIDENCE 또는 미설정만 가능 (UNKNOWN은 demote만)")
        groups = d.get("detection_groups") or {}
        if groups:
            if not groups.get("base"):
                raise SpecError("detection_groups.base 필요")
            tgt = None if d.get("verifier_type") == "focus_area_choice" else d["target_object"]["label"]  # 설명용 target
            need = [x for x in ((d.get("reference_object") or {}).get("label"), tgt) if x]
            missing = [x for x in need if x not in groups["base"]]
            if missing:
                raise SpecError(f"detection_groups.base에 reference/target label이 없다: {missing}")
            for g in d.get("safety_gates", ()):
                if g.get("actor_source"):          # 외부 ActorProvider가 actor를 공급 (detector group 불필요)
                    continue
                grp = g.get("detection_group")
                if grp is None or grp not in groups:
                    raise SpecError(f"detection_groups가 있으면 각 gate는 detection_group 또는 actor_source를 지정해야 한다: {grp!r}")
                if g["actor"] not in groups[grp]:
                    raise SpecError(f"gate actor '{g['actor']}'가 detection_group '{grp}'에 없다")
        keys = {k for k in cls.__dataclass_fields__}
        return cls(**{**{k: v for k, v in d.items() if k in keys}, "target_object": d.get("target_object") or {},
                      "safety_gates": tuple(d.get("safety_gates", ())), "choices": tuple(d.get("choices", ()))})

    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
