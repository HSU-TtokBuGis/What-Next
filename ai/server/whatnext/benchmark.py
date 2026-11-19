"""Benchmark schema + metrics. 같은 dataset으로 verifier / 설정(ablation)을 비교한다.

세 종류의 평가:
1) evidence 평가 (이미지 Ground Truth, 예: static_spatial_v1):
   이미지 1장 → evidence verifier 1회 → evidence label을 GT와 **그대로** 비교.
   runtime state로 변환하지 않는다. evidence → state 변환은 StepTracker의 책임이다.
2) sample 평가 (state 라벨 timeline 예시): 관찰 1개 → verifier 1회 → state 정확도 + latency + reliability
   (deadline으로 자르지 않는다. 늦은 정답 = accuracy PASS + realtime FAIL. V1 원칙 유지)
3) episode 평가: 프레임 시퀀스를 PerformerSession에 재생 → 완료 감지 지연 / 오완료 / 누락 / 오개입
"""

import concurrent.futures as cf
import json
import math
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import SCHEMA_VERSION
from .observation import Frame, Observation
from .policy import CORRECTION
from .verification import StepState

REALTIME_TARGET_MS, REALTIME_MAX_MS = 1000, 2000


@dataclass(frozen=True)
class AblationConfig:
    name: str
    criteria_mode: str = "criteria"          # instruction_only | criteria | criteria+reference
    observation_mode: str = "single_frame"   # single_frame | recent_window
    verifier_kind: str = "general"           # general | specialized
    confirmations: int = 2                   # 1 | 2
    path: str = "fast"                       # fast | deep


@dataclass(frozen=True)
class Sample:
    sample_id: str
    step_id: str
    frames: tuple            # ({"t": 6.8, "ref": "..."}, ...) — 1개면 single frame, 여러 개면 window
    ground_truth: str        # StepState 값
    mistake_id: str | None = None
    condition: tuple = ()    # normal / occluded / dark / ...
    label_source: str = ""


@dataclass(frozen=True)
class Episode:
    episode_id: str
    step_id: str
    frames: tuple                    # ({"t": ..., "ref": ...}, ...) 시간순
    gt_complete_t: float | None      # 실제 완료 시각 (없으면 완료되지 않는 episode)
    gt_mistake_intervals: tuple = () # ((t0, t1, mistake_id), ...) 실제 실수 구간
    tolerance_s: float = 0.5
    label_source: str = ""


@dataclass
class Record:
    sample_id: str
    verifier: str
    ground_truth: str
    predicted: str | None
    latency_ms: float
    error: str | None = None
    timeout: bool = False


@dataclass
class EpisodeOutcome:
    episode_id: str
    gt_complete_t: float | None
    detected_complete_t: float | None
    false_mistake_interventions: int
    interventions: list = field(default_factory=list)


def _frames(spec):
    return tuple(Frame(t=f["t"], ref=f.get("ref")) for f in spec)


def run_samples(verifier, procedure, samples):
    records = []
    for s in samples:
        frames = _frames(s.frames)
        obs = Observation(s.step_id, "frame" if len(frames) == 1 else "window", frames)
        start = time.perf_counter()
        try:
            v = verifier.verify(procedure.step(s.step_id), obs)
            pred, err, to = v.state.value, None, False
        except TimeoutError as exc:
            pred, err, to = None, f"timeout: {exc}", True
        except Exception as exc:
            pred, err, to = None, f"{type(exc).__name__}: {exc}", False
        records.append(Record(s.sample_id, verifier.name, s.ground_truth, pred,
                              round((time.perf_counter() - start) * 1000, 1), err, to))
    return records


def run_episode(session_factory, episode: Episode) -> EpisodeOutcome:
    """session_factory(step_id) -> 해당 Step에 위치한 PerformerSession."""
    session = session_factory(episode.step_id)
    try:
        detected, interventions, false_mistakes = None, [], 0
        for f in _frames(episode.frames):
            fb = session.on_frame(f)
            if session.state is StepState.COMPLETE and detected is None:
                detected = f.t
            if fb is not None:
                interventions.append({"t": fb.t, "kind": fb.kind, "mistake_id": fb.mistake_id})
                if fb.kind == CORRECTION and not any(t0 <= fb.t <= t1 and mid == fb.mistake_id
                                                     for t0, t1, mid in episode.gt_mistake_intervals):
                    false_mistakes += 1
        return EpisodeOutcome(episode.episode_id, episode.gt_complete_t, detected, false_mistakes, interventions)
    finally:
        session.close()


def _pct(values, p):
    if not values:
        return None
    s = sorted(values)
    return s[max(0, math.ceil(p / 100 * len(s)) - 1)]  # nearest-rank


def _ratio(n, d):
    return round(n / d, 4) if d else None


def sample_metrics(records):
    evaluated = [r for r in records if r.predicted is not None]

    def pr(label):
        tp = sum(r.predicted == label and r.ground_truth == label for r in evaluated)
        return {"precision": _ratio(tp, sum(r.predicted == label for r in evaluated)),
                "recall": _ratio(tp, sum(r.ground_truth == label for r in evaluated))}

    gt_unc = [r for r in evaluated if r.ground_truth == "UNCERTAIN"]
    lat = [r.latency_ms for r in evaluated]
    return {
        "accuracy": {
            "n_evaluated": len(evaluated),
            "state_accuracy": _ratio(sum(r.predicted == r.ground_truth for r in evaluated), len(evaluated)),
            "completion": pr("COMPLETE"),
            "mistake": pr("MISTAKE"),
            "uncertain_rate": _ratio(sum(r.predicted == "UNCERTAIN" for r in evaluated), len(evaluated)),
            "uncertain_handling": _ratio(sum(r.predicted == "UNCERTAIN" for r in gt_unc), len(gt_unc)),
        },
        "latency_ms": {
            "mean": round(sum(lat) / len(lat), 1) if lat else None,
            "p50": _pct(lat, 50), "p90": _pct(lat, 90), "max": max(lat) if lat else None,
            "within_1s": _ratio(sum(x <= REALTIME_TARGET_MS for x in lat), len(lat)),
            "within_2s": _ratio(sum(x <= REALTIME_MAX_MS for x in lat), len(lat)),
        },
        "reliability": {
            "n_total": len(records),
            "timeouts": sum(r.timeout for r in records),
            "failures": sum(r.error is not None for r in records),
            "availability": _ratio(len(evaluated), len(records)),
        },
    }


def temporal_metrics(outcomes, tolerance_s=0.5):
    delays, false_c, missed = [], 0, 0
    for o in outcomes:
        if o.gt_complete_t is None:
            false_c += o.detected_complete_t is not None
        elif o.detected_complete_t is None:
            missed += 1
        elif o.detected_complete_t < o.gt_complete_t - tolerance_s:
            false_c += 1  # 실제 완료 전에 완료라고 함
        else:
            delays.append(round(o.detected_complete_t - o.gt_complete_t, 3))
    return {
        "n_episodes": len(outcomes),
        "completion_delay_s": {"mean": round(sum(delays) / len(delays), 3) if delays else None,
                               "p50": _pct(delays, 50), "max": max(delays) if delays else None},
        "false_completion": false_c,
        "missed_completion": missed,
        "false_mistake_intervention": sum(o.false_mistake_interventions for o in outcomes),
    }


REPORT_KEYS = ("schema_version", "config", "verifier", "dataset", "metrics", "records")


def build_report(config: AblationConfig, verifier_name, dataset_id, records, outcomes=()):
    metrics = sample_metrics(records)
    if outcomes:
        metrics["temporal"] = temporal_metrics(outcomes)
    return {"schema_version": f"{SCHEMA_VERSION}.benchmark/1", "config": asdict(config), "verifier": verifier_name,
            "dataset": dataset_id, "metrics": metrics, "records": [asdict(r) for r in records],
            "episodes": [asdict(o) for o in outcomes]}


def _expand(frames):
    """프레임 목록 또는 {"video", "t_start", "t_end", "fps"} 범위 표기 → 프레임 dict 목록."""
    if isinstance(frames, list):
        return tuple(frames)
    n = int(round((frames["t_end"] - frames["t_start"]) * frames["fps"]))
    return tuple({"t": round(frames["t_start"] + i / frames["fps"], 3),
                  "ref": f"{frames['video']}#t={frames['t_start'] + i / frames['fps']:.2f}"} for i in range(n + 1))


def load_dataset(d):
    """benchmark dataset JSON(dict) → (samples, episodes). label_* 같은 메타 필드는 무시한다."""
    def pick(cls, x):
        return {k: v for k, v in x.items() if k in cls.__dataclass_fields__}

    samples = [Sample(**{**pick(Sample, s), "frames": _expand(s["frames"]),
                         "condition": tuple(s.get("condition", ()))}) for s in d.get("samples", ())]
    episodes = [Episode(**{**pick(Episode, e), "frames": _expand(e["frames"]),
                           "gt_mistake_intervals": tuple(tuple(x) for x in e.get("gt_mistake_intervals", ()))})
                for e in d.get("episodes", ())]
    return samples, episodes


# =====================================================================================
# Evidence-level image benchmark
# =====================================================================================

EVIDENCE_LABELS = ("COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "TARGET_NOT_VISIBLE", "AMBIGUOUS", "MISTAKE_EVIDENCE",
                   "UNKNOWN")
# UNKNOWN: verifier 판단 보류 (detector 실패·저신뢰·경계). GT label로는 쓰지 않는다 (static_spatial schema 불변).
ABSTAIN_LABELS = ("TARGET_NOT_VISIBLE", "AMBIGUOUS", "UNKNOWN")
COMPLETE = "COMPLETE_EVIDENCE"


class VerifierUnavailable(Exception):
    """verifier가 응답할 수 없음 (모델 미로드, 서비스 불가 등). error와 구분해 센다."""


@dataclass(frozen=True)
class EvidenceResult:
    label: str                   # EVIDENCE_LABELS
    evidence: str = ""
    mistake_id: str | None = None


class EvidenceVerifier:
    """이미지 1장의 evidence를 판단한다. assess(step, sample) -> EvidenceResult. runtime state를 반환하지 않는다."""
    name = "base"

    def assess(self, step, sample) -> EvidenceResult:
        raise NotImplementedError


@dataclass(frozen=True)
class ImageSample:
    sample_id: str
    step_id: str
    image: Path
    ground_truth: str
    mistake_id: str | None = None
    condition: str = ""
    robustness_tags: tuple = ()
    human_verified: bool = False


def load_image_dataset(path, *, check_images=True, human_verified_only=False):
    """static_spatial 형식 dataset.json → (samples, meta). review_required 샘플(ground_truth=null)은 제외한다."""
    path = Path(path)
    d = json.loads(path.read_text(encoding="utf-8"))
    samples, skipped = [], []
    for s in d["samples"]:
        if s.get("review_required") or s["ground_truth"] is None:
            skipped.append(s["sample_id"])
            continue
        if s["ground_truth"] not in EVIDENCE_LABELS:
            raise ValueError(f"{s['sample_id']}: evidence label이 아님: {s['ground_truth']}")
        if human_verified_only and not s.get("human_verified"):
            continue
        img = path.parent / s["image"]
        if check_images and not img.is_file():
            raise FileNotFoundError(img)
        samples.append(ImageSample(s["sample_id"], s["step_id"], img, s["ground_truth"], s.get("mistake_id"),
                                   s.get("condition", ""), tuple(s.get("robustness_tags", ())),
                                   bool(s.get("human_verified"))))
    meta = {"dataset_id": d.get("dataset_id"), "skipped_review": skipped,
            "human_verified": sum(s.human_verified for s in samples), "n_samples": len(samples)}
    return samples, meta


@dataclass
class EvidenceRecord:
    sample_id: str
    step_id: str
    verifier: str
    ground_truth: str
    predicted: str | None          # 응답이 없으면 None
    latency_ms: float
    status: str = "ok"             # ok | timeout | error | unavailable
    error: str | None = None
    gt_mistake_id: str | None = None
    pred_mistake_id: str | None = None

    @property
    def correct(self):
        if self.predicted != self.ground_truth:
            return False
        return self.predicted != "MISTAKE_EVIDENCE" or self.pred_mistake_id == self.gt_mistake_id


def run_evidence_benchmark(verifier, procedure, samples, *, timeout_s=None, clock=time.perf_counter):
    """샘플마다 assess 1회, 재시도 없음. timeout_s를 주면 그 시간을 넘긴 호출은 timeout으로 기록한다
    (기본 None: 자르지 않고 실제 latency를 잰다). clock은 테스트용 주입."""
    pool = cf.ThreadPoolExecutor(max_workers=1) if timeout_s else None
    records = []
    try:
        for s in samples:
            step = procedure.step(s.step_id)
            start = clock()
            pred = pmid = err = None
            status = "ok"
            try:
                r = (pool.submit(verifier.assess, step, s).result(timeout=timeout_s) if pool
                     else verifier.assess(step, s))
                if not isinstance(r, EvidenceResult) or r.label not in EVIDENCE_LABELS:
                    raise ValueError(f"invalid evidence label: {getattr(r, 'label', r)!r}")
                pred, pmid = r.label, r.mistake_id
            except (cf.TimeoutError, TimeoutError) as exc:
                status, err = "timeout", f"timeout: {exc}"
            except VerifierUnavailable as exc:
                status, err = "unavailable", str(exc)
            except Exception as exc:
                status, err = "error", f"{type(exc).__name__}: {exc}"
            records.append(EvidenceRecord(s.sample_id, s.step_id, verifier.name, s.ground_truth, pred,
                                          round((clock() - start) * 1000, 1), status, err, s.mistake_id, pmid))
    finally:
        if pool:
            pool.shutdown(wait=False, cancel_futures=True)
    return records


def _f1(p, r):
    if p is None or r is None:
        return None
    return round(2 * p * r / (p + r), 4) if p + r else 0.0


def evidence_metrics(records):
    """Evidence label을 GT와 그대로 비교한다 (runtime state 변환 없음). 정의:

    - accuracy: 응답한 샘플(status=ok) 중 정답 비율. unsupported label 예측은 오답.
      MISTAKE_EVIDENCE는 mistake_id까지 같아야 정답.
    - supported class: GT support > 0인 label. precision/recall/F1/support를 계산하고 macro 평균에 넣는다.
    - unsupported class: GT support = 0. predicted_count만 보고 precision/recall/F1은 None(N/A), macro에서 제외.
    - false_complete: GT != COMPLETE_EVIDENCE 인데 pred == COMPLETE_EVIDENCE. rate 분모 = 응답한 non-COMPLETE GT 수.
    - abstention: pred ∈ {TARGET_NOT_VISIBLE, AMBIGUOUS}. rate 분모 = 응답 수.
    - confusion_matrix[gt][pred]: 응답한 샘플만, 행·열 모두 EVIDENCE_LABELS 전체 (support 0 label도 열로 보임).
    - latency: 응답한 샘플만. timeout/error/unavailable은 reliability에서 센다.
    - effective_accuracy: correct / total_samples. timeout/error/unavailable은 정답으로 세지 않는다 (분모에는 포함).
    - correct_within_1s / 2s: 정답이면서 latency ≤ 1000 / 2000 ms인 수. rate 분모 = total_samples.
      (accuracy는 응답 기준 conditional accuracy, availability는 응답률로 그대로 유지)
    """
    answered = [r for r in records if r.status == "ok"]
    gt_support = Counter(r.ground_truth for r in records)
    supported = [lb for lb in EVIDENCE_LABELS if gt_support[lb] > 0]
    per_class = {}
    for label in EVIDENCE_LABELS:
        n_pred = sum(r.predicted == label for r in answered)
        if label not in supported:
            per_class[label] = {"supported": False, "support": 0, "predicted_count": n_pred,
                                "precision": None, "recall": None, "f1": None}
            continue
        tp = sum(r.correct and r.ground_truth == label for r in answered)
        support = sum(r.ground_truth == label for r in answered)
        p = _ratio(tp, n_pred) if n_pred else (0.0 if support else None)
        rc = _ratio(tp, support)
        per_class[label] = {"supported": True, "support": support, "predicted_count": n_pred,
                            "precision": p, "recall": rc, "f1": _f1(p, rc)}

    def macro(key):
        vals = [per_class[lb][key] for lb in supported if per_class[lb][key] is not None]
        return round(sum(vals) / len(vals), 4) if vals else None

    non_complete = [r for r in answered if r.ground_truth != COMPLETE]
    false_complete = sum(r.predicted == COMPLETE for r in non_complete)
    abstain = sum(r.predicted in ABSTAIN_LABELS for r in answered)
    by_step = {}
    for step in sorted({r.step_id for r in records}):
        rs = [r for r in answered if r.step_id == step]
        by_step[step] = {"n": len(rs), "correct": sum(r.correct for r in rs),
                         "accuracy": _ratio(sum(r.correct for r in rs), len(rs))}
    lat = [r.latency_ms for r in answered]
    n1, n2 = sum(x <= REALTIME_TARGET_MS for x in lat), sum(x <= REALTIME_MAX_MS for x in lat)
    status = Counter(r.status for r in records)
    correct = [r for r in answered if r.correct]
    c1 = sum(r.latency_ms <= REALTIME_TARGET_MS for r in correct)
    c2 = sum(r.latency_ms <= REALTIME_MAX_MS for r in correct)
    return {
        "total_samples": len(records),
        "answered": len(answered),
        "accuracy": _ratio(len(correct), len(answered)),            # conditional (응답 기준)
        "effective_accuracy": _ratio(len(correct), len(records)),   # 실패 = 오답
        "correct_within_1s_count": c1, "correct_within_1s_rate": _ratio(c1, len(records)),
        "correct_within_2s_count": c2, "correct_within_2s_rate": _ratio(c2, len(records)),
        "supported_classes": supported,
        "per_class": per_class,
        "macro": {"precision": macro("precision"), "recall": macro("recall"), "f1": macro("f1")},
        "false_complete_count": false_complete,
        "false_complete_rate": _ratio(false_complete, len(non_complete)),
        "abstention_count": abstain,
        "abstention_rate": _ratio(abstain, len(answered)),
        "prediction_distribution": {lb: sum(r.predicted == lb for r in answered) for lb in EVIDENCE_LABELS},
        "step_accuracy": by_step,
        "confusion_matrix": {g: {p: sum(r.ground_truth == g and r.predicted == p for r in answered)
                                 for p in EVIDENCE_LABELS} for g in EVIDENCE_LABELS},
        "latency_ms": {
            "n": len(lat),
            "mean": round(sum(lat) / len(lat), 1) if lat else None,
            "p50": _pct(lat, 50), "p90": _pct(lat, 90), "max": max(lat) if lat else None,
            "within_1s_count": n1, "within_1s_rate": _ratio(n1, len(lat)),
            "within_2s_count": n2, "within_2s_rate": _ratio(n2, len(lat)),
        },
        "reliability": {
            "timeout": status["timeout"], "error": status["error"], "unavailable": status["unavailable"],
            "availability": _ratio(len(answered), len(records)),
        },
    }


EVIDENCE_REPORT_KEYS = ("schema_version", "config", "verifier", "dataset", "ground_truth", "metrics", "records")


def build_evidence_report(config: AblationConfig, verifier_name, dataset_meta, records):
    n_verified, n = dataset_meta.get("human_verified", 0), dataset_meta.get("n_samples")
    return {
        "schema_version": f"{SCHEMA_VERSION}.evidence_benchmark/1",
        "config": asdict(config), "verifier": verifier_name, "dataset": dataset_meta.get("dataset_id"),
        "ground_truth": {"n_samples": n, "human_verified": n_verified,
                         "warning": None if n_verified == n else "일부 Ground Truth가 사람 검수 전이다 (human_verified=false)"},
        "metrics": evidence_metrics(records),
        "records": [asdict(r) for r in records],
    }
