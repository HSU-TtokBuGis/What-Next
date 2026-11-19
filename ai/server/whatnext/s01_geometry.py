"""s01(컵을 추출구 아래에 놓기) Detector + Geometry Fast Verifier.

판정 질문: "머신 기준 Target Zone 안에 컵이 있는가".
- 좌표는 머신 bbox 기준으로 정규화한다 (카메라 이동·거리 변화에 강하게, absolute pixel 사용 안 함):
    dx   = (cup_cx - machine_cx) / machine_w          # 머신 중심선 대비 좌우
    dtop = (cup_y0 - machine_y1) / machine_w          # 머신 본체 아랫변 대비 컵 윗변 (헤드가 열려도 아랫변은 유지)
    wr   = cup_w / machine_w                          # 크기 비 (원근·거리 sanity)
  컵 아랫변은 프레임 밖으로 잘리는 경우가 많아 쓰지 않는다.
- Target Zone / threshold는 전수자 영상 dev set(s01_expert_v1)에서만 정한다 (S01Reference JSON).
- 출력: COMPLETE_EVIDENCE / INCOMPLETE_EVIDENCE / UNKNOWN. 불확실하면 COMPLETE로 보내지 않는다.
    machine 미검출·저신뢰                         → UNKNOWN
    inner zone 안에 확신 cup(score ≥ cup_complete)  → COMPLETE
    zone 근처(outer)에 cup 후보(score ≥ cup_candidate) → UNKNOWN (경계 / 저신뢰)
    그 외 (컵 없음, 또는 모든 cup이 outer zone 밖)  → INCOMPLETE
- 한계: 위치만 본다. 손으로 컵을 잡고 놓는 중(action_in_progress)은 구분하지 못한다 (Hand Interaction 미구현).
표준 라이브러리만 쓴다. detector와 이미지 로딩은 주입한다.
"""

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from .benchmark import EvidenceResult, EvidenceVerifier

COMPLETE, INCOMPLETE, UNKNOWN = "COMPLETE_EVIDENCE", "INCOMPLETE_EVIDENCE", "UNKNOWN"
MACHINE, CUP = "coffee machine", "cup"
FEATURES = ("dx", "dtop", "wr")


@dataclass(frozen=True)
class S01Reference:
    """전수자 영상 dev set에서 정한 Target Zone과 confidence threshold."""
    zone_inner: dict          # {"dx": [lo, hi], "dtop": [lo, hi], "wr": [lo, hi]}
    zone_outer: dict
    machine_min_score: float
    cup_complete_score: float
    cup_candidate_score: float
    version: str = ""
    source: str = ""

    @classmethod
    def load(cls, path):
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})


def best(dets, label):
    xs = [d for d in dets if d.label == label]
    return max(xs, key=lambda d: d.score) if xs else None


def features(machine_box, cup_box):
    mx0, my0, mx1, my1 = machine_box
    cx0, cy0, cx1, cy1 = cup_box
    mw = max(mx1 - mx0, 1e-6)
    return {"dx": round(((cx0 + cx1) / 2 - (mx0 + mx1) / 2) / mw, 4),
            "dtop": round((cy0 - my1) / mw, 4),
            "wr": round((cx1 - cx0) / mw, 4)}


def in_zone(f, zone):
    return all(zone[k][0] <= f[k] <= zone[k][1] for k in FEATURES)


def decide(dets, ref: S01Reference):
    """detections → (label, evidence dict). 규칙만, 모델 없음."""
    machine = best(dets, MACHINE)
    ev = {"machine": None, "cups": [], "rule": None, "reason": None}
    if machine is None or machine.score < ref.machine_min_score:
        ev.update(machine=asdict(machine) if machine else None, rule="machine_not_confident",
                  reason="머신 미검출 또는 저신뢰 → 기준 좌표계를 만들 수 없음")
        return UNKNOWN, ev
    ev["machine"] = asdict(machine)
    cups = [d for d in dets if d.label == CUP and d.score >= ref.cup_candidate_score]
    scored = []
    for c in sorted(cups, key=lambda d: -d.score):
        f = features(machine.box, c.box)
        scored.append({**asdict(c), "features": f, "in_inner": in_zone(f, ref.zone_inner),
                       "in_outer": in_zone(f, ref.zone_outer)})
    ev["cups"] = scored
    hit = [c for c in scored if c["in_inner"] and c["score"] >= ref.cup_complete_score]
    if hit:
        ev.update(rule="cup_in_target_zone", selected=hit[0],
                  reason=f"Target Zone 안에 cup (score {hit[0]['score']:.2f})")
        return COMPLETE, ev
    near = [c for c in scored if c["in_outer"]]
    if near:
        ev.update(rule="cup_near_zone_or_low_confidence", selected=near[0],
                  reason="zone 경계 또는 낮은 confidence의 cup 후보 → 판단 보류")
        return UNKNOWN, ev
    if scored:
        ev.update(rule="cup_outside_zone", reason="검출된 cup이 모두 Target Zone 밖")
    else:
        ev.update(rule="no_cup", reason=f"cup 후보 없음 (score ≥ {ref.cup_candidate_score})")
    return INCOMPLETE, ev


def load_image(path, max_edge=1024):
    """EXIF 회전 적용 + 긴 변 max_edge (Pillow 지연 import)."""
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((max_edge, max_edge))
        return im.copy()


class S01CupPlacementVerifier(EvidenceVerifier):
    """assess(step, sample) → EvidenceResult(COMPLETE_EVIDENCE | INCOMPLETE_EVIDENCE | UNKNOWN).

    detector: .detect(image) -> (detections, latency_ms). s01 전용이다 (다른 Step에는 쓰지 않는다).
    """

    def __init__(self, detector, reference: S01Reference, *, name="s01-gdino-geometry", max_edge=1024,
                 image_loader=load_image):
        self.detector, self.ref, self.name, self.max_edge, self.image_loader = detector, reference, name, max_edge, image_loader
        self.last = None

    def assess(self, step, sample):
        if step.step_id != "s01":
            raise ValueError(f"S01CupPlacementVerifier는 s01 전용이다: {step.step_id}")
        t0 = time.perf_counter()
        img = self.image_loader(sample.image, self.max_edge)
        t1 = time.perf_counter()
        dets, det_ms = self.detector.detect(img)
        label, ev = decide(dets, self.ref)
        ev.update(image_size=list(img.size), detections=[asdict(d) for d in dets],
                  latency_ms={"image_prep": round((t1 - t0) * 1000, 1), "detector": det_ms,
                              "total_in_verifier": round((time.perf_counter() - t0) * 1000, 1)},
                  reference_version=self.ref.version)
        self.last = ev
        return EvidenceResult(label, evidence=json.dumps(ev, ensure_ascii=False))
