"""시간 상태 신호 처리 (순수 numpy) — 손에 든 카메라의 recent window에서 ROI 신호를 뽑는다.

  shifts = estimate_shifts(grays)                 # 각 frame의 frame0 대비 전역 translation (phase correlation, subpixel)
  crops  = stabilized_crops(grays, roi, shifts)   # 손떨림 보정한 ROI crop 목록
  blink_features(crops)  → 깜빡임(밝기 반복) / 계속 켜짐 / 꺼짐 판단용 특징
  motion_features(crops) → ROI 안 움직임 에너지 (액체 흐름, 회전 등) 판단용 특징

왜 phase correlation인가
- v2 HANDHELD_AUTO는 브라우저에서 brute-force translation 탐색(±14 px)을 썼다. 서버의 window 판정은 frame 수가 적고(≈12장)
  이동 폭이 더 클 수 있어 FFT 기반 전역 이동 추정이 더 빠르고 범위가 넓다 (Cigla et al., CVPRW 2024: edge 실시간 stabilization).
- 회전·scale은 보정하지 않는다. 남은 residual이 크면 LARGE_CAMERA_MOVE로 보고 판정하지 않는다(UNKNOWN).
"""

import numpy as np


def to_gray(img, max_edge=480):
    """PIL.Image → float32 grayscale (0–255), 긴 변 max_edge."""
    im = img.convert("L")
    im.thumbnail((max_edge, max_edge))
    return np.asarray(im, dtype=np.float32)


def _hann(h, w):
    return np.outer(np.hanning(h), np.hanning(w)).astype(np.float32)


def phase_shift(a, b, win=None):
    """b가 a에 비해 (dx, dy)만큼 이동했다. 반환 (dx, dy, peak) — peak가 낮으면 추정 신뢰가 낮다."""
    h, w = a.shape
    win = _hann(h, w) if win is None else win
    fa = np.fft.fft2((a - a.mean()) * win)
    fb = np.fft.fft2((b - b.mean()) * win)
    r = fb * np.conj(fa)
    r /= np.abs(r) + 1e-9
    c = np.fft.ifft2(r).real
    iy, ix = np.unravel_index(np.argmax(c), c.shape)
    peak = float(c[iy, ix])

    def sub(cm, c0, cp):                       # parabolic subpixel
        d = cm - 2 * c0 + cp
        return 0.0 if abs(d) < 1e-12 else 0.5 * (cm - cp) / d
    dy = iy + sub(c[(iy - 1) % h, ix], c[iy, ix], c[(iy + 1) % h, ix])
    dx = ix + sub(c[iy, (ix - 1) % w], c[iy, ix], c[iy, (ix + 1) % w])
    if dy > h / 2:
        dy -= h
    if dx > w / 2:
        dx -= w
    return float(dx), float(dy), peak


def estimate_shifts(grays):
    """frame0 기준 누적 이동. 인접 frame끼리 추정해 누적한다 (큰 이동에도 겹침 유지)."""
    if not grays:
        return []
    win = _hann(*grays[0].shape)
    out, cx, cy = [(0.0, 0.0, 1.0)], 0.0, 0.0
    for prev, cur in zip(grays, grays[1:]):
        if cur.shape != prev.shape:
            raise ValueError("window 안 frame 크기가 다르다 (회전?)")
        dx, dy, pk = phase_shift(prev, cur, win)
        cx, cy = cx + dx, cy + dy
        out.append((cx, cy, pk))
    return out


def stabilized_crops(grays, roi, shifts):
    """roi = (x0, y0, x1, y1) frame0 좌표. 각 frame에서 같은 장면 위치를 자른다. 화면 밖으로 나가면 None."""
    x0, y0, x1, y1 = roi
    out = []
    for g, (dx, dy, _) in zip(grays, shifts):
        a, b = int(round(x0 + dx)), int(round(y0 + dy))
        c, d = a + int(round(x1 - x0)), b + int(round(y1 - y0))
        if a < 0 or b < 0 or c > g.shape[1] or d > g.shape[0] or c - a < 2 or d - b < 2:
            out.append(None)
        else:
            out.append(g[b:d, a:c])
    return out


def indicator_box(crop, dark_pct=12):
    """버튼 영역 crop에서 표시등이 있는 '어두운 compact blob'(LED 창·아이콘 배경)의 box. 없으면 None.

    표시등은 보통 어두운 창 안의 밝은 아이콘/점이다. 버튼 전체 box를 그대로 쓰면 주변 밝은 외장(예: 분홍 원판)이
    p90을 차지해 깜빡임이 묻힌다(E4 1차 실패 원인). 가장 어두운 픽셀들의 연결 성분 중 crop 중심에 가까운 것을 고른다.
    """
    h, w = crop.shape
    thr = np.percentile(crop, dark_pct)
    mask = crop <= thr
    seen = np.zeros_like(mask)
    best, best_score = None, -1e9
    for y0 in range(0, h, 2):
        for x0 in range(0, w, 2):
            if not mask[y0, x0] or seen[y0, x0]:
                continue
            stack, pts = [(y0, x0)], []
            seen[y0, x0] = True
            while stack:
                y, x = stack.pop()
                pts.append((y, x))
                for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
            if len(pts) < max(6, 0.002 * h * w):
                continue
            ys, xs = np.array(pts).T
            bh, bw = ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
            fill = len(pts) / (bh * bw)
            if fill < 0.35 or max(bh, bw) > 0.7 * max(h, w):           # 길쭉한 테두리/그림자 제외
                continue
            cy, cx = (ys.min() + ys.max()) / 2, (xs.min() + xs.max()) / 2
            score = len(pts) ** 0.5 - 2.0 * np.hypot((cy - h / 2) / h, (cx - w / 2) / w) * max(h, w) ** 0.5
            if score > best_score:
                best, best_score = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1), score
    return best


def _ellipse(c):
    h, w = c.shape
    yy, xx = np.mgrid[0:h, 0:w]
    return ((yy - (h - 1) / 2) / (h / 2)) ** 2 + ((xx - (w - 1) / 2) / (w / 2)) ** 2 <= 0.8


def blink_features(crops, ts=None, ellipse=True):
    """ROI의 밝은 부분(p95) 시계열. 깜빡임은 큰 진폭 + 반복 전환, 켜짐 유지는 작은 진폭 + 높은 대비.
    ellipse=True면 box의 내접 타원만 본다 (원형 표시창 바깥 모서리의 밝은 외장 제외)."""
    ok = [c for c in crops if c is not None]
    if len(ok) < 3:
        return None
    vals = [c[_ellipse(c)] if ellipse else c.ravel() for c in ok]
    hi = np.array([np.percentile(v, 95) for v in vals])
    med = np.array([np.percentile(v, 50) for v in vals])
    amp = float(np.percentile(hi, 95) - np.percentile(hi, 5))
    mid = float((hi.max() + hi.min()) / 2)
    band = max(amp * 0.25, 1.0)
    state, transitions = None, 0
    for v in hi:                                # hysteresis 전환 수
        s = "hi" if v > mid + band else ("lo" if v < mid - band else state)
        if state is not None and s != state:
            transitions += 1
        state = s
    return {"n": len(ok), "amplitude": round(amp, 2), "transitions": transitions,
            "contrast": round(float(np.mean(hi - med)), 2), "level": round(float(hi.mean()), 2)}


def flicker_features(crops):
    """손떨림 보정한 ROI의 픽셀별 시간 표준편차. 깜빡이는 표시등은 일부 픽셀만 크게 변한다 → 상위 분위수가 높다.
    표시등의 정확한 위치를 몰라도 버튼 영역만 대략 맞으면 된다 (E4: 아이콘 자동 위치 찾기는 불안정했다)."""
    ok = [c for c in crops if c is not None]
    if len(ok) < 4:
        return None
    h, w = min(c.shape[0] for c in ok), min(c.shape[1] for c in ok)
    stack = np.stack([c[:h, :w] - c[:h, :w].mean() for c in ok])     # 전역 노출 변화 제거
    sd = stack.std(0)
    return {"n": len(ok), "flicker_p99": round(float(np.percentile(sd, 99)), 2),
            "flicker_p90": round(float(np.percentile(sd, 90)), 2), "flicker_med": round(float(np.median(sd)), 2)}


def motion_features(crops):
    """연속 ROI의 평균 |Δ| (전역 밝기 변화 제거). 흐름이 있으면 높고 일정하다."""
    ok = [c for c in crops if c is not None]
    if len(ok) < 3:
        return None
    d = []
    for a, b in zip(ok, ok[1:]):
        h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
        a2, b2 = a[:h, :w], b[:h, :w]
        d.append(float(np.abs((b2 - b2.mean()) - (a2 - a2.mean())).mean()))
    d = np.array(d)
    return {"n": len(ok), "energy": round(float(np.median(d)), 3), "energy_p90": round(float(np.percentile(d, 90)), 3)}


def shake_summary(shifts, size):
    if not shifts:
        return {}
    mags = [np.hypot(dx, dy) for dx, dy, _ in shifts]
    return {"max_shift_frac": round(float(max(mags) / max(size)), 4), "min_peak": round(float(min(p for *_, p in shifts)), 4)}
