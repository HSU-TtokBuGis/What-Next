"""Performer Step Check application layer — Approved Skill → 현재 Step → Visual Target / Check → Router → verifier → UI 결과.

  skill   = ApprovedSkill.load("server/data/skills/nespresso_coffee.prototype.json")
  service = PerformerService({skill.skill_id: skill}, check_service)   # check_service = verifiers.router.StepCheckService
  session = service.start_session(skill.skill_id)
  session.view()                       # 현재 Step (AI 없음)
  session.request_check(frame)         # 사용자가 [상태 확인]을 눌렀을 때 1회. frame = JPEG bytes 또는 이미지 경로
  session.manual_confirm()             # manual Step에서 사용자가 [확인했어요] (AI 판정 아님)
  session.next() / session.previous()  # Step 이동은 사용자 action만

원칙
- Step은 verification_spec_id만 참조한다. verifier 선택은 registry/router가 한다 (Step id 분기 없음).
- Visual Target(어디를 볼지)과 Visual Check(상태 확인 가능 여부)는 독립이다.
- spec이 없는 Step = MANUAL_ONLY. 오류가 아니다. verifier를 호출하지 않는다.
- AI 결과는 current_step_index를 바꾸지 않는다. auto_advance는 항상 False.
- 검증 중 오류(detector, model timeout, 형식 위반, 미주입)는 CHECK_ERROR. COMPLETE로 fallback하지 않는다.
- UI에는 필요한 정보만 보낸다 (detector bbox 전체·모델 raw 응답은 보내지 않는다).
- manual_confirmed는 사용자 확인 기록일 뿐이다. COMPLETE evidence·check result로 만들지 않는다.
"""

import io
import itertools
import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .benchmark import ImageSample
from .guidance import (TARGET_SOURCES, build_guidance, compose_message, match_guidance, norm_box, spatial_target_box,
                       target_guidance)
from .paths import AI_ROOT
from .procedure import load_procedure
from .verifiers.router import SpecRegistry

CHECK_AVAILABLE, MANUAL_ONLY = "CHECK_AVAILABLE", "MANUAL_ONLY"
STEP_MODE = {CHECK_AVAILABLE: "AUTO_CHECK", MANUAL_ONLY: "MANUAL"}
# Verification capability ("이 Step을 검증할 수 있는가") — trigger mode("언제 검증하는가")와 독립이다.
AUTO_VERIFY, ASSISTED_MANUAL, MANUAL_ONLY_CAP = "AUTO_VERIFY", "ASSISTED_MANUAL", "MANUAL_ONLY"
# ai/server: 전수자 파이프라인이 자동 생성한 범용 spec. COMPLETE를 확신할 때만 '확인됨', 그 외에는 '직접 확인'으로 넘긴다.
AI_ASSIST = "AI_ASSIST"
CAPABILITIES = (AUTO_VERIFY, AI_ASSIST, ASSISTED_MANUAL, MANUAL_ONLY_CAP)
CHECK_CAPS = (AUTO_VERIFY, AI_ASSIST)                    # verifier를 부르는 capability
CONFIRM_KIND = {AUTO_VERIFY: None, AI_ASSIST: "CRITERIA_CHECK", ASSISTED_MANUAL: "CRITERIA_CHECK", MANUAL_ONLY_CAP: "SIMPLE_CONFIRM"}
CHECK_DEADLINE_S = 2.0      # 수행자 판정 최대 2초 (설계 요구사항). engine 대기 + 추론 합계
TRIGGER_FIELDS = ("trigger_mode", "check_mode", "trigger")   # capability binding에 넣으면 안 되는 키 (trigger는 client 설정)
RESULT_OF_LABEL = {"COMPLETE_EVIDENCE": "COMPLETE", "INCOMPLETE_EVIDENCE": "INCOMPLETE", "UNKNOWN": "UNKNOWN"}
CONTRACT_VERSION = "step_check_result/1"

UI = {  # UI 상태 → 문구·가능한 action. 다음 Step 이동은 항상 사용자 버튼.
    "COMPLETE": {"tone": "success", "title": "✓ 현재 상태가 완료 기준과 일치합니다.",
                 "message": "확인이 끝났으면 [다음]을 눌러 진행하세요.", "actions": ["next", "recheck"]},
    "INCOMPLETE": {"tone": "warning", "title": "현재 상태가 완료 기준과 다릅니다.",
                   "message": "작업 상태를 다시 확인해 주세요.", "actions": ["recheck", "next"]},
    "UNKNOWN": {"tone": "neutral", "title": "현재 화면으로는 상태를 확실히 확인할 수 없습니다.",
                "message": "카메라 위치를 조정해 다시 확인하거나, 직접 확인 후 진행하세요.", "actions": ["recheck", "next"]},
    "CHECK_ERROR": {"tone": "neutral", "title": "상태 확인을 완료하지 못했습니다.",
                    "message": "잠시 후 다시 시도하거나, 직접 확인 후 진행하세요.", "actions": ["recheck", "next"]},
    "MANUAL": {"tone": "info", "title": "이 단계는 자동 상태 확인을 지원하지 않습니다.",
               "message": "작업 상태를 직접 확인한 뒤 다음 단계로 진행하세요.", "actions": ["next"]},
    "ASSISTED_MANUAL": {"tone": "info", "title": "이 단계는 화면의 안내와 완료 기준을 보고 직접 확인합니다.",
                        "message": "표시된 위치와 전수자 완료 장면을 비교한 뒤 [완료 기준 확인]을 누르세요.", "actions": ["next"]},
    # AI_ASSIST에서 COMPLETE가 아닌 결과: '다르다'고 단정하지 않는다 (범용 판정의 INCOMPLETE는 믿을 근거가 부족 → False Guidance 방지)
    "NOT_CONFIRMED": {"tone": "neutral", "title": "AI가 완료 상태를 확신하지 못했습니다.",
                      "message": "전수자 완료 장면과 비교해 직접 확인하거나, 대상이 잘 보이게 비춘 뒤 다시 확인하세요.",
                      "actions": ["recheck", "manual_confirm", "next"]},
    "TEMPORAL_WAIT": {"tone": "info", "title": "변화를 지켜보는 중입니다.",
                      "message": "카메라를 표시된 곳에 둔 채 잠시 기다려 주세요.", "actions": ["recheck", "manual_confirm", "next"]},
    "CHECK_BUSY": {"tone": "neutral", "title": "AI 확인이 잠시 밀려 있습니다.",
                   "message": "곧 다시 확인합니다. 급하면 직접 확인 후 진행하세요.", "actions": ["recheck", "next"]},
}
TEMPORAL_REASON = {
    "temporal_active": "아직 진행 중입니다 (변화가 계속 보입니다).",
    "temporal_not_started": "아직 시작된 변화가 보이지 않습니다. 시작된 뒤 멈출 때까지 기다려 주세요.",
    "temporal_confirming": "멈춘 것 같습니다. 한 번 더 확인합니다.",
    "temporal_stopped": "변화가 멈췄습니다.",
    "temporal_uncertain": "변화를 확실히 보지 못했습니다. 표시된 곳을 계속 비춰 주세요.",
}
# verifier rule → 사용자용 짧은 이유 (범용 rule 이름 기준. Step 이름을 모른다)
RULE_REASON = {
    "reference_not_confident": "기준이 되는 물체를 화면에서 찾지 못했습니다.",
    "focus_area_out_of_frame": "확인할 영역이 화면 밖에 있습니다.",
    "reference_not_fully_in_frame": "기준이 되는 장비 전체가 화면에 들어오지 않았습니다.",
    "required_region_not_fully_in_frame": "확인할 영역이 화면에 충분히 들어오지 않았습니다.",
    "required_region_not_observable": "확인할 영역이 잘리거나 가려져 상태를 판단할 수 없습니다.",
    "no_target": "확인할 대상이 화면에 보이지 않습니다.",
    "target_outside_zone": "대상이 기준 위치에서 벗어나 있습니다.",
    "target_outside_roi": "대상이 확인 영역 밖에 있습니다.",
    "target_near_zone_or_low_confidence": "대상 위치가 경계에 있거나 확실하지 않습니다.",
    "target_near_roi_or_low_confidence": "대상 위치가 경계에 있거나 확실하지 않습니다.",
    "target_in_zone": "대상이 기준 위치에 있습니다.",
    "target_inside_roi": "대상이 확인 영역 안에 있습니다.",
    "complete_low_probability": "완료 상태로 보이지만 확신이 부족합니다.",
    "complete_low_margin": "완료 상태로 보이지만 확신이 부족합니다.",
    "incomplete_low_probability": "상태를 확실히 구분하지 못했습니다.",
}
ERROR_REASON = {
    "VerifierUnavailable": "AI 확인 엔진에 연결할 수 없습니다.",
    "TimeoutError": "AI 확인 시간이 초과되었습니다.",
}


class SkillError(ValueError):
    pass


class StaleStepError(RuntimeError):
    """요청 frame이 찍힌 Step과 현재 Step이 다르다 (사용자가 그 사이 이동) → 결과를 쓰지 않는다 (HTTP 409)."""


REGION_VETO = -0.02          # E30: 작업 위치 영역 delta가 이 값 이하이면 [다 했어요] 자기 보정 통과를 거부
CHECK_META_KEYS = ("check_mode", "scene_version", "trigger_reason", "check_seq", "step_id", "client_ts", "frame_w",
                   "frame_h", "monitor_phase", "complete_count", "debug",
                   # HANDHELD_AUTO (실험): stale 판정 기준 장면 · 분류 · best-frame
                   "material_scene_version", "motion_class", "motion_sample_version", "frame_age_ms", "best_frame",
                   "capture_ms")   # 앱: 사진 찍기에 걸린 시간 (실기기 속도 기록)
EVENT_TYPES = ("check_outcome", "user_action", "trial_start", "trial_end", "check_mode", "monitor",
               "motion_sample", "calibration_start", "calibration_end")


@dataclass(frozen=True)
class StepInfo:
    index: int
    step_id: str
    order: int
    title: str
    instruction: str
    cautions: tuple
    expert_tip: str | None
    expert_speech: str | None
    visual_target: dict | None
    completion_criteria: tuple
    in_progress_criteria: tuple
    check_availability: str
    verification_spec_id: str | None
    visual_check_note: str | None = None
    skill_id: str | None = None
    reference_image: str | None = None       # 전수자 참고 장면 이미지 파일 (있을 때만). 없으면 UI가 영역을 숨긴다
    capability: str = MANUAL_ONLY_CAP
    capability_reason: str | None = None
    strategy: str | None = None               # AUTO_VERIFY의 verifier_type (spatial_relation / focus_area_choice)
    target: dict | None = None                # 승인된 target 영역 정의 (source, frame, box | from_spec) — 좌표는 서버만
    reference_frame: dict | None = None       # 전수자 완료 장면 출처 {video, t, shows}
    check_input: str = "frame"                # frame(사진 1장) | window(최근 N초 frame 묶음, temporal_roi)
    window: dict | None = None                # {"seconds", "fps"} — check_input=window일 때 client가 모을 양
    observe_seconds: float | None = None      # ASSISTED_MANUAL 시간 상태: 이만큼 지켜본 뒤 확인하라는 안내
    reference_before: str | None = None       # 전수자 시점 '시작 전' 장면 (sNN_before.jpg). 수행자가 카메라 각도를 맞추는 기준
    manual_notes: tuple = ()                  # 전수자가 승인한 설명서 사실·준비 (이 Step 관련). [{text, kind, label}]
    lesson_clip: dict | None = None           # 튜토리얼 '배우기' 화면의 전수자 시연 구간 {start, end, url} (E27)

    @property
    def reference_image_url(self):
        return f"/api/skills/{self.skill_id}/steps/{self.step_id}/reference.jpg" if self.reference_image else None

    @property
    def reference_before_url(self):
        return f"/api/skills/{self.skill_id}/steps/{self.step_id}/before.jpg" if self.reference_before else None

    @property
    def check_available(self):
        return self.check_availability == CHECK_AVAILABLE

    @property
    def manual_allowed(self):
        """직접 확인 가능: 자동 확인이 없는 Step + AI_ASSIST(범용 AI가 확신하지 못하면 사람이 확인)."""
        return self.capability != AUTO_VERIFY

    def to_dict(self):
        return {"index": self.index, "step_id": self.step_id, "order": self.order, "title": self.title,
                "instruction": self.instruction, "cautions": list(self.cautions), "expert_tip": self.expert_tip,
                "expert_speech": self.expert_speech, "visual_target": self.visual_target,
                "completion_criteria": list(self.completion_criteria),
                "in_progress_criteria": list(self.in_progress_criteria),
                "visual_check": {"availability": self.check_availability, "available": self.check_available,
                                 "verification_spec_id": self.verification_spec_id, "note": self.visual_check_note},
                "capability": self.capability, "capability_reason": self.capability_reason, "strategy": self.strategy,
                "confirm_kind": CONFIRM_KIND[self.capability],
                "target": {"source": (self.target or {}).get("source", "SEMANTIC_ONLY"), "label": (self.target or {}).get("label"),
                           "locatable": self.target_locatable},
                "reference_image_url": self.reference_image_url, "reference_frame": self.reference_frame,
                "reference_before_url": self.reference_before_url,
                "check_input": self.check_input, "window": self.window, "observe_seconds": self.observe_seconds,
                "manual_allowed": self.manual_allowed, "manual_notes": [dict(n) for n in self.manual_notes],
                "lesson_clip": dict(self.lesson_clip) if self.lesson_clip else None}

    @property
    def target_locatable(self):
        """검증 없이도 target 영역을 화면에 투영할 수 있는가 (reference 기준 승인 영역이 있을 때)."""
        if not self.target or self.target.get("source", "SEMANTIC_ONLY") == "SEMANTIC_ONLY":
            return False
        # REFERENCE_MATCH는 전수자가 확인한 영역만 (자동 제안은 27개 중 4개 틀림 — E26b)
        return self.target["source"] != "REFERENCE_MATCH" or self.target.get("status") == "confirmed"


class ApprovedSkill:
    """Procedure(Step 내용) + Step별 Visual Check 연결(verification_spec_id). Step id 분기 없이 데이터로만 연결한다."""

    def __init__(self, skill_id, procedure, registry, bindings, *, status="approved", source=None, reference_dir=None,
                 targets=None, reference_frames=None, meta=None):
        self.skill_id, self.procedure, self.registry, self.status = skill_id, procedure, registry, status
        self.meta = dict(meta or {})          # equipment, equipment_en, knowledge_dir, review …
        self.reference_frames = dict(reference_frames or {})
        self.targets = dict(targets or {})
        for tid, t in self.targets.items():
            if t.get("source") not in TARGET_SOURCES:
                raise SkillError(f"target {tid}: source는 {TARGET_SOURCES} 중 하나: {t.get('source')!r}")
            if t["source"] != "SEMANTIC_ONLY" and not (t.get("box") or t.get("from_spec")):
                raise SkillError(f"target {tid}: box 또는 from_spec 필요")
            if t.get("from_spec"):
                registry.get_by_id(t["from_spec"])
        self.reference_dir = Path(reference_dir) if reference_dir else None
        self.source = source or {}
        known = {s.step_id for s in procedure.steps}
        unknown = set(bindings) - known
        if unknown:
            raise SkillError(f"Procedure에 없는 step: {sorted(unknown)}")
        self.bindings = bindings
        for sid, b in bindings.items():
            spec_id = b.get("verification_spec_id")
            if spec_id is None:
                continue
            spec = registry.get_by_id(spec_id)            # 없으면 UnknownSpecError
            if (spec.procedure_id, spec.step_id) != (procedure.procedure_id, sid):
                raise SkillError(f"{sid}의 spec {spec_id}는 {spec.procedure_id}/{spec.step_id}용이다")
            if spec.trigger != "user_check":
                raise SkillError(f"{sid}의 spec {spec_id}: prototype Step Check는 trigger=user_check만 지원")
        self.capability_explicit = any("capability" in b for b in bindings.values())
        for s in procedure.steps:
            self._validate_capability(s, bindings.get(s.step_id, {}))
        self._manual = self._load_manual_notes()
        self.steps = tuple(self._info(i, s) for i, s in enumerate(procedure.steps))

    def _load_manual_notes(self):
        """knowledge/external.json의 승인된 설명서 사실 중 Step 번호가 있는 것 → {order: [note]} (E25: Step 화면에도 보이게)."""
        kd = self.meta.get("knowledge_dir")
        p = AI_ROOT / kd / "external.json" if kd else None
        if not p or not p.is_file():
            return {}
        try:
            ext = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        label = "제조사 설명서" + (f" ({ext['model']})" if ext.get("model") else "") + " · 전수자 확인"
        out = {}
        for a in ext.get("approved", []):
            o = int(a.get("step_order") or 0)
            if o >= 1 and a.get("text"):
                out.setdefault(o, []).append({"text": a["text"], "kind": a.get("kind", "fact"), "label": label})
        return out

    def _validate_capability(self, s, b):
        """capability를 쓰는 skill이면 모든 Step이 capability를 명시해야 한다 (manual을 기본 fallback으로 두지 않는다)."""
        bad = [k for k in TRIGGER_FIELDS if k in b]
        if bad:
            raise SkillError(f"{s.step_id}: trigger 설정({bad})은 Step capability에 넣지 않는다 (client trigger mode와 독립)")
        if not self.capability_explicit:
            return
        cap = b.get("capability")
        if cap not in CAPABILITIES:
            raise SkillError(f"{s.step_id}: capability 누락 또는 알 수 없음 ({cap!r}). {CAPABILITIES} 중 하나를 명시")
        if cap in CHECK_CAPS and not b.get("verification_spec_id"):
            raise SkillError(f"{s.step_id}: {cap}인데 verification_spec_id가 없다")
        if cap not in CHECK_CAPS and b.get("verification_spec_id"):
            raise SkillError(f"{s.step_id}: {cap}인데 verification_spec_id가 있다 (AUTO_VERIFY/AI_ASSIST로 승격하거나 제거)")
        if cap == MANUAL_ONLY_CAP and not b.get("capability_reason"):
            raise SkillError(f"{s.step_id}: MANUAL_ONLY에는 이유(capability_reason)가 필요하다")
        if cap == ASSISTED_MANUAL:
            if not s.criteria.complete:
                raise SkillError(f"{s.step_id}: ASSISTED_MANUAL인데 완료 기준(criteria.complete)이 없다")
            if not b.get("capability_reason"):
                raise SkillError(f"{s.step_id}: ASSISTED_MANUAL에는 자동 검증하지 않는 이유(capability_reason)가 필요하다")
        tref = (b.get("target") or {}).get("region")
        if tref and tref not in self.targets:
            raise SkillError(f"{s.step_id}: 정의되지 않은 target region {tref!r}")

    @classmethod
    def load(cls, path, *, registry=None, root=AI_ROOT):
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        if d.get("schema_version") != "approved_skill/1":
            raise SkillError(f"schema_version은 approved_skill/1: {d.get('schema_version')!r}")
        proc = load_procedure(Path(root) / d["procedure"])
        registry = registry or SpecRegistry.from_dir(Path(root) / d["verification_spec_dir"])
        ref_dir = Path(root) / d["reference_dir"] if d.get("reference_dir") else None
        meta = {k: d.get(k) for k in ("equipment", "equipment_en", "knowledge_dir", "review", "title")}
        meta["equipment_en"] = meta["equipment_en"] or proc.source.get("equipment_en")
        return cls(d["skill_id"], proc, registry, d.get("steps") or {}, status=d.get("status", "approved"),
                   source={"skill_file": str(path), "procedure": d["procedure"]}, reference_dir=ref_dir,
                   targets=d.get("targets"), reference_frames=d.get("reference_frames"), meta=meta)

    @property
    def title(self):
        return self.procedure.title

    def _info(self, i, s):
        b = self.bindings.get(s.step_id, {})
        spec_id = b.get("verification_spec_id")
        cautions = tuple({"text": m.description, "correction": m.correction, "severity": m.severity, "origin": m.origin}
                         for m in s.criteria.mistakes)
        vt = {**s.visual_target} if s.visual_target else None
        if vt is not None:
            vt["reference_frames"] = [{"video": r.video, "t": r.t, "t_end": r.t_end, "shows": r.shows} for r in s.references]
        ref_img = self.reference_dir / f"{s.step_id}.jpg" if self.reference_dir else None
        ref_before = self.reference_dir / f"{s.step_id}_before.jpg" if self.reference_dir else None
        cap = b.get("capability") or (AUTO_VERIFY if spec_id else MANUAL_ONLY_CAP)
        strategy = self.registry.get_by_id(spec_id).verifier_type if spec_id else None
        t = b.get("target") or {}
        target = {**self.targets[t["region"]], "id": t["region"]} if t.get("region") else ({"source": "SEMANTIC_ONLY"} if t else None)
        if target is not None:
            target["label"] = t.get("label") or (vt or {}).get("name")
        complete_refs = [r for r in s.references if r.shows == "complete"]
        rf_t = (self.reference_frames.get("t") or {}).get(s.step_id)
        ref_frame = None
        if ref_img and ref_img.is_file():
            if rf_t is not None:
                ref_frame = {"video": self.reference_frames.get("video"), "t": rf_t, "shows": "complete",
                             "override": (self.reference_frames.get("overridden_from_procedure") or {}).get(s.step_id)}
            elif complete_refs:
                ref_frame = {"video": complete_refs[-1].video, "t": complete_refs[-1].t, "shows": "complete"}
        spec = self.registry.get_by_id(spec_id) if spec_id else None
        window = None
        if spec is not None and spec.verifier_type == "temporal_roi":
            window = {"seconds": max(float(spec.temporal.get("min_window_sec", 2.0)), s.verification.sampling.window_sec or 3.0),
                      "fps": s.verification.sampling.fps or 4.0}
        return StepInfo(index=i, step_id=s.step_id, order=s.order, title=b.get("title") or s.instruction,
                        instruction=s.instruction, cautions=cautions, expert_tip=b.get("expert_tip"),
                        expert_speech=(s.evidence or {}).get("source_speech"), visual_target=vt,
                        completion_criteria=s.criteria.complete, in_progress_criteria=s.criteria.in_progress,
                        check_availability=CHECK_AVAILABLE if spec_id else MANUAL_ONLY,
                        verification_spec_id=spec_id, visual_check_note=b.get("visual_check_note"),
                        skill_id=self.skill_id, reference_image=str(ref_img) if ref_img and ref_img.is_file() else None,
                        capability=cap, capability_reason=b.get("capability_reason"), strategy=strategy, target=target,
                        reference_frame=ref_frame, check_input="window" if window else "frame", window=window,
                        observe_seconds=b.get("observe_seconds"),
                        reference_before=str(ref_before) if ref_before and ref_before.is_file() else None,
                        manual_notes=tuple(self._manual.get(s.order, ())),
                        lesson_clip=self._lesson_clip(s, ref_frame))

    def _lesson_clip(self, s, ref_frame):
        """전수자 시연 구간: 시작 전 장면 ~ 완료 장면 (+ 관찰 구간). 최대 20초 (끝 쪽 = 결과를 보여 주는 쪽을 남긴다)."""
        starts = [r.t for r in s.references if r.shows == "before" and r.t is not None]
        ends = [r.t_end or r.t for r in s.references if r.shows == "complete" and r.t is not None]
        if ref_frame and ref_frame.get("t") is not None:
            ends.append(float(ref_frame["t"]))
        rng = (s.evidence or {}).get("observation_range")
        if rng and len(rng) == 2:
            starts.append(rng[0])
            ends.append(rng[1])
        if not starts or not ends:
            return None
        end = max(ends) + 0.8
        start = max(0.0, min(starts) - 0.5, end - 20.0)
        if end - start < 1.0:
            return None
        return {"start": round(start, 1), "end": round(end, 1),
                "url": f"/api/skills/{self.skill_id}/clip/{start:.1f}-{end:.1f}.mp4"}

    def summary(self):
        return {"skill_id": self.skill_id, "title": self.title, "status": self.status, "n_steps": len(self.steps),
                "equipment": self.meta.get("equipment"),
                "steps": [{"step_id": s.step_id, "order": s.order, "title": s.title,
                           "check_availability": s.check_availability, "capability": s.capability} for s in self.steps],
                "coverage": coverage(self)}


def coverage(skill):
    """Step capability coverage 지표 (자동화 비율 자랑용이 아니라 구조 점검용)."""
    st = skill.steps
    n = len(st) or 1
    assisted = [s for s in st if s.target_locatable or s.reference_image or (s.target and s.target.get("source") == "SEMANTIC_ONLY")
                or (s.capability != MANUAL_ONLY_CAP and s.completion_criteria)]
    manual_only = [s for s in st if s.capability == MANUAL_ONLY_CAP and not s.target_locatable and not s.reference_image]
    return {"n_steps": len(st),
            "counts": {c: sum(s.capability == c for s in st) for c in CAPABILITIES},
            "auto_verification_coverage": round(sum(s.capability == AUTO_VERIFY for s in st) / n, 3),
            "ai_check_coverage": round(sum(s.capability in CHECK_CAPS for s in st) / n, 3),
            "assisted_coverage": round(len(assisted) / n, 3),
            "manual_only_coverage": round(len(manual_only) / n, 3),
            "target_guidance_coverage": round(sum(s.target_locatable or s.capability == AUTO_VERIFY for s in st) / n, 3),
            "reference_guidance_coverage": round(sum(bool(s.reference_image) for s in st) / n, 3)}


def _frame_loader(base_loader):
    """frame이 bytes(카메라 JPEG)면 매번 새 BytesIO로 연다. 경로면 그대로."""
    def load(src, max_edge):
        return base_loader(io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else src, max_edge)
    return load


def user_reason(evidence, spec):
    """사용자용 짧은 이유. focus_area_choice는 모델이 고른 choice 설명(spec 문구)을 쓴다."""
    dec = evidence.get("decision") or {}
    rule = evidence.get("rule")
    if dec.get("top1") and rule in ("complete_choice", "incomplete_choice", "unknown_choice"):
        desc = next((c["description"] for c in spec.choices if c["id"] == dec["top1"]), None)
        if desc:
            return desc
    return RULE_REASON.get(rule)


def public_evidence(evidence):
    """UI/backend에 넘길 최소 evidence (bbox·raw 응답 제외)."""
    dec = evidence.get("decision") or {}
    out = {"rule": evidence.get("rule"), "verifier_type": evidence.get("verifier_type")}
    if dec:
        out.update(choice=dec.get("top1"), choice_probability=dec.get("p_top1"))
    if evidence.get("reference_confidence") is not None:
        out["reference_confidence"] = round(float(evidence["reference_confidence"]), 3)
    if isinstance(evidence.get("latency_ms"), dict):     # 단계별 지연 (detector / model / 전체) — 실시간 병목 추적용
        out["timing_ms"] = {k: v for k, v in evidence["latency_ms"].items() if isinstance(v, (int, float))}
    return out


class PerformerSession:
    """수행자 1명의 runtime state. AI 결과는 current_step_index를 바꾸지 않는다.

    view_version: state가 바뀔 때마다 1 증가 (Step 이동, manual 확인, check 결과 기록). 모든 view에 실린다.
    client는 이미 그린 것보다 낮은 version의 view를 버린다 → 응답 순서가 뒤바뀌어도 이전 Step UI가 남지 않는다.
    """

    def __init__(self, session_id, skill, check_service, *, clock=time.time, service=None):
        self.session_id, self.skill, self.check_service, self.clock = session_id, skill, check_service, clock
        self.service = service
        self.lock = threading.RLock()
        self.view_version = 0
        self._check_ids = itertools.count(1)
        self.current_step_index = 0
        self.last_check_result = None
        self.last_check_timestamp = None
        self.manual_confirmed = False          # 사용자 직접 확인 (AI 판정 아님)
        self.manual_confirmed_at = None
        self.temporal_gates = {}               # step_id → TemporalGate (시간 상태 Step의 window 누적)
        self.entered_at = clock()              # 현재 Step에 들어온 시각 (예시 수집: 직후 frame = 작업 전 상태)
        self.last_frame, self.last_frame_at = None, None
        self.neg_saved_for = None
        self._selfcal = {}                     # E25 세션 자기 보정: 이 Step 진입 후 수행자 시점 '시작 전' 화면 (Step 이동 시 초기화)

    @property
    def current_step(self):
        return self.skill.steps[self.current_step_index]

    def view(self):
        st = self.current_step
        return {"session_id": self.session_id, "view_version": self.view_version,
                "skill_id": self.skill.skill_id, "skill_title": self.skill.title,
                "step_index": self.current_step_index, "n_steps": len(self.skill.steps),
                "is_first": self.current_step_index == 0, "is_last": self.current_step_index == len(self.skill.steps) - 1,
                "step": st.to_dict(), "step_mode": STEP_MODE[st.check_availability],
                "last_check_result": self.last_check_result,
                "manual_confirmed": self.manual_confirmed, "manual_confirmed_at": self.manual_confirmed_at,
                "capability": st.capability,
                "collect_examples": bool(self.service is not None and getattr(self.service, "example_store", None) is not None),
                "manual_notice": None if st.check_available else
                (UI["ASSISTED_MANUAL"] if st.capability == ASSISTED_MANUAL else UI["MANUAL"])["title"] + " " +
                (UI["ASSISTED_MANUAL"] if st.capability == ASSISTED_MANUAL else UI["MANUAL"])["message"]}

    # ---- target 영역만 찾기 (검증 없음). AUTO_VERIFY 검증 전·ASSISTED_MANUAL에서 "어디를 볼지" 표시 ----
    def locate(self, frame, meta=None):
        meta = {k: v for k, v in (meta or {}).items() if k in CHECK_META_KEYS}
        with self.lock:
            st = self.current_step
            if meta.get("step_id") and meta["step_id"] != st.step_id:
                raise StaleStepError(f"frame은 {meta['step_id']}에서 찍혔지만 현재 Step은 {st.step_id}")
        t0 = time.perf_counter()
        base = {"contract": "target_locate/1", "session_id": self.session_id, "step_id": st.step_id, "status": "TARGET_ONLY",
                "verdict": None, "guidance": None, "error": None, "meta": meta or None}
        label = (st.target or {}).get("label")
        if not st.target_locatable:
            g = target_guidance({"source": "SEMANTIC_ONLY"}, None, (1, 1))
            g["message"] = compose_message(g, label)
            return {**base, "guidance": g, "latency_ms": 0.0}
        if st.target.get("source") == "REFERENCE_MATCH":
            return self._locate_match(st, frame, base, label, t0)
        try:
            tdef = st.target
            det = getattr(self.check_service, "detector", None)
            if det is None:
                raise RuntimeError("detector가 없다")
            from .verifiers.spatial_relation import _load_image
            loader = getattr(self.check_service, "image_loader", None) or _frame_loader(_load_image)
            spec = self.skill.registry.get_by_id(tdef["from_spec"]) if tdef.get("from_spec") else None
            ref_label = tdef.get("reference_object") or (spec.reference_object or {}).get("label")
            lock = self.service.engine_lock if self.service else threading.Lock()
            with lock:
                img = loader(frame, 1024)
                dets, _ = det.detect(img, [ref_label])
            refs = [d for d in dets if d.label == ref_label]
            ref = max(refs, key=lambda d: d.score) if refs else None
            min_score = float(tdef.get("reference_min_score", (spec.reference_object or {}).get("min_score", 0.3) if spec else 0.3))
            ref_box = tuple(ref.box) if ref and ref.score >= min_score else None
            if spec is not None and spec.verifier_type == "spatial_relation" and not tdef.get("box"):
                g = target_guidance({"source": "SEMANTIC_ONLY"}, None, img.size)
                g["kind"] = "TARGET_REGION"
                if ref_box is None:
                    g["hint"] = "SHOW_REFERENCE"
                else:
                    box, basis = spatial_target_box(spec, ref_box)
                    g["target_region"] = norm_box(box, img.size, basis={**basis, "from": tdef.get("from_spec")}, label=label)
                    g["hint"] = "LOOK_AT_TARGET"
            else:
                rdef = dict(tdef)
                if spec is not None and not rdef.get("box"):
                    rdef.update(box=spec.focus_area["box"], frame=spec.focus_area["frame"])
                g = target_guidance(rdef, ref_box, img.size, label=label)
            g["message"] = compose_message(g, label)
            res = {**base, "guidance": g, "reference_confidence": round(float(ref.score), 3) if ref else None}
        except Exception as exc:          # target 표시 실패는 검증 결과가 아니다. 영역을 그리지 않을 뿐
            res = {**base, "status": "LOCATE_ERROR", "error": f"{type(exc).__name__}: {exc}"[:300]}
        res["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return res

    def _locate_match(self, st, frame, base, label, t0):
        """전수자 완료 장면의 확인된 영역을 SIFT → DINOv2로 옮긴다. 둘 다 확신 없으면 영역 없음 (E26)."""
        tdef = st.target
        matcher = getattr(self.service, "target_matcher", None) if self.service is not None else None
        try:
            if matcher is None:
                raise RuntimeError("영역 매칭기가 없다")
            lock = self.service.engine_lock if self.service else threading.Lock()
            with lock:
                box, detail = matcher.locate(AI_ROOT / tdef["image"], tdef["box"], frame, obj=self._object_hint(st))
            from .target_match import _open
            size = _open(frame).size if isinstance(frame, (bytes, bytearray)) else (1, 1)
            g = match_guidance(box, size, detail, label=label)
            g["message"] = compose_message(g, label)
            res = {**base, "guidance": g, "match": {k: v for k, v in detail.items() if k in ("method", "inliers", "frac", "on_target")}}
        except Exception as exc:          # 영역 표시 실패는 검증 결과가 아니다. 그리지 않을 뿐
            res = {**base, "status": "LOCATE_ERROR", "error": f"{type(exc).__name__}: {exc}"[:300]}
        res["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return res

    def observe(self, frame):
        """예시 수집 전용 frame (판정 없음). Step 진입 직후 3초 안의 frame만 '작업 전' 예시로 저장한다."""
        with self.lock:
            st = self.current_step
            self.last_frame, self.last_frame_at = frame, self.clock()
            saved = False
            if self.neg_saved_for != st.step_id and self.clock() - self.entered_at <= 3.0:
                self.neg_saved_for = st.step_id
                self._collect("neg", frame)
                saved = True
            return {"step_id": st.step_id, "saved_as_before_example": saved}

    def manual_confirm(self, frame=None):
        """사용자가 [확인했어요]/[완료 기준 확인]. check result·COMPLETE evidence를 만들지 않는다.
        AUTO_VERIFY(검증된 specialized)만 막는다. AI_ASSIST는 AI가 확신하지 못할 때 사람이 확인해 진행한다."""
        with self.lock:
            if not self.current_step.manual_allowed:
                raise ValueError("검증된 자동 확인 Step에서는 manual_confirm을 쓰지 않는다 ([상태 확인] 사용)")
            # ASSISTED_MANUAL: 사용자가 완료 기준을 보고 확인 / MANUAL_ONLY: 단순 확인. 둘 다 AI 판정 아님
            self.manual_confirmed, self.manual_confirmed_at = True, self.clock()
            self.view_version += 1
            if frame is not None:
                self.last_frame, self.last_frame_at = frame, self.clock()
            self._collect("pos")
            return self.view()

    def _collect(self, label, frame=None):
        """HITL 예시 수집 (opt-in: service.example_store가 있을 때만). 실패해도 수행자 흐름을 막지 않는다."""
        store = getattr(self.service, "example_store", None) if self.service else None
        if store is None:
            return
        frame = frame if frame is not None else self.last_frame
        if label == "pos" and (frame is None or self.last_frame_at is None or self.clock() - self.last_frame_at > 10):
            return
        if not isinstance(frame, (bytes, bytearray)):
            return
        try:
            store.add(self.skill.skill_id, self.current_step.step_id, label, bytes(frame), {"session_id": self.session_id})
        except Exception:  # noqa: BLE001
            pass

    # ---- 사용자 navigation (AI와 무관) ----
    def next(self):
        with self.lock:
            notice = None
            st, r = self.current_step, self.last_check_result
            if st.check_available and (r is None or r["status"] != "COMPLETE") and not self.manual_confirmed:
                notice = "상태 확인이 완료되지 않았습니다. 사용자 판단으로 다음 단계로 이동합니다."
            left = {"step_id": st.step_id, "step_mode": STEP_MODE[st.check_availability],
                    "last_check_status": r["status"] if r else None, "manual_confirmed": self.manual_confirmed}
            moved = self._move(+1)
            return {**self.view(), "moved": moved, "notice": notice if moved else None, "left_step": left if moved else None}

    def previous(self):
        with self.lock:
            moved = self._move(-1)
            return {**self.view(), "moved": moved, "notice": None}

    def _move(self, delta):
        new = min(max(self.current_step_index + delta, 0), len(self.skill.steps) - 1)
        if new == self.current_step_index:
            return False
        self.current_step_index = new
        self.last_check_result, self.last_check_timestamp = None, None
        self.manual_confirmed, self.manual_confirmed_at = False, None
        self.temporal_gates = {}
        self._selfcal = {}
        self.entered_at, self.last_frame, self.last_frame_at, self.neg_saved_for = self.clock(), None, None, None
        self.view_version += 1
        return True

    # ---- [상태 확인] (MANUAL_TRIGGER 버튼 또는 AUTO_MONITOR 자동 trigger — 서버 경로는 같다) ----
    def request_check(self, frame, meta=None):
        meta = {k: v for k, v in (meta or {}).items() if k in CHECK_META_KEYS}
        with self.lock:
            st = self.current_step
            index_before = self.current_step_index
            if meta.get("step_id") and meta["step_id"] != st.step_id:
                self._log_check(meta, st, None, stale="server_step_mismatch")
                raise StaleStepError(f"frame은 {meta['step_id']}에서 찍혔지만 현재 Step은 {st.step_id}")
            check_id = f"{self.session_id}-c{next(self._check_ids)}"
            selfcal_state = self._selfcal
        base = {"contract": CONTRACT_VERSION, "session_id": self.session_id, "skill_id": self.skill.skill_id,
                "step_id": st.step_id, "step_index": st.index, "check_available": st.check_available,
                "verification_spec_id": st.verification_spec_id, "auto_advance": False, "check_id": check_id,
                "meta": meta or None, "guidance": None}
        if not st.check_available:
            res = {**base, "status": "MANUAL", "result": None, "reason": None, "verifier_type": None,
                   "latency_ms": 0.0, "evidence": None, "error": None, "ui": {"state": "MANUAL", **UI["MANUAL"]}}
            self._assist(res, st, frame, selfcal_state, claim=meta.get("trigger_reason") == "user_claim")
            return self._record(res, index_before, meta, st, frame)
        t0 = time.perf_counter()
        step = self.skill.procedure.step(st.step_id)
        spec = self.skill.registry.get_by_id(st.verification_spec_id)
        if (st.check_input == "window") != isinstance(frame, (list, tuple)):
            raise ValueError("이 Step은 " + ("frame 묶음(frames)이 필요하다" if st.check_input == "window" else "사진 1장이 필요하다"))
        sample = ImageSample(f"{self.session_id}:{st.step_id}:{int(self.clock() * 1000)}", st.step_id, frame, "")
        lock = self.service.engine_lock if self.service else threading.Lock()
        base["capability"] = st.capability
        ui_state = None
        if not lock.acquire(timeout=CHECK_DEADLINE_S * 0.75):     # 다른 check가 GPU를 쓰는 중 → 오래 기다리지 않는다 (deadline)
            res = {**base, "status": "UNKNOWN", "result": "UNKNOWN", "reason": "AI 확인이 밀려 있습니다.",
                   "verifier_type": spec.verifier_type, "evidence": {"rule": "engine_busy"}, "error": None}
            ui_state = "CHECK_BUSY"
        else:
            try:
                try:                                       # GPU 모델 1벌: check는 직렬, navigation은 막지 않는다
                    r = self.check_service.request_check(self.skill.procedure.procedure_id, step, sample,
                                                         spec_id=st.verification_spec_id)
                finally:
                    lock.release()
                if r is None:
                    raise RuntimeError("router가 이 Step을 실행하지 않았다 (trigger 불일치)")
                status = RESULT_OF_LABEL.get(r.label)
                if status is None:
                    raise ValueError(f"알 수 없는 verifier label: {r.label!r}")
                reason = user_reason(r.evidence, spec)
                ev_public = public_evidence(r.evidence)
                if spec.verifier_type == "temporal_roi":          # window 하나 → 세션 누적(TemporalGate)으로 최종 판단
                    from .verifiers.temporal_roi import TemporalGate
                    with self.lock:
                        gate = self.temporal_gates.setdefault(st.step_id, TemporalGate(
                            bool(spec.temporal.get("require_active_first", True)),
                            int(spec.temporal.get("still_windows_required", 2))))
                        label, rule = gate.update(r.evidence.get("window_state"))
                        snap = gate.snapshot()
                    status = RESULT_OF_LABEL[label]
                    reason = TEMPORAL_REASON.get(rule, reason)
                    ev_public.update(window_state=r.evidence.get("window_state"), temporal_rule=rule, temporal=snap,
                                     max_shift_px=r.evidence.get("max_shift_px"))
                    if status != "COMPLETE" and rule in ("temporal_active", "temporal_confirming", "temporal_not_started"):
                        ui_state = "TEMPORAL_WAIT"
                guidance = build_guidance(spec, r.evidence, status, debug=bool(meta.get("debug")))
                if guidance is not None:
                    guidance["message"] = compose_message(guidance, (st.visual_target or {}).get("name"))
                res = {**base, "status": status, "result": status, "reason": reason,
                       "verifier_type": r.verifier_type, "evidence": ev_public, "error": None, "guidance": guidance}
            except Exception as exc:  # verifier 장애가 앱을 멈추지 않는다. COMPLETE fallback 없음
                name = type(exc).__name__
                res = {**base, "status": "CHECK_ERROR", "result": None,
                       "reason": ERROR_REASON.get(name, "상태 확인 중 오류가 발생했습니다."),
                       "verifier_type": spec.verifier_type, "evidence": None, "error": f"{name}: {exc}"[:300]}
        self._apply_selfcal(res, st, frame, selfcal_state, claim=meta.get("trigger_reason") == "user_claim")
        self._confirm(res, selfcal_state, claim=meta.get("trigger_reason") == "user_claim")
        res["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        res["within_deadline"] = res["latency_ms"] <= CHECK_DEADLINE_S * 1000
        if ui_state is None and st.capability == AI_ASSIST and res["status"] in ("INCOMPLETE", "UNKNOWN"):
            ui_state = "NOT_CONFIRMED"          # 범용 AI는 '다르다'고 단정하지 않는다
        res["ui"] = {"state": ui_state or res["status"], **UI[ui_state or res["status"]]}
        out = self._record(res, index_before, meta, st, None if isinstance(frame, (list, tuple)) else frame)
        if isinstance(frame, (bytes, bytearray)):
            with self.lock:
                self.last_frame, self.last_frame_at = frame, self.clock()
                if (self.neg_saved_for != st.step_id and self.clock() - self.entered_at <= 3.0
                        and out.get("status") != "COMPLETE"):
                    self.neg_saved_for = st.step_id
                    self._collect("neg", frame)
        return out

    def set_baseline(self, frame):
        """튜토리얼 '해볼게요': 수행자가 대상을 비춘 작업 전 화면을 이 Step의 자기 보정 기준으로 등록한다 (E27)."""
        with self.lock:
            st, state = self.current_step, self._selfcal
        sc = getattr(self.service, "selfcal", None) if self.service is not None else None
        ok, reason = False, None
        if sc is None:
            reason = "selfcal_off"
        elif st.capability not in (AI_ASSIST, ASSISTED_MANUAL) or not st.reference_image:
            reason = "not_ai_assist_step"
        else:
            try:
                ok = sc.set_baseline(state, st, frame)
                reason = None if ok else "no_reference"
                if ok:                                   # E30: 작업 위치 영역 이중 확인용으로 작업 전 화면·영역을 같이 둔다
                    box_u = self._region_box(st, frame)
                    if box_u is not None:
                        state.update(u_frame=frame, u_box=box_u)
            except Exception as exc:  # noqa: BLE001 — 기준 등록 실패는 기존 자동 수집으로 돌아갈 뿐
                reason = f"{type(exc).__name__}: {exc}"[:120]
        if self.service is not None:
            self.service.log({"type": "baseline", "session_id": self.session_id, "step_id": st.step_id, "ok": ok,
                              "reason": reason}, frame=frame, check_id=f"{self.session_id}-{st.step_id}-baseline")
        return {"step_id": st.step_id, "baseline": ok, "reason": reason}

    def _object_hint(self, st):
        """물체 단위 찾기(E31)용: 대상 영어 이름 + 같은 이름의 대상이 확인된 이 Skill의 모든 Step 참고 장면(모습 모음)."""
        name = (st.visual_target or {}).get("name_en")
        if not name:
            return None
        bank = []
        for o in self.skill.steps:
            t = o.target or {}
            if (o.visual_target or {}).get("name_en") == name and t.get("source") == "REFERENCE_MATCH"                     and t.get("status") == "confirmed" and t.get("box") and t.get("image"):
                bank.append((AI_ROOT / t["image"], t["box"]))
        return {"name": name, "bank": bank}

    def _assist(self, res, st, frame, state, *, claim):
        """직접 확인 Step의 AI 참고 의견 (E32). 판정은 사람이 한다 — AI는 '완료 장면과 비슷해 보여요'만 알려 준다.
        (자기 보정을 직접 확인 Step의 통과에 쓰면 '안 했는데 통과' 7/40 → 통과에는 쓰지 않는다)"""
        sc = getattr(self.service, "selfcal", None) if self.service is not None else None
        if (sc is None or st.capability != ASSISTED_MANUAL or not st.reference_image or not isinstance(frame, (bytes, bytearray))):
            return
        t0 = time.perf_counter()
        try:
            ok, det = sc.update(state, st, frame, claim=claim)
        except Exception as exc:  # noqa: BLE001
            return res.update(assist={"similar": None, "error": f"{type(exc).__name__}"})
        res["assist"] = {"similar": bool(ok), "rule": det.get("rule"),
                         "message": "AI가 보기에 전수자 완료 장면과 비슷해요. 맞으면 [다 했어요]를 눌러 주세요." if ok else None}
        res["evidence"] = {"selfcal": det, "rule": "assist_only"}
        res["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        if claim:
            self._hint(res, det)

    @staticmethod
    def _hint(res, det):
        """잘못된 행동 안내 (E32). E27b 원시값: '작업 전과 거의 같음'(변화 ≤ 0.02)은 완료 직후 0/152·동작 중 0/216에서
        울리지 않고 '아직 안 함' 13/108을 잡는다 → [다 했어요]에서만 'NO_CHANGE'. ('완료에서 멀어짐'은 완료 직후 10~18%에서 울려 제외)"""
        ch = (det or {}).get("change_from_start")
        if res.get("status") != "COMPLETE" and ch is not None and ch <= 0.02 and (det or {}).get("baseline"):
            res["hint"] = {"code": "NO_CHANGE", "message": "작업 전 화면과 거의 같아요. 전수자 시연을 다시 보고 해 볼까요?"}

    def _confirm(self, res, state, *, claim):
        """통과 확정 (E32, 서버가 정한다 — 웹·모바일 앱이 같은 규칙을 쓴다). res["confirmed"]만 보면 된다.
        - 자동 확인(stream): 최근 3회(6초 안)에 COMPLETE ≥ 2, 나머지는 '1순위는 완료'(complete_low_*)일 때만.
          (휴대폰 테스트: 버즈 s03에서 완료·확신부족·완료로 연속 2회를 못 채워 놓침)
        - [다 했어요](claim): COMPLETE이면 확정. '1순위는 완료'이고 최근 5초 안에 자동 확인 COMPLETE가 있었으면 확정으로 올린다."""
        now = self.clock()
        rule = (res.get("evidence") or {}).get("rule") or ""
        top_complete = res.get("status") == "COMPLETE" or rule.startswith("complete_low")
        hist = state.setdefault("hist", [])
        if claim:
            recent = any(h["status"] == "COMPLETE" and not h["claim"] and now - h["t"] <= 5.0 for h in hist)
            if res.get("status") != "COMPLETE" and top_complete and recent:
                res.update(status="COMPLETE", result="COMPLETE", reason="방금 AI가 완료로 본 상태와 같습니다.")
                res.setdefault("evidence", {})["rule"] = "claim_with_recent_complete"
            res["confirmed"] = res.get("status") == "COMPLETE"
            self._hint(res, (res.get("evidence") or {}).get("selfcal"))
        else:
            hist.append({"t": now, "status": res.get("status"), "top_complete": top_complete, "claim": False})
            last = [h for h in hist if not h["claim"] and now - h["t"] <= 6.0][-3:]
            res["confirmed"] = (res.get("status") == "COMPLETE" and sum(h["status"] == "COMPLETE" for h in last) >= 2
                                and all(h["top_complete"] for h in last))
        del hist[:-10]

    def _region_box(self, st, frame):
        """확인된 작업 위치 영역을 이 화면에서 찾는다 (없으면 None). frame: bytes 또는 이미지 경로."""
        matcher = getattr(self.service, "target_matcher", None) if self.service is not None else None
        t = getattr(st, "target", None) or {}
        if matcher is None or t.get("source") != "REFERENCE_MATCH" or t.get("status") != "confirmed" or not t.get("box"):
            return None
        src = frame if isinstance(frame, (bytes, bytearray)) else Path(frame).read_bytes()
        lock = self.service.engine_lock if self.service is not None and hasattr(self.service, "engine_lock") else threading.Lock()
        with lock:
            box, _ = matcher.locate(AI_ROOT / t["image"], t["box"], src, obj=self._object_hint(st))
        return box

    def _apply_selfcal(self, res, st, frame, state, *, claim=False):
        """E25: AI_ASSIST Step에서 세션 자기 보정 참고 장면 판정을 d1과 OR로. COMPLETE를 추가할 뿐 (연속 2회·수행자 확인은 그대로)."""
        sc = getattr(self.service, "selfcal", None) if self.service is not None else None
        ev = res.get("evidence") or {}
        if (sc is None or st.capability != AI_ASSIST or not isinstance(frame, (bytes, bytearray))
                or res.get("status") not in ("COMPLETE", "INCOMPLETE", "UNKNOWN") or ev.get("rule") == "engine_busy"):
            return
        try:
            ok, det = sc.update(state, st, frame, claim=claim)
        except Exception as exc:  # noqa: BLE001 — 보조 판정 장애는 d1 결과를 그대로 둔다
            ok, det = False, {"rule": "selfcal_error", "error": f"{type(exc).__name__}: {exc}"[:160]}
        if ok and claim and state.get("u_box") is not None and st.reference_before:
            try:                                          # E30: 작업 위치가 완료 반대쪽으로 바뀌었으면 거부
                box_f = self._region_box(st, frame)
                box_b = self._region_box(st, st.reference_before)
                if box_f is not None:
                    rd = sc.region_delta(st, st.target["box"], box_b or st.target["box"], state["u_frame"], state["u_box"], frame, box_f)
                    det["region_delta"] = round(rd, 4)
                    if rd <= REGION_VETO:
                        ok, det["rule"] = False, "selfcal_region_not_changed"
            except Exception as exc:  # noqa: BLE001 — 이중 확인 실패는 전체 화면 판정을 그대로 둔다
                det["region_error"] = f"{type(exc).__name__}: {exc}"[:120]
        ev["selfcal"] = det
        res["evidence"] = ev
        if ok and res["status"] != "COMPLETE":
            res.update(status="COMPLETE", result="COMPLETE", reason="전수자 완료 장면과 같은 상태로 보입니다.")
            ev["rule"] = det["rule"]

    def _record(self, res, index_before, meta, st, frame):
        with self.lock:
            if self.current_step_index != index_before:   # 분석 중 사용자가 Step을 옮김 → 결과 폐기 (자동 이동 아님)
                self._log_check(meta, st, res, stale="server_step_changed")
                raise StaleStepError(f"분석 중 Step이 {st.step_id}에서 {self.current_step.step_id}로 바뀌었다")
            res["checked_at"] = self.clock()
            self.last_check_result, self.last_check_timestamp = res, res["checked_at"]
            self.view_version += 1
            res["view_version"] = self.view_version
            self._log_check(meta, st, res, stale=None, frame=frame)
            return res

    def _log_check(self, meta, st, res, *, stale, frame=None):
        if self.service is None:
            return
        res = res or {}
        g = res.get("guidance") or {}
        self.service.log({
            "type": "check", "session_id": self.session_id, "step_id": st.step_id, "check_id": res.get("check_id"),
            "check_mode": meta.get("check_mode", "MANUAL_TRIGGER"), "scene_version": meta.get("scene_version"),
            "trigger_reason": meta.get("trigger_reason", "button"), "check_seq": meta.get("check_seq"),
            "result": res.get("status"), "latency_ms": res.get("latency_ms"), "verifier_type": res.get("verifier_type"),
            "rule": (res.get("evidence") or {}).get("rule"), "guidance_kind": g.get("kind"), "guidance_hint": g.get("hint"),
            "correction": g.get("correction"), "server_stale": stale, "error": res.get("error"),
            "material_scene_version": meta.get("material_scene_version"), "motion_class": meta.get("motion_class"),
            "frame_age_ms": meta.get("frame_age_ms"), "capture_ms": meta.get("capture_ms"), "best_frame": meta.get("best_frame"),
            # 2026-11-15 휴대폰 테스트: rule만 남아 원인을 알 수 없었다 → d1 선택·확률과 자기 보정 수치를 함께 남긴다
            "choice": (res.get("evidence") or {}).get("choice"),
            "choice_probability": (res.get("evidence") or {}).get("choice_probability"),
            "selfcal": (res.get("evidence") or {}).get("selfcal")},
            frame=frame if (res and stale is None) else None, check_id=res.get("check_id"))


class ExperimentLog:
    """실험 로그 (JSONL). save_frames=True일 때만 분석한 check frame을 저장한다 (일반 세션은 저장 안 함)."""

    def __init__(self, directory, *, save_frames=False):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "events.jsonl"
        self.save_frames = save_frames
        self._lock = threading.Lock()

    def write(self, rec, *, frame=None, check_id=None):
        if self.save_frames and frame is not None and check_id:
            fdir = self.dir / "frames"
            fdir.mkdir(exist_ok=True)
            data = frame if isinstance(frame, (bytes, bytearray)) else Path(frame).read_bytes()
            (fdir / f"{check_id}.jpg").write_bytes(data)
            rec = {**rec, "frame_file": f"frames/{check_id}.jpg"}
        with self._lock, open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


class PerformerService:
    """여러 세션이 같은 StepCheckService(모델 1회 로드)를 공유한다."""

    def __init__(self, skills, check_service, *, experiment_log=None, clock=time.time, example_store=None, selfcal=None,
                 target_matcher=None):
        self.skills, self.check_service = dict(skills), check_service
        self.selfcal = selfcal                 # E25 SelfCalibratedReference (None = d1 단독)
        self.target_matcher = target_matcher   # E26 ReferenceRegionMatcher (None = REFERENCE_MATCH 영역 표시 안 함)
        self.example_store = example_store     # HITL 예시 수집 (기본 None = 수집 안 함, 동의 필요)
        self.sessions = {}
        self._ids = itertools.count(1)
        self.engine_lock = threading.Lock()
        self.experiment_log, self.clock = experiment_log, clock
        self.check_log = []          # 최근 기록 (메모리, selftest·디버그용)

    def log(self, rec, *, frame=None, check_id=None):
        rec = {"ts": round(self.clock(), 3), **rec}
        self.check_log.append(rec)
        del self.check_log[:-500]
        if self.experiment_log is not None:
            self.experiment_log.write(rec, frame=frame, check_id=check_id)

    def record_events(self, sid, events):
        """client 이벤트 (check_outcome: APPLIED/STALE, user_action, trial 라벨 …). AI 판정을 바꾸지 않는다."""
        sess = self.session(sid)
        if isinstance(events, dict):
            events = [events]
        n = 0
        for e in events or []:
            if not isinstance(e, dict) or e.get("type") not in EVENT_TYPES:
                raise ValueError(f"알 수 없는 event type: {e!r}"[:200])
            clean = {k: v for k, v in e.items() if isinstance(v, (str, int, float, bool, type(None), list, dict))}
            self.log({**clean, "type": e["type"], "session_id": sess.session_id,
                      "step_id": e.get("step_id") or sess.current_step.step_id})
            n += 1
        return {"recorded": n}

    def list_skills(self):
        return [s.summary() for s in self.skills.values()]

    def get_skill(self, skill_id):
        if skill_id not in self.skills:
            raise KeyError(f"skill 없음: {skill_id}")
        return self.skills[skill_id]

    def start_session(self, skill_id):
        sid = f"s{next(self._ids)}"
        self.sessions[sid] = PerformerSession(sid, self.get_skill(skill_id), self.check_service, service=self)
        return self.sessions[sid]

    def session(self, sid):
        if sid not in self.sessions:
            raise KeyError(f"session 없음: {sid}")
        return self.sessions[sid]


def build_real_check_service(registry, *, d1_url=None, d1_timeout_s=1.8, detector_dir=None, detector=None, second_opinion=None):
    """실제 엔진: Grounding DINO(로컬) + d1 choice model(llama-server). verifier는 mock하지 않는다.
    d1 timeout 1.8 s: v2는 10 s였다 → 수행자 판정 2초 요구사항과 모순 (설계 리뷰의 'deadline 강제'를 실제 경로에 적용)."""
    from .d1_verifier import D1ServerClient
    from .gdino_detector import GroundingDinoDetector
    from .verifiers.choice_models import D1ChoiceModel
    from .verifiers.router import StepCheckService
    from .verifiers.spatial_relation import _load_image
    det = detector or GroundingDinoDetector(detector_dir or AI_ROOT / "models/grounding-dino-tiny",
                                            candidate_threshold=0.2, text_threshold=0.2)
    client = D1ServerClient(d1_url, timeout_s=d1_timeout_s) if d1_url else D1ServerClient(timeout_s=d1_timeout_s)
    return StepCheckService(registry, det, image_loader=_frame_loader(_load_image),
                            choice_models={"d1": D1ChoiceModel(client)}, second_opinion=second_opinion)
