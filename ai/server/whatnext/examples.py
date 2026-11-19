"""수행자 확인 장면 누적 (HITL 플라이휠) + Step별 few-shot 승격 검토 — 기본 꺼짐(opt-in, 동의 필요).

근거
- Vuforia Step Check: 작업자의 합격·불합격 판정으로 AI가 계속 학습한다.
- HITL 시각검사 (Rožanec 2023 등): 불확실한 판정은 사람에게, 사람의 확인을 라벨로.
- E14: DINOv2 few-shot은 수행자 시점에서 완료/미완료를 잘 가르지만(AUC s02·s05 1.0) 전수자 영상으로 정한 기준값이
  수행자 시점에 맞지 않는다(FC 21/21). 수행자 확인 사진 8~10장을 더하면 FC 2~6% → 데이터가 쌓여야 켤 수 있다.
- COIN / BCEA (conformal risk control): 보정 음성에서 FC 0이어도 표본이 적으면 상한이 크다 → 상한으로 승격을 판단.

라벨 규칙 (수행자에게 추가 행동을 요구하지 않는다)
  양성(pos): 수행자가 [직접 확인했어요]를 누른 순간의 마지막 frame (10초 이내)
  음성(neg): Step에 들어온 직후 3초 안의 frame, AI가 '완료'라고 하지 않은 것 (아직 작업 전 상태일 가능성이 높다)
승격: 기준값 = 수행자 음성 점수 최댓값 (split conformal: 새 음성의 오판 확률 ≤ 1/(n+1)) → 음성 ≥ 29장이면 ≤ 3.3%,
      양성 LOO 판정률 ≥ 50% → '승격 후보'. (fc_upper = Clopper–Pearson, 수집된 실사용 기록 검증용)
      실제 판정에 켜는 것은 전수자가 결정한다 (이 모듈은 보고만 한다 — shadow).
"""

import json
import math
import threading
import time
from pathlib import Path

MIN_NEG, MAX_FC_BOUND, MIN_COVERAGE = 29, 0.034, 0.5


def fc_upper(fp, n, conf=0.95):
    """Clopper–Pearson 단측 상한. fp=0이면 1 − (1−conf)^(1/n)."""
    if n <= 0:
        return 1.0
    if fp == 0:
        return 1.0 - (1.0 - conf) ** (1.0 / n)
    lo, hi = fp / n, 1.0                                   # 이분 탐색: P(X ≤ fp | p) = 1 − conf
    for _ in range(60):
        mid = (lo + hi) / 2
        cdf = sum(math.comb(n, k) * mid ** k * (1 - mid) ** (n - k) for k in range(fp + 1))
        lo, hi = (mid, hi) if cdf > 1 - conf else (lo, mid)
    return hi


class ExampleStore:
    def __init__(self, root):
        self.root = Path(root)
        self._lock = threading.Lock()

    def _dir(self, skill_id, step_id, label):
        d = self.root / skill_id / step_id / label
        d.mkdir(parents=True, exist_ok=True)
        return d

    def add(self, skill_id, step_id, label, jpeg, meta=None):
        assert label in ("pos", "neg")
        with self._lock:
            d = self._dir(skill_id, step_id, label)
            name = f"{int(time.time() * 1000)}_{len(list(d.glob('*.jpg')))}.jpg"
            (d / name).write_bytes(jpeg)
            with open(self.root / skill_id / "index.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"step_id": step_id, "label": label, "file": f"{step_id}/{label}/{name}", "ts": time.time(),
                                    **(meta or {})}, ensure_ascii=False) + "\n")
        return name

    def files(self, skill_id, step_id, label):
        d = self.root / skill_id / step_id / label
        return sorted(d.glob("*.jpg")) if d.is_dir() else []

    def counts(self, skill_id):
        base = self.root / skill_id
        if not base.is_dir():
            return {}
        return {p.name: {lb: len(self.files(skill_id, p.name, lb)) for lb in ("pos", "neg")} for p in sorted(base.iterdir()) if p.is_dir()}


def promotion_report(pos_emb, neg_emb, *, expert_pos=None, expert_neg=None, expert_cal=None, k=3):
    """수행자 예시(임베딩 행렬)로 LOO 검증. expert_* 는 전수자 영상 참조(있으면 참조에 포함, cal은 기준값 보정만)."""
    import numpy as np

    def topk(M, e):
        if M is None or len(M) == 0:
            return 0.0
        s = np.sort(M @ e)[::-1]
        return float(s[:k].mean())

    P = np.asarray(pos_emb) if len(pos_emb) else np.zeros((0, 1))
    N = np.asarray(neg_emb) if len(neg_emb) else np.zeros((0, 1))
    EP = np.asarray(expert_pos) if expert_pos is not None and len(expert_pos) else None
    EN = np.asarray(expert_neg) if expert_neg is not None and len(expert_neg) else None
    stack = lambda *ms: np.vstack([m for m in ms if m is not None and len(m)]) if any(m is not None and len(m) for m in ms) else None  # noqa: E731
    rep = {"n_pos": int(len(P)), "n_neg": int(len(N))}
    if len(P) < 2 or len(N) < 2:
        return {**rep, "status": "collecting", "why": "예시가 부족함"}
    # 음성 점수(각 음성은 자기 자신을 뺀 참조로 계산) → 기준값 τ = 최댓값 (split conformal:
    # 새 음성이 τ를 넘을 확률 ≤ 1/(n+1). 'LOO 오판 0'은 최댓값 규칙에서 항상 1이 되므로 쓰지 않는다)
    neg_scores = [topk(stack(EP, P), N[i]) - topk(stack(EN, np.delete(N, i, 0)), N[i]) for i in range(len(N))]
    cal = [topk(stack(EP, P), e) - topk(stack(EN, N), e) for e in (expert_cal if expert_cal is not None else [])]
    tau = max(neg_scores + list(cal))
    pos_scores = [topk(stack(EP, np.delete(P, i, 0)), P[i]) - topk(stack(EN, N), P[i]) for i in range(len(P))]
    cov = sum(s > tau for s in pos_scores) / len(P)
    bound = 1.0 / (len(N) + 1)
    ok = len(N) >= MIN_NEG and bound <= MAX_FC_BOUND and cov >= MIN_COVERAGE
    return {**rep, "fc_bound": round(bound, 3), "coverage_loo": round(cov, 3), "tau": round(tau, 4),
            "status": "candidate" if ok else "collecting",
            "why": "승격 후보 — 전수자가 켜면 AI 확인에 쓸 수 있음" if ok else
                   f"음성 {len(N)}/{MIN_NEG}장 (FC 상한 {bound:.3f}), 양성 판정률 {cov:.2f} (필요 {MIN_COVERAGE})"}
