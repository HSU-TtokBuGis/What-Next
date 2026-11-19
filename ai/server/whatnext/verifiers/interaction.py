"""ObjectInteractionGate — actor(예: 손)와 target object 사이 상호작용 evidence를 계산하는 범용 safety gate.

safety contract(safety.py)를 따른다: 판정을 더 안전한 방향으로만 바꾼다. COMPLETE를 만들지 않는다.
  base INCOMPLETE                  → 그대로 (평가하지 않음)
  base COMPLETE 후보:
    strong interaction evidence    → on_strong    (기본 INCOMPLETE_EVIDENCE)
    ambiguous interaction evidence → on_ambiguous (기본 UNKNOWN)
    interaction evidence 없음       → COMPLETE 유지
  base UNKNOWN:
    on_unknown_strong 미설정(기본)  → 그대로 (평가하지 않음; 기존 동작)
    on_unknown_strong = INCOMPLETE  → strong이면 INCOMPLETE, 그 외(ambiguous·none) UNKNOWN 유지
                                       (target 후보 box가 있을 때만 평가)

interaction 판정 (thresholds, 전부 spec에서 받음):
  actor 후보 = label == actor 이고 score ≥ actor_candidate_score
  relation   = actor 중심이 target box를 (expand_x · 폭, expand_y · 높이)만큼 확장한 영역 안에 있음
  strong     = relation 이고 actor score ≥ actor_strong_score
  ambiguous  = relation 이고 actor_candidate_score ≤ score < actor_strong_score
한계: actor detector가 놓친 actor는 '상호작용 없음'으로 보인다 (detector recall에 의존).
"""

from . import bbox
from .safety import COMPLETE, INCOMPLETE, UNKNOWN, check_transition


class ObjectInteractionGate:
    type = "object_interaction"

    def __init__(self, gate_spec):
        self.spec = gate_spec
        self.id = gate_spec.get("id", self.type)
        self.actor, self.target = gate_spec["actor"], gate_spec["target"]
        self.detection_group = gate_spec.get("detection_group")  # None = base 검출 결과를 같이 씀 (shared query)
        t = gate_spec.get("thresholds", {})
        self.candidate = float(t["actor_candidate_score"])
        self.strong = float(t["actor_strong_score"])
        self.expand_x, self.expand_y = float(t.get("expand_x", 0.0)), float(t.get("expand_y", 0.0))
        self.on_strong = gate_spec.get("on_strong", INCOMPLETE)
        self.on_ambiguous = gate_spec.get("on_ambiguous", UNKNOWN)
        self.on_unknown_strong = gate_spec.get("on_unknown_strong")  # None | INCOMPLETE_EVIDENCE
        self.actor_source = gate_spec.get("actor_source")            # None | ActorProvider 이름 (verifier가 주입)
        # keypoint actor용 규칙 (provider가 keypoints를 줄 때만 사용). 없으면 box 중심 규칙.
        k = gate_spec.get("keypoint_rule")
        self.kp = None if not k else {"contact_idx": tuple(k["contact_keypoints"]), "palm_idx": tuple(k.get("palm_keypoints", ())),
                                      "min_strong": int(k["min_contact_strong"]), "min_ambiguous": int(k["min_contact_ambiguous"])}

    def needs_evaluation(self, label, target_box):
        """이 label에서 gate가 결과를 바꿀 수 있는가 (조건부 actor 검출에 사용)."""
        if target_box is None:
            return False
        if label == COMPLETE:
            return True
        return label == UNKNOWN and self.on_unknown_strong is not None

    def evaluate(self, detections, target_box):
        """→ (result, evidence). result: 'strong' | 'ambiguous' | 'none'."""
        actors = sorted((d for d in detections if d.label == self.actor and d.score >= self.candidate),
                        key=lambda d: -d.score)
        rows = []
        for a in actors:
            f = bbox.interaction_features(a.box, target_box, expand_x=self.expand_x, expand_y=self.expand_y)
            kps = getattr(a, "keypoints", None)
            if kps and self.kp:
                kf = bbox.keypoint_features(kps, target_box, contact_idx=self.kp["contact_idx"], palm_idx=self.kp["palm_idx"],
                                            expand_x=self.expand_x, expand_y=self.expand_y)
                f["keypoints"] = kf
                n = kf["n_contact_in_expanded_target"]
                level = "strong" if n >= self.kp["min_strong"] and a.score >= self.strong else \
                    "ambiguous" if n >= self.kp["min_ambiguous"] else "none"
            else:
                rel = f["actor_center_in_expanded_target"]
                level = "strong" if rel and a.score >= self.strong else "ambiguous" if rel else "none"
            rows.append({"label": a.label, "score": round(a.score, 4), "box": list(a.box), "features": f, "level": level,
                         "provider": getattr(a, "provider", "detector")})
        result = "strong" if any(r["level"] == "strong" for r in rows) else \
            "ambiguous" if any(r["level"] == "ambiguous" for r in rows) else "none"
        return result, {"gate": self.type, "gate_id": self.id, "actor": self.actor, "target": self.target,
                        "result": result, "actors_considered": rows, "thresholds": self.spec.get("thresholds", {})}

    def apply(self, base_label, detections, target_box):
        """base 결과에 gate 적용 → (final_label, evidence | None). 항상 safety contract를 지킨다."""
        if not self.needs_evaluation(base_label, target_box):
            return base_label, None
        result, ev = self.evaluate(detections, target_box)
        if base_label == COMPLETE:
            final = self.on_strong if result == "strong" else self.on_ambiguous if result == "ambiguous" else base_label
        else:  # UNKNOWN: strong일 때만 refine, 그 외 UNKNOWN 유지
            final = self.on_unknown_strong if result == "strong" else base_label
        ev["input"], ev["output"] = base_label, final
        ev["action"] = "pass" if final == base_label else ("block" if final == INCOMPLETE else "hold")
        return check_transition(base_label, final, self.id), ev
