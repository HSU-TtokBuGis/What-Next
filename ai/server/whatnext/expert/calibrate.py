"""전수자 영상 self-calibration — Step별 검증을 '전수자가 실제로 보여준 장면'으로 보정하고, 통과하지 못하면 자동 확인을 끈다.

v2는 dev 사진을 사람이 찍고 라벨을 붙여 Step마다 정책을 정했다 (complete_min_prob = max(0.5, 음성 최대 p + 0.05)).
여기서는 같은 규칙을 **전수자 영상의 시간 구조**로 자동화한다. 라벨을 사람이 붙이지 않는다:

  양성(완료)   : 이 Step 관찰이 끝난 뒤 ~ 다음 Step 시작 전, 손이 없는 frame      (결과 상태가 남아 있는 구간)
  음성(미완료) : 이 Step 시작 전 frame (이전 상태)  +  Step 진행 중 손이 대상에 있는 frame (in_progress)

산출물 (Step별)
  1. choice policy  : complete_min_prob = max(0.5, ceil_0.05(음성 최대 p) + 0.05). 0.95 초과 또는 양성 통과율 < 0.5 → REJECT
  2. focus area     : 양성 frame에서 대상(target_en)을 검출 → 장비(equipment_en) box 기준 상대 좌표로 crop 영역 (v2 s04 방식 자동화)
  3. spatial zone   : 위치 Step이면 대상-장비 상대 기하(dx, dtop, wr) 범위 → v2 spatial_relation spec (말하지 않은 기준을 행동에서 학습)
                      음성 frame이 inner zone에 들어가면 REJECT
모든 판단 근거(frame 시각, p, 거리)를 report로 남긴다. 사람은 검토 화면에서 결과만 확인한다.
"""

import io
import math

from ..verifiers import bbox

SPATIAL_MARGIN = {"dx": (0.10, 0.25), "dtop": (0.10, 0.25), "wr": (0.10, 0.25)}   # v2 s01 frozen spec의 inner/outer 여유 그대로
FOCUS_PAD = 0.6            # 대상 box 크기의 60%씩 주변 포함 (손·주변 상태가 보이게)


def frange(a, b, step):
    out, t = [], a
    while t <= b + 1e-6:
        out.append(round(t, 2))
        t += step
    return out


def sample_times(proc, step, duration, *, step_s=0.5, max_pos=8, max_neg=8):
    """반환 {"pos": [t], "neg_before": [t], "neg_progress": [t]} (손 필터 전)."""
    steps = proc["steps"]
    i = next(k for k, s in enumerate(steps) if s["step_id"] == step["step_id"])
    t0, t1 = step["evidence"]["observation_range"]
    nxt = steps[i + 1]["evidence"]["observation_range"][0] if i + 1 < len(steps) else duration
    prev0 = steps[i - 1]["evidence"]["observation_range"][0] if i > 0 else 0.0
    pos_lo, pos_hi = t1 + 0.3, max(t1 + 0.3, min(nxt + 1.5, t1 + 6.0, duration - 0.2))
    pos = frange(pos_lo, pos_hi, step_s)
    before = frange(max(prev0 + 0.5, t0 - 3.0, 0.0), max(0.0, t0 - 0.2), step_s)
    progress = frange(t0 + 0.3, max(t0 + 0.3, t1 - 0.3), step_s)
    thin = lambda xs, n: xs if len(xs) <= n else [xs[int(k * len(xs) / n)] for k in range(n)]  # noqa: E731
    return {"pos": thin(pos, max_pos * 2), "neg_before": thin(before, max_neg), "neg_progress": thin(progress, max_neg)}


def collect_frames(frame_fn, times, hand_fn=None):
    """시각 목록 → [(t, jpeg, n_hands)]. 양성은 손 없는 것만, 진행 중 음성은 손 있는 것만 쓴다 (호출자가 거른다)."""
    out = []
    for t in times:
        try:
            img = frame_fn(t)
        except Exception:
            continue
        out.append((t, img, hand_fn(img) if hand_fn else 0))
    return out


def choice_policy(pos_p, neg_p, *, floor=0.5, step=0.05, reject_above=0.95, min_coverage=0.5):
    """v2 s04 정책 규칙의 자동판. 반환 (ok, threshold, report)."""
    neg_max = max(neg_p) if neg_p else 0.0
    thr = max(floor, math.ceil(neg_max / step) * step + step)
    thr = round(min(thr, 1.0), 3)
    cov = (sum(p >= thr for p in pos_p) / len(pos_p)) if pos_p else 0.0
    rep = {"n_pos": len(pos_p), "n_neg": len(neg_p), "neg_max_p": round(neg_max, 4), "threshold": thr,
           "expert_pos_coverage": round(cov, 3), "pos_p": [round(p, 3) for p in pos_p], "neg_p": [round(p, 3) for p in neg_p]}
    if len(pos_p) < 2 or len(neg_p) < 2:
        return False, thr, {**rep, "reason": "보정 frame 부족"}
    if thr > reject_above:
        return False, thr, {**rep, "reason": f"음성 frame도 높은 확률로 완료로 봄 (max {neg_max:.2f}) → 구분 불가"}
    if cov < min_coverage:
        return False, thr, {**rep, "reason": f"임계값 {thr}에서 전수자 완료 장면 통과율 {cov:.2f} < {min_coverage}"}
    return True, thr, {**rep, "reason": "ok"}


def _best(dets, label, min_score):
    c = [d for d in dets if d.label == label and d.score >= min_score]
    return max(c, key=lambda d: d.score) if c else None


def _open(jpeg, max_edge=1024):
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(jpeg))).convert("RGB")
    im.thumbnail((max_edge, max_edge))
    return im


def locate_pairs(detector, frames, target, reference, *, min_ref=0.3, min_tgt=0.3):
    """frame마다 (reference box, target box, 이미지 크기). 둘 다 있을 때만."""
    out = []
    for t, jpeg, _h in frames:
        im = _open(jpeg)
        dets, _ = detector.detect(im, [reference, target])
        r, g = _best(dets, reference, min_ref), _best(dets, target, min_tgt)
        out.append({"t": t, "ref": r.box if r else None, "tgt": g.box if g else None, "size": im.size,
                    "tgt_candidates": [d.box for d in dets if d.label == target and d.score >= 0.25]})
    return out


def focus_area_from(pairs, *, pad=FOCUS_PAD, min_frames=2):
    """양성 frame의 대상 box들 → reference 기준 Focus Area (roi 규약: x는 ref 왼쪽 변, y는 ref 아랫변 원점, 단위 ref 폭)."""
    rel = []
    for p in pairs:
        if p["ref"] and p["tgt"]:
            rw = bbox.width(p["ref"])
            x0, y0, x1, y1 = p["tgt"]
            w, h = x1 - x0, y1 - y0
            rel.append(((x0 - pad * w - p["ref"][0]) / rw, (y0 - pad * h - p["ref"][3]) / rw,
                        (x1 + pad * w - p["ref"][0]) / rw, (y1 + pad * h - p["ref"][3]) / rw))
    if len(rel) < min_frames:
        return None
    med = lambda k: sorted(r[k] for r in rel)[len(rel) // 2]  # noqa: E731
    return {"x": [round(med(0), 3), round(med(2), 3)], "y": [round(med(1), 3), round(med(3), 3)], "n_frames": len(rel)}


def spatial_zone_from(pos_pairs, neg_pairs, *, margins=SPATIAL_MARGIN, min_frames=3):
    """위치 Step: 양성 frame의 대상-장비 상대 기하 범위 → zone. 음성 frame이 inner zone 안에 있으면 실패."""
    feats = [bbox.relative_features(p["tgt"], p["ref"]) for p in pos_pairs if p["ref"] and p["tgt"]]
    if len(feats) < min_frames:
        return False, None, {"reason": f"대상·장비가 함께 검출된 완료 frame {len(feats)}개 (< {min_frames})"}
    rng = {k: [min(f[k] for f in feats), max(f[k] for f in feats)] for k in margins}
    inner = {k: [rng[k][0] - margins[k][0], rng[k][1] + margins[k][0]] for k in margins}
    outer = {k: [rng[k][0] - margins[k][1], rng[k][1] + margins[k][1]] for k in margins}
    inside = lambda f: all(inner[k][0] <= f[k] <= inner[k][1] for k in inner)  # noqa: E731
    bad = []
    for p in neg_pairs:
        if p["ref"]:
            for tb in p["tgt_candidates"]:
                if inside(bbox.relative_features(tb, p["ref"])):
                    bad.append(p["t"])
                    break
    rep = {"n_pos_frames": len(feats), "complete_feature_range": {k: [round(v, 4) for v in r] for k, r in rng.items()},
           "neg_frames_in_zone": bad}
    if bad:
        return False, None, {**rep, "reason": f"시작 전/진행 중 frame {len(bad)}개가 완료 zone 안 → 구분 불가"}
    r4 = lambda d: {k: [round(v, 4) for v in r] for k, r in d.items()}  # noqa: E731
    return True, {"complete_feature_range": r4(rng), "zone_inner": r4(inner), "zone_outer": r4(outer)}, {**rep, "reason": "ok"}
