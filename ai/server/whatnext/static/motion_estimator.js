/* What-Next HANDHELD motion — DOM 없는 순수 로직 (브라우저 window.WhatNextMotion / node require 공용).
 *
 *   MotionSample (작은 grayscale buffer)
 *     → MotionEstimator   : 전역 translation 추정(coarse-to-fine brute force) + 보정 후 residual (grid / ROI / anchor)
 *     → MotionClassification : VERY_STABLE | HANDHELD_OK | MANIPULATION | LARGE_CAMERA_MOVE
 *     → AutoCheckPolicy   : performer_ui.js 의 monitor* 상태 기계 (sceneVersion = material_scene_version)
 *
 * 설계 원칙
 *  - 카메라 자체의 작은 이동(손떨림·호흡)은 "화면 전체가 같이 움직임" → translation으로 설명된다 (residual 낮음).
 *  - 작업물·손의 움직임은 "일부 영역만 변함" → translation 보정 후에도 국소 residual이 남는다.
 *  - 회전·scale·큰 이동은 추정하지 않는다 → LARGE_CAMERA_MOVE (overlay 숨김, 재확인).
 *  - 장비·작업 이름 없음. ROI는 guidance/1의 generic region(IMAGE_NORMALIZED)을 받는다.
 *  - Android: ImageAnalysis Y plane을 같은 크기로 축소해 같은 함수를 Kotlin으로 옮긴다.
 *    IMU(gyro/accel)는 estimateCameraMotion() 결과와 결합할 extension point(cameraMotionHint)만 둔다.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.WhatNextMotion = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const MOTION = Object.freeze({
    VERY_STABLE: "VERY_STABLE", HANDHELD_OK: "HANDHELD_OK", MANIPULATION: "MANIPULATION", LARGE_CAMERA_MOVE: "LARGE_CAMERA_MOVE",
  });
  const MATERIAL = new Set([MOTION.MANIPULATION, MOTION.LARGE_CAMERA_MOVE]);

  /* 값은 iPhone calibration 전 잠정값 (synthetic pre-calibration 기준). URL/config로 바꿔 실험한다. */
  const HANDHELD_DEFAULTS = Object.freeze({
    sampleIntervalMs: 250,
    sampleMaxEdge: 192,          // 긴 변 px (portrait 108×192)
    blur: true,                  // 3×3 box blur — subpixel 손떨림 residual 완화
    coarseSearch: 6,             // half-res 탐색 ±px  → full-res 약 ±13px
    largeShiftFrac: 0.05,        // 1 sample(250ms) 사이 전역 이동 > 긴 변의 5% → LARGE_CAMERA_MOVE
    gridCellPx: 24,              // residual grid cell 크기 (sample px)
    cellThreshold: 0.055,        // 보정 후 cell 평균 |Δ| (0..1) — 넘으면 MANIPULATION (ROI 밖은 × outsideRoiFactor)
    anchorCellThreshold: 0.06,   // 안정 시작 frame 대비 보정 후 (cell 최대 − cell median) — 천천히 옮기는 작업
    roiThreshold: 0.04,          // ROI 평균 residual (ROI가 있을 때만)
    outsideRoiFactor: 1.6,       // ROI가 있으면 ROI 밖 cell은 덜 민감하게 (배경 움직임으로 check를 막지 않음)
    widespreadFrac: 0.5,         // residual 높은 cell 비율이 이 이상 + 전역 residual 높음 → translation으로 설명 안 됨
    widespreadResidual: 0.05,
    veryStableRaw: 0.01,         // 보정 없이도 거의 변화 없음
    rebaseShiftFrac: 0.06,       // anchor 대비 누적 이동이 크면 anchor만 갱신 (material 변화 아님)
    anchorMaxAgeMs: 1500,        // 안정 구간 anchor 갱신 주기 — 회전·scale sway 누적(translation으로 설명 안 됨)을 작업으로 오인하지 않게
    materialConfirmSamples: 2,   // MANIPULATION이 연속 N sample이어야 material 변화 (1 sample spike는 그 sample만 gate 닫음)
    handheldStableMs: 600,       // HANDHELD_OK/VERY_STABLE 지속 → check 허용
    minCheckIntervalMs: 1000,
    confirmIntervalMs: 300,      // 첫 COMPLETE 후 같은 material scene 재확인 간격 (실제 2번째 verifier 결과 필요)
    recheckSameSceneMs: 4000,
    completeConfirmationCount: 2,
    frameBufferSize: 3,          // best-frame 후보 (최근 0.5–0.75 s)
    maxFrameAgeMs: 600,
    maxTrackShiftFrac: 0.08,     // overlay translation 보정 허용 최대 이동 (정규화)
  });

  /* ---------------- MotionSample 준비 ---------------- */
  function sampleSize(videoW, videoH, maxEdge) {
    if (!videoW || !videoH) return null;
    const s = maxEdge / Math.max(videoW, videoH);
    return { width: Math.max(8, Math.round(videoW * s)), height: Math.max(8, Math.round(videoH * s)) };
  }

  function boxBlur3(a, w, h) {
    const out = new Uint8Array(a.length);
    for (let y = 0; y < h; y++) {
      const y0 = y > 0 ? y - 1 : 0, y1 = y < h - 1 ? y + 1 : h - 1;
      for (let x = 0; x < w; x++) {
        const x0 = x > 0 ? x - 1 : 0, x1 = x < w - 1 ? x + 1 : w - 1;
        let s = 0, n = 0;
        for (let yy = y0; yy <= y1; yy++) for (let xx = x0; xx <= x1; xx++) { s += a[yy * w + xx]; n++; }
        out[y * w + x] = (s / n + 0.5) | 0;
      }
    }
    return out;
  }

  function halfRes(a, w, h) {
    const hw = w >> 1, hh = h >> 1, out = new Uint8Array(hw * hh);
    for (let y = 0; y < hh; y++) for (let x = 0; x < hw; x++) {
      const i = 2 * y * w + 2 * x;
      out[y * hw + x] = (a[i] + a[i + 1] + a[i + w] + a[i + w + 1] + 2) >> 2;
    }
    return { a: out, w: hw, h: hh };
  }

  function mean(a) { let s = 0; for (let i = 0; i < a.length; i++) s += a[i]; return a.length ? s / a.length : 0; }

  /** 선명도 (blur 낮을수록 큼): 평균 |∇| / 255. Laplacian·OpenCV 없이. */
  function sharpness(a, w, h) {
    let s = 0, n = 0;
    for (let y = 0; y < h - 1; y++) for (let x = 0; x < w - 1; x++) {
      const i = y * w + x; s += Math.abs(a[i + 1] - a[i]) + Math.abs(a[i + w] - a[i]); n++;
    }
    return n ? s / (n * 255) : 0;
  }

  /* ---------------- 전역 translation (cur(x,y) ≈ ref(x-dx, y-dy) + offset) ---------------- */
  function sad(ref, cur, w, h, dx, dy, m, off, stride) {
    let s = 0, n = 0;
    for (let y = m; y < h - m; y += stride) {
      const ry = y - dy, rowC = y * w, rowR = ry * w;
      for (let x = m; x < w - m; x += stride) { s += Math.abs(cur[rowC + x] - ref[rowR + x - dx] - off); n++; }
    }
    return n ? s / (n * 255) : 1;
  }

  /**
   * coarse-to-fine brute-force translation 탐색. center=[cx,cy]는 예상 위치(anchor 비교 시 누적 이동).
   * 반환: dx, dy (정수), sx, sy (parabolic subpixel), residual (보정 후 평균 |Δ|), edge (탐색 경계에 걸림 = 범위 밖 이동)
   */
  function estimateShift(ref, cur, w, h, opts) {
    opts = opts || {};
    const kc = opts.coarseSearch != null ? opts.coarseSearch : HANDHELD_DEFAULTS.coarseSearch;
    const cx = Math.round((opts.center && opts.center[0]) || 0), cy = Math.round((opts.center && opts.center[1]) || 0);
    const off = mean(cur) - mean(ref);
    const R = 2 * kc + 2;                                     // full-res 최대 탐색 반경
    const m = R + Math.max(Math.abs(cx), Math.abs(cy)) + 1;   // 모든 후보가 같은 내부 영역을 비교하도록
    if (w - 2 * m < 8 || h - 2 * m < 8) return { dx: 0, dy: 0, sx: 0, sy: 0, residual: 1, edge: true, offset: off, margin: m };
    // coarse (half-res)
    const A = halfRes(ref, w, h), B = halfRes(cur, w, h), mh = Math.ceil(m / 2);
    let best = Infinity, bx = 0, by = 0;
    const ccx = Math.round(cx / 2), ccy = Math.round(cy / 2);
    for (let dy = ccy - kc; dy <= ccy + kc; dy++) for (let dx = ccx - kc; dx <= ccx + kc; dx++) {
      const r = sad(A.a, B.a, A.w, A.h, dx, dy, mh, off, 1);
      if (r < best - 1e-9 || (Math.abs(r - best) <= 1e-9 && dx * dx + dy * dy < bx * bx + by * by)) { best = r; bx = dx; by = dy; }
    }
    // fine (full-res) ±2 around 2×coarse
    let fb = Infinity, fx = 0, fy = 0;
    const cache = new Map();
    const at = (dx, dy) => { const k = dx * 1000 + dy; if (!cache.has(k)) cache.set(k, sad(ref, cur, w, h, dx, dy, m, off, 1)); return cache.get(k); };
    for (let dy = 2 * by - 2; dy <= 2 * by + 2; dy++) for (let dx = 2 * bx - 2; dx <= 2 * bx + 2; dx++) {
      if (Math.abs(dx - cx) > R || Math.abs(dy - cy) > R) continue;
      const r = at(dx, dy);
      if (r < fb) { fb = r; fx = dx; fy = dy; }
    }
    const para = (l, c, r) => { const d = l - 2 * c + r; return d > 1e-9 ? Math.max(-0.5, Math.min(0.5, (l - r) / (2 * d))) : 0; };
    const sx = fx + (Math.abs(fx + 1 - cx) <= R && Math.abs(fx - 1 - cx) <= R ? para(at(fx - 1, fy), fb, at(fx + 1, fy)) : 0);
    const sy = fy + (Math.abs(fy + 1 - cy) <= R && Math.abs(fy - 1 - cy) <= R ? para(at(fx, fy - 1), fb, at(fx, fy + 1)) : 0);
    const edge = Math.abs(bx - ccx) >= kc || Math.abs(by - ccy) >= kc;
    return { dx: fx, dy: fy, sx, sy, residual: fb, edge, offset: off, margin: m };
  }

  /** 보정(dx,dy,off) 후 residual을 grid cell로. roi(정규화 box)가 있으면 ROI 평균과 cell별 ROI 겹침 표시. */
  function residualGrid(ref, cur, w, h, dx, dy, off, cellPx, roi) {
    // 이 shift에서 겹치는 영역 전체를 본다 (탐색 margin 때문에 화면 가장자리에 사각지대가 생기지 않게)
    const xs = Math.max(0, dx), xe = w + Math.min(0, dx), ys = Math.max(0, dy), ye = h + Math.min(0, dy);
    const gx = Math.max(1, Math.round(w / cellPx)), gy = Math.max(1, Math.round(h / cellPx));
    const sums = new Float64Array(gx * gy), cnt = new Uint32Array(gx * gy), inRoi = new Uint8Array(gx * gy);
    let roiS = 0, roiN = 0, tot = 0, totN = 0;
    const rx0 = roi ? roi.x * w : 0, ry0 = roi ? roi.y * h : 0, rx1 = roi ? (roi.x + roi.width) * w : 0, ry1 = roi ? (roi.y + roi.height) * h : 0;
    for (let y = ys; y < ye; y++) {
      const cyi = Math.min(gy - 1, Math.floor(y * gy / h)), rowC = y * w, rowR = (y - dy) * w;
      for (let x = xs; x < xe; x++) {
        const k = cyi * gx + Math.min(gx - 1, Math.floor(x * gx / w));
        const d = Math.abs(cur[rowC + x] - ref[rowR + x - dx] - off);
        sums[k] += d; cnt[k]++; tot += d; totN++;
        if (roi && x >= rx0 && x < rx1 && y >= ry0 && y < ry1) { roiS += d; roiN++; inRoi[k] = 1; }
      }
    }
    const cells = new Float64Array(gx * gy);
    for (let k = 0; k < cells.length; k++) cells[k] = cnt[k] ? sums[k] / (cnt[k] * 255) : 0;
    const sorted = Array.from(cells).sort((a, b) => a - b);
    return { gx, gy, cells, inRoi, mean: totN ? tot / (totN * 255) : 0, max: sorted[sorted.length - 1] || 0,
             median: sorted[sorted.length >> 1] || 0, roi: roi && roiN ? roiS / (roiN * 255) : null, roiCells: roi ? inRoi.reduce((a, b) => a + b, 0) : 0 };
  }

  /** ROI 가중 cell 최댓값: ROI가 있으면 ROI 밖 cell은 outsideRoiFactor로 나눈다 (배경 움직임에 덜 민감). */
  function effectiveCellMax(g, cfg, hasRoi) {
    let mx = 0;
    for (let k = 0; k < g.cells.length; k++) {
      const v = hasRoi && !g.inRoi[k] ? g.cells[k] / cfg.outsideRoiFactor : g.cells[k];
      if (v > mx) mx = v;
    }
    return mx;
  }

  /* ---------------- MotionClassification (순수) ---------------- */
  function classifyMotion(x, cfg) {
    cfg = Object.assign({}, HANDHELD_DEFAULTS, cfg || {});
    if (x.sizeChanged) return { cls: MOTION.LARGE_CAMERA_MOVE, why: "size_changed" };
    if (x.shiftEdge || x.shiftMag > cfg.largeShiftFrac * x.maxEdge) return { cls: MOTION.LARGE_CAMERA_MOVE, why: "large_shift" };
    if (x.highFrac >= cfg.widespreadFrac && x.alignedDiff > cfg.widespreadResidual) return { cls: MOTION.LARGE_CAMERA_MOVE, why: "widespread_residual" };
    if (x.cellMaxEff > cfg.cellThreshold) return { cls: MOTION.MANIPULATION, why: "local_residual" };
    if (x.roiDiff != null && x.roiDiff > cfg.roiThreshold) return { cls: MOTION.MANIPULATION, why: "roi_residual" };
    if (x.anchorCellMaxEff != null && x.anchorCellMaxEff > cfg.anchorCellThreshold) return { cls: MOTION.MANIPULATION, why: "anchor_residual" };
    if (x.rawDiff < cfg.veryStableRaw && x.shiftMag < 0.5) return { cls: MOTION.VERY_STABLE, why: null };
    return { cls: MOTION.HANDHELD_OK, why: null };
  }

  /** check 정책에 넘길 장면 상태 (STRICT의 MOVING/STABILIZING/STABLE과 같은 어휘). */
  function sceneFromMotion(cls, steadyMs, cfg) {
    cfg = Object.assign({}, HANDHELD_DEFAULTS, cfg || {});
    if (MATERIAL.has(cls)) return "MOVING";
    return steadyMs >= cfg.handheldStableMs ? "STABLE" : "STABILIZING";
  }

  /* ---------------- MotionEstimator (상태) ---------------- */
  /**
   * update(lumaRaw, now, w, h, roi?) → MotionResult
   *  - material_scene_version: MANIPULATION / LARGE_CAMERA_MOVE에 들어갈 때만 증가 (손떨림은 유지)
   *  - motion_sample_version : sample마다 증가
   *  - camPos: 연속 카메라 위치 추정 (sample px, 누적). trackId는 LARGE_CAMERA_MOVE·크기 변화 때만 바뀐다.
   */
  function createMotionEstimator(cfg) {
    cfg = Object.assign({}, HANDHELD_DEFAULTS, cfg || {});
    let prev = null, pw = 0, ph = 0, anchor = null, anchorBase = [0, 0], camPos = [0, 0];
    let materialVersion = 0, sampleVersion = 0, trackId = 0, lastCls = null, steadySince = null, prevMean = null, anchorAt = 0, matRun = 0, wasMat = false;
    function reset(bump) {
      prev = null; anchor = null; anchorBase = [0, 0]; camPos = [0, 0]; steadySince = null; lastCls = null; prevMean = null; matRun = 0; wasMat = false;
      if (bump) { materialVersion += 1; trackId += 1; }
    }
    return {
      update(raw, now, w, h, roi) {
        sampleVersion += 1;
        const cur = cfg.blur ? boxBlur3(raw, w, h) : raw;
        const curMean = mean(cur), sharp = sharpness(raw, w, h), maxEdge = Math.max(w, h);
        const out = { motion_sample_version: sampleVersion, t: now, w, h, sharpness: +sharp.toFixed(4), roi: roi || null };
        if (!prev || pw !== w || ph !== h) {
          const sizeChanged = !!prev;
          if (sizeChanged) { materialVersion += 1; trackId += 1; camPos = [0, 0]; }
          prev = cur; pw = w; ph = h; anchor = cur; anchorBase = camPos.slice(); anchorAt = now; steadySince = now; prevMean = curMean;
          lastCls = sizeChanged ? MOTION.LARGE_CAMERA_MOVE : MOTION.HANDHELD_OK; wasMat = sizeChanged; matRun = 0;
          return Object.assign(out, { cls: lastCls, why: sizeChanged ? "size_changed" : "first_sample", raw_global_diff: 0, aligned_global_diff: 0,
            shift_x: 0, shift_y: 0, shift_mag: 0, mean_grid_diff: 0, max_grid_diff: 0, roi_diff: null, anchor_grid_max: null,
            exposure_change: 0, high_frac: 0, material_scene_version: materialVersion, trackId, camPos: camPos.slice(),
            steadyMs: 0, scene: sceneFromMotion(lastCls, 0, cfg) });
        }
        // 1) 직전 sample 대비: 순간 카메라 이동 + 국소 residual
        let rawS = 0; for (let i = 0; i < cur.length; i++) rawS += Math.abs(cur[i] - prev[i]);
        const rawDiff = rawS / (cur.length * 255);
        const est = estimateShift(prev, cur, w, h, cfg);
        const g = residualGrid(prev, cur, w, h, est.dx, est.dy, est.offset, cfg.gridCellPx, roi);
        const hasRoi = !!(roi && g.roiCells);
        const cellMaxEff = effectiveCellMax(g, cfg, hasRoi);
        let high = 0; for (let k = 0; k < g.cells.length; k++) if (g.cells[k] > cfg.cellThreshold) high++;
        const highFrac = high / g.cells.length;
        const shiftMag = Math.hypot(est.sx, est.sy);
        // 2) 안정 시작 frame(anchor) 대비: 천천히 누적되는 국소 변화 (누적 카메라 이동은 보정)
        const predicted = [camPos[0] + est.sx - anchorBase[0], camPos[1] + est.sy - anchorBase[1]];
        let anchorCellMaxEff = null, anchorEst = null;
        if (anchor) {
          anchorEst = estimateShift(anchor, cur, w, h, { coarseSearch: 2, center: predicted });
          if (!anchorEst.edge) {
            const ga = residualGrid(anchor, cur, w, h, anchorEst.dx, anchorEst.dy, anchorEst.offset, cfg.gridCellPx, roi);
            anchorCellMaxEff = Math.max(0, effectiveCellMax(ga, cfg, hasRoi) - ga.median);   // 국소성: 회전·scale sway는 넓게 퍼져 median도 오른다
          }
        }
        const c = classifyMotion({ sizeChanged: false, shiftEdge: est.edge, shiftMag, maxEdge, highFrac, alignedDiff: est.residual,
                                   cellMaxEff, roiDiff: hasRoi ? g.roi : null, anchorCellMaxEff, rawDiff }, cfg);
        // 카메라 위치: anchor 기준 추정이 유효하면 그것(누적 반올림 오차 없음), 아니면 순간 추정 누적
        if (c.cls === MOTION.LARGE_CAMERA_MOVE) { trackId += 1; camPos = [0, 0]; }
        else if (anchorEst && !anchorEst.edge && c.cls !== MOTION.MANIPULATION) camPos = [anchorBase[0] + anchorEst.sx, anchorBase[1] + anchorEst.sy];
        else camPos = [camPos[0] + est.sx, camPos[1] + est.sy];
        // material 확정: LARGE_CAMERA_MOVE는 즉시, MANIPULATION은 materialConfirmSamples 연속일 때.
        // 미확정 1 sample은 gate만 닫고(pending) 안정 타이머·version은 유지한다.
        matRun = MATERIAL.has(c.cls) ? matRun + 1 : 0;
        const isMat = c.cls === MOTION.LARGE_CAMERA_MOVE || (c.cls === MOTION.MANIPULATION && matRun >= cfg.materialConfirmSamples);
        const pending = c.cls === MOTION.MANIPULATION && !isMat;
        if (isMat && !wasMat) materialVersion += 1;
        wasMat = isMat;
        if (isMat) { anchor = cur; anchorBase = camPos.slice(); anchorAt = now; steadySince = null; }
        else if (!pending) {
          if (steadySince === null) { steadySince = now; anchor = cur; anchorBase = camPos.slice(); anchorAt = now; }
          const rel = Math.hypot(camPos[0] - anchorBase[0], camPos[1] - anchorBase[1]);
          if (rel > cfg.rebaseShiftFrac * maxEdge || now - anchorAt > cfg.anchorMaxAgeMs) {   // 카메라 drift·sway — material 아님
            anchor = cur; anchorBase = camPos.slice(); anchorAt = now;
          }
        }
        const exposure = Math.abs(curMean - prevMean) / 255;
        prev = cur; prevMean = curMean; lastCls = c.cls;
        const steadyMs = steadySince === null ? 0 : now - steadySince;
        return Object.assign(out, {
          cls: c.cls, why: c.why, material_pending: pending, material_confirmed: isMat, raw_global_diff: +rawDiff.toFixed(4), aligned_global_diff: +est.residual.toFixed(4),
          shift_x: +est.sx.toFixed(2), shift_y: +est.sy.toFixed(2), shift_mag: +shiftMag.toFixed(2),
          mean_grid_diff: +g.mean.toFixed(4), max_grid_diff: +g.max.toFixed(4), median_grid_diff: +g.median.toFixed(4),
          cell_max_eff: +cellMaxEff.toFixed(4), roi_diff: hasRoi ? +g.roi.toFixed(4) : null,
          anchor_grid_max: anchorCellMaxEff == null ? null : +anchorCellMaxEff.toFixed(4), high_frac: +highFrac.toFixed(3),
          exposure_change: +exposure.toFixed(4), material_scene_version: materialVersion, trackId, camPos: [+camPos[0].toFixed(2), +camPos[1].toFixed(2)],
          steadyMs, scene: pending ? "STABILIZING" : sceneFromMotion(isMat ? c.cls : (c.cls === MOTION.MANIPULATION ? MOTION.HANDHELD_OK : c.cls), steadyMs, cfg) });
      },
      /** 외부 강제 장면 변화 (테스트·디버그). */
      reset(bump) { reset(bump !== false); },
      get materialVersion() { return materialVersion; },
      get trackId() { return trackId; },
      config: cfg,
    };
  }

  /* ---------------- best-frame selection (rolling buffer) ---------------- */
  /** 후보: {t, cls, material_scene_version, trackId, sharpness, aligned_global_diff, ...}. 오래된 frame(maxFrameAgeMs 초과)은 절대 고르지 않는다. */
  function selectBestFrame(cands, now, cur, cfg) {
    cfg = Object.assign({}, HANDHELD_DEFAULTS, cfg || {});
    const ok = (cands || []).filter(c => now - c.t <= cfg.maxFrameAgeMs && !MATERIAL.has(c.cls) &&
                                          c.material_scene_version === cur.material_scene_version && c.trackId === cur.trackId);
    if (!ok.length) return null;
    const score = c => c.sharpness - 0.5 * c.aligned_global_diff;    // 선명하고, 직전 대비 움직임 적은 frame
    return ok.reduce((b, c) => (score(c) > score(b) + 1e-6 || (Math.abs(score(c) - score(b)) <= 1e-6 && c.t > b.t) ? c : b));
  }

  /* ---------------- overlay translation tracking ---------------- */
  /**
   * ref: 결과 frame을 찍을 때의 {trackId, camPos, w, h}, now: 현재 MotionResult.
   * 반환 mode: "apply"(offset 적용) | "hide"(신뢰 불가 → 숨김) | "none"(추적 정보 없음, 그대로)
   * roles: 표시할 도형. MANIPULATION 중에는 대상 위치(detected/arrow)는 더 이상 맞지 않으므로 기준 영역(target/focus)만.
   */
  function overlayTracking(ref, now, cfg) {
    cfg = Object.assign({}, HANDHELD_DEFAULTS, cfg || {});
    const all = ["target", "focus", "detected", "arrow"];
    if (!ref || !now || !now.camPos) return { mode: "none", offset: [0, 0], roles: all, reason: "no_reference" };
    if (now.cls === MOTION.LARGE_CAMERA_MOVE) return { mode: "hide", offset: [0, 0], roles: [], reason: "large_camera_move" };
    if (ref.trackId !== now.trackId || ref.w !== now.w || ref.h !== now.h) return { mode: "hide", offset: [0, 0], roles: [], reason: "track_lost" };
    const off = [(now.camPos[0] - ref.camPos[0]) / now.w, (now.camPos[1] - ref.camPos[1]) / now.h];
    if (Math.hypot(off[0], off[1]) > cfg.maxTrackShiftFrac) return { mode: "hide", offset: off, roles: [], reason: "shift_too_large" };
    if (now.cls === MOTION.MANIPULATION) return { mode: "apply", offset: off, roles: ["target", "focus"], reason: "object_moving" };
    return { mode: "apply", offset: off, roles: all, reason: null };
  }

  /** guidance/1 → motion ROI (정규화 box). generic region 합집합 + 여유. 없으면 null (ROI 없이도 동작). */
  function roiFromGuidance(g, pad) {
    if (!g) return null;
    pad = pad == null ? 0.05 : pad;
    const boxes = [g.target_region, g.detected_region, g.focus_region].filter(b => b && b.type === "BOX");
    if (!boxes.length) return null;
    let x0 = Math.min(...boxes.map(b => b.x)), y0 = Math.min(...boxes.map(b => b.y));
    let x1 = Math.max(...boxes.map(b => b.x + b.width)), y1 = Math.max(...boxes.map(b => b.y + b.height));
    x0 = Math.max(0, x0 - pad); y0 = Math.max(0, y0 - pad); x1 = Math.min(1, x1 + pad); y1 = Math.min(1, y1 + pad);
    return { x: x0, y: y0, width: x1 - x0, height: y1 - y0 };
  }

  function shiftBox(b, off) {
    if (!b) return null;
    return { x: b.x + off[0], y: b.y + off[1], width: b.width, height: b.height };
  }

  /**
   * motion_sample 로그 한 줄 (browser 실험 로그와 offline 분석이 같은 schema를 쓴다). frame 자체는 없다 — metric만.
   * strict: createSceneStability 결과 (같은 시점 STRICT 판단 — 한 번의 측정으로 두 gate를 비교하기 위함).
   */
  function motionLogRecord(m, strict, ctx) {
    ctx = ctx || {};
    return {
      type: "motion_sample", t_ms: Math.round(m.t), mode: ctx.mode || null, calib_label: ctx.calibLabel || null,
      motion_sample_version: m.motion_sample_version, material_scene_version: m.material_scene_version,
      raw_global_diff: m.raw_global_diff, aligned_global_diff: m.aligned_global_diff,
      estimated_shift_x: m.shift_x, estimated_shift_y: m.shift_y, shift_mag: m.shift_mag,
      mean_grid_diff: m.mean_grid_diff, max_grid_diff: m.max_grid_diff, cell_max_eff: m.cell_max_eff != null ? m.cell_max_eff : null,
      roi_diff: m.roi_diff, anchor_grid_max: m.anchor_grid_max, high_frac: m.high_frac,
      exposure_like_global_change: m.exposure_change, sharpness: m.sharpness,
      classification: m.cls, why: m.why, handheld_scene: m.scene, handheld_gate_open: m.scene === "STABLE",
      strict_state: strict ? strict.state : null, strict_scene_version: strict ? strict.sceneVersion : null,
      strict_diff: strict ? strict.diff : null, strict_block_diff: strict ? strict.blockDiff : null,
      strict_anchor_diff: strict ? strict.anchorDiff : null, strict_gate_open: strict ? strict.state === "STABLE" : null,
      check_in_flight: !!ctx.checkInFlight, check_triggered: !!ctx.checkTriggered, overlay_tracking_applied: ctx.overlayTracking || null,
      sample_w: m.w, sample_h: m.h, truth_moving: ctx.truthMoving != null ? ctx.truthMoving : undefined,
    };
  }

  return { MOTION, HANDHELD_DEFAULTS, sampleSize, motionLogRecord, boxBlur3, halfRes, sharpness, estimateShift, residualGrid, classifyMotion,
           sceneFromMotion, createMotionEstimator, selectBestFrame, overlayTracking, roiFromGuidance, shiftBox };
});
