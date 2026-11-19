"""Approved Procedure schema + 로더/검증.

Step마다 '무엇을 하라'(instruction)뿐 아니라 '무엇이 보이면 완료/진행 중/실수인가'(criteria)와
'어떻게 확인할 것인가'(verification)를 담는다. 상세: v2 실험 설계 문서(design_review) 부록 B, C.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

VERIFICATION_TYPES = ("static_state", "spatial_relation", "temporal_state",
                      "procedural_action", "iterative_action", "non_visual")
TEMPORAL_TYPES = ("instant", "durative", "wait", "repeated")
SAMPLING_MODES = ("periodic", "window", "event", "none")
REFERENCE_SHOWS = ("before", "in_progress", "complete", "mistake")
MAX_FAST_BUDGET_MS = 2000  # performer 최대 허용 (요구사항: State/Completion Check 최대 2초)
# V1 교훈: 회전 어휘는 방향 hallucination을 부른다. criteria는 화면 기준 결과 상태로 쓴다.
BANNED_CRITERIA_WORDS = ("시계 방향", "반시계")


class ProcedureError(ValueError):
    def __init__(self, problems):
        super().__init__("Procedure 검증 실패:\n- " + "\n- ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class Mistake:
    id: str
    description: str
    correction: str
    severity: str = "critical"  # critical: 음성 개입 / minor: 화면 표시만
    origin: str = "expert"      # expert: 전수자 영상·발화 근거 / proposed: 모델·설계자가 제안, 검토 필요 / manual: 전수자가 승인한 설명서 주의사항


@dataclass(frozen=True)
class Criteria:
    complete: tuple[str, ...]
    in_progress: tuple[str, ...] = ()
    mistakes: tuple[Mistake, ...] = ()

    def mistake(self, mistake_id):
        return next((m for m in self.mistakes if m.id == mistake_id), None)


@dataclass(frozen=True)
class Sampling:
    mode: str
    hz: float | None = None          # 평가 빈도 (periodic / window 공통)
    window_sec: float | None = None  # window 길이
    fps: float | None = None         # window 안 프레임 밀도


@dataclass(frozen=True)
class Verification:
    type: str
    temporal_type: str
    visually_verifiable: bool
    sampling: Sampling
    confirmations_required: int = 2
    timeout_ms: int = 1000
    fast_verifier: str | None = None  # 승격된 Step 전용 checker 이름 (없으면 유형 기본값)
    deep_verifier: str | None = None
    target_count: int | None = None   # iterative_action


@dataclass(frozen=True)
class Reference:
    kind: str     # frame | clip
    video: str    # ai/ 기준 공용 자산 참조
    t: float
    shows: str
    t_end: float | None = None
    note: str | None = None


@dataclass(frozen=True)
class Step:
    step_id: str
    order: int
    instruction: str
    visual_target: dict
    criteria: Criteria
    verification: Verification
    references: tuple[Reference, ...] = ()
    evidence: dict = field(default_factory=dict)
    review: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Procedure:
    procedure_id: str
    version: str
    title: str
    status: str
    source: dict
    steps: tuple[Step, ...]

    def step(self, step_id):
        return next(s for s in self.steps if s.step_id == step_id)


def _step(d):
    c, v = d.get("criteria", {}), d["verification"]
    return Step(
        step_id=d["step_id"], order=d["order"], instruction=d["instruction"],
        visual_target=d.get("visual_target") or {},
        criteria=Criteria(tuple(c.get("complete", ())), tuple(c.get("in_progress", ())),
                          tuple(Mistake(**m) for m in c.get("mistakes", ()))),
        verification=Verification(**{**v, "sampling": Sampling(**v["sampling"])}),
        references=tuple(Reference(**r) for r in d.get("references", ())),
        evidence=d.get("evidence", {}), review=d.get("review", {}),
    )


def validate(proc: Procedure) -> list[str]:
    problems = []
    ids = [s.step_id for s in proc.steps]
    if len(set(ids)) != len(ids):
        problems.append("step_id 중복")
    if [s.order for s in proc.steps] != list(range(1, len(proc.steps) + 1)):
        problems.append("order는 1부터 연속이어야 한다")
    for s in proc.steps:
        v, p = s.verification, f"[{s.step_id}]"
        if v.type not in VERIFICATION_TYPES:
            problems.append(f"{p} verification.type '{v.type}'")
        if v.temporal_type not in TEMPORAL_TYPES:
            problems.append(f"{p} temporal_type '{v.temporal_type}'")
        if v.sampling.mode not in SAMPLING_MODES:
            problems.append(f"{p} sampling.mode '{v.sampling.mode}'")
        if (v.type == "non_visual") == v.visually_verifiable:
            problems.append(f"{p} non_visual ⇔ visually_verifiable=false 이어야 한다")
        if v.type == "non_visual" and v.sampling.mode != "none":
            problems.append(f"{p} non_visual은 sampling.mode=none")
        if v.type in ("temporal_state", "procedural_action") and v.sampling.mode != "window":
            problems.append(f"{p} {v.type}는 recent window 관찰이 필요하다 (sampling.mode=window)")
        if v.sampling.mode == "window" and not (v.sampling.window_sec and v.sampling.fps and v.sampling.hz):
            problems.append(f"{p} window sampling은 window_sec, fps, hz 필요")
        if v.sampling.mode == "periodic" and not v.sampling.hz:
            problems.append(f"{p} periodic sampling은 hz 필요")
        if v.type == "iterative_action" and not v.target_count:
            problems.append(f"{p} iterative_action은 target_count 필요")
        if not 0 < v.timeout_ms <= MAX_FAST_BUDGET_MS:
            problems.append(f"{p} timeout_ms는 1~{MAX_FAST_BUDGET_MS}")
        if v.confirmations_required < 1:
            problems.append(f"{p} confirmations_required >= 1")
        if v.visually_verifiable and not s.criteria.complete:
            problems.append(f"{p} 시각 검증 Step은 complete criteria가 1개 이상 필요")
        for text in s.criteria.complete + s.criteria.in_progress:
            for w in BANNED_CRITERIA_WORDS:
                if w in text:
                    problems.append(f"{p} criteria에 회전 어휘 '{w}' 금지 (화면 기준 결과 상태로): {text}")
        mids = [m.id for m in s.criteria.mistakes]
        if len(set(mids)) != len(mids):
            problems.append(f"{p} mistake id 중복")
        for m in s.criteria.mistakes:
            if m.severity not in ("critical", "minor") or m.origin not in ("expert", "proposed", "manual"):
                problems.append(f"{p} mistake {m.id}: severity/origin 값")
        for r in s.references:
            if r.kind not in ("frame", "clip") or r.shows not in REFERENCE_SHOWS:
                problems.append(f"{p} reference kind/shows 값")
            if r.kind == "clip" and (r.t_end is None or r.t_end <= r.t):
                problems.append(f"{p} clip reference는 t_end > t")
    return problems


def load_procedure(path) -> Procedure:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    proc = Procedure(procedure_id=d["procedure_id"], version=d["version"], title=d["title"],
                     status=d["status"], source=d.get("source", {}),
                     steps=tuple(_step(s) for s in d["steps"]))
    problems = validate(proc)
    if problems:
        raise ProcedureError(problems)
    return proc
