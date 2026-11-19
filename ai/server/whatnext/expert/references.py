"""Stage D — 전수자 참고 장면 자동 선택.

v2에서는 Procedure의 complete 시각에 손이 대상을 잡고 있어 12개 중 7개를 사람이 다른 시각으로 바꿨다
(skill.reference_frames.overridden_from_procedure). 여기서는 그 규칙을 코드로 만든다:
  후보 = [관찰 끝 − 0.5 s, min(관찰 끝 + 3 s, 다음 Step 시작)] 0.25 s 간격
  점수 = 손 없음(MediaPipe) 우선 → 화면 변화 적음(activity) → 관찰 끝에 가까움
'before' 장면 = Step 시작 직전 (같은 규칙, 시작 − 1.5 s ~ 시작).
"""

from pathlib import Path


def choose_times(t_lo, t_hi, step=0.25):
    out, t = [], t_lo
    while t <= t_hi + 1e-6:
        out.append(round(t, 2))
        t += step
    return out


class ReferencePicker:
    def __init__(self, frame_fn, *, hand_fn=None, activity=None):
        """frame_fn(t) → JPEG bytes. hand_fn(jpeg) → 손 개수 (None이면 손 검사 생략). activity: [(t, diff)]."""
        self.frame_fn, self.hand_fn, self.activity = frame_fn, hand_fn, activity or []

    def _act(self, t):
        if not self.activity:
            return 0.0
        return min(self.activity, key=lambda a: abs(a[0] - t))[1]

    def pick(self, t_lo, t_hi, anchor, *, max_candidates=13):
        cands = choose_times(max(0.0, t_lo), max(t_lo, t_hi))
        if len(cands) > max_candidates:                          # 균등하게 줄인다
            k = len(cands) / max_candidates
            cands = [cands[int(i * k)] for i in range(max_candidates)]
        best = None
        for t in cands:
            img = self.frame_fn(t)
            hands = self.hand_fn(img) if self.hand_fn else 0
            score = (hands > 0, round(self._act(t), 3), abs(t - anchor))
            if best is None or score < best[0]:
                best = (score, t, img, hands)
        (_, act, _), t, img, hands = best
        return {"t": t, "image": img, "hands": hands, "activity": act, "candidates": len(cands)}


def mediapipe_hand_counter(model_path):
    """MediaPipe Hand Landmarker로 JPEG 안 손 개수. 모델이 없으면 None (손 검사 생략)."""
    if not Path(model_path).is_file():
        return None
    import io

    from PIL import Image

    from ..mediapipe_hands import HandLandmarkActorProvider
    prov = HandLandmarkActorProvider(model_path, min_detection_confidence=0.4)

    def count(jpeg):
        img = Image.open(io.BytesIO(jpeg)).convert("RGB")
        actors, _ms = prov.observe(img, ["hand"])          # observe → (actors, latency_ms)
        return len(actors)
    return count


def pick_step_references(proc, observations, picker, duration):
    """Step마다 complete(+before) 참고 장면. 반환 {step_id: {"complete": {...}, "before": {...}}}."""
    by_id = {o["id"]: o for o in observations}
    steps = proc["steps"]
    out = {}
    for i, s in enumerate(steps):
        obs = [by_id[k] for k in s["evidence"].get("observation_ids", []) if k in by_id]
        t0, t1 = s["evidence"]["observation_range"]
        nxt = steps[i + 1]["evidence"]["observation_range"][0] if i + 1 < len(steps) else duration
        if s["verification"]["temporal_type"] == "wait":   # 대기 Step의 완료 = 구간 끝 직후 (변화가 멈춘 뒤)
            lo, hi = t1, min(t1 + 3.0, max(nxt, t1 + 0.5), duration - 0.1)
        else:
            lo, hi = max(t0, t1 - 0.5), min(t1 + 3.0, max(nxt + 1.0, t1), duration - 0.1)
        comp = picker.pick(lo, hi, anchor=t1)
        before = picker.pick(max(0.0, t0 - 1.5), max(0.0, t0 - 0.05), anchor=max(0.0, t0 - 0.5), max_candidates=5)
        out[s["step_id"]] = {"complete": comp, "before": before, "observations": [o["id"] for o in obs]}
    return out
