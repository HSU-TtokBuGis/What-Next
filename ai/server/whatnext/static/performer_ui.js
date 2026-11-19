/* What-Next Performer UI — DOM 없는 순수 로직 (브라우저 window.PerformerUI / node require 공용).
 *
 * - Camera 상태와 getUserMedia 오류 분류 (AI CHECK_ERROR와 별개)
 * - [상태 확인] / [다음] gate (중복 요청 방지, 미확인 이동 시 1회 확인)
 * - capture 크기 (preview와 같은 전체 frame, 긴 변만 축소)
 * - Step mode / 결과 표시 모델 (서버 contract step_check_result/1 그대로 사용)
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.PerformerUI = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const CAMERA = Object.freeze({
    IDLE: "CAMERA_IDLE",
    STARTING: "CAMERA_STARTING",
    READY: "CAMERA_READY",
    PERMISSION_DENIED: "CAMERA_PERMISSION_DENIED",
    UNAVAILABLE: "CAMERA_UNAVAILABLE",
    ERROR: "CAMERA_ERROR",
  });

  const CAMERA_TEXT = {
    CAMERA_IDLE: { title: "카메라를 사용해 작업 장면을 보면서 단계별 안내를 제공합니다.", action: "카메라 시작" },
    CAMERA_STARTING: { title: "카메라를 시작하는 중…", action: null },
    CAMERA_READY: { title: "", action: null },
    CAMERA_PERMISSION_DENIED: {
      title: "카메라 권한이 필요합니다.",
      message: "브라우저 설정에서 카메라 권한을 허용하거나, 사진으로 확인할 수 있습니다.",
      action: "다시 시도",
    },
    CAMERA_UNAVAILABLE: {
      title: "카메라를 사용할 수 없습니다.",
      message: "HTTPS로 접속했는지, 카메라가 연결되어 있는지 확인해 주세요. 사진으로 확인할 수 있습니다.",
      action: "다시 시도",
    },
    CAMERA_ERROR: {
      title: "카메라가 중단되었습니다.",
      message: "카메라를 다시 시작하거나, 사진으로 확인할 수 있습니다.",
      action: "카메라 다시 시작",
    },
  };

  /** getUserMedia를 쓸 수 있는 환경인가 (secure context + mediaDevices). */
  function cameraSupport(env) {
    if (!env || env.isSecureContext === false) return { ok: false, state: CAMERA.UNAVAILABLE, reason: "insecure_context" };
    const md = env.navigator && env.navigator.mediaDevices;
    if (!md || typeof md.getUserMedia !== "function") return { ok: false, state: CAMERA.UNAVAILABLE, reason: "no_media_devices" };
    return { ok: true, state: CAMERA.STARTING, reason: null };
  }

  /** getUserMedia 오류 → camera 상태 (DOMException.name 기준). */
  function classifyCameraError(err) {
    const name = (err && err.name) || "";
    if (name === "NotAllowedError" || name === "PermissionDeniedError" || name === "SecurityError") return CAMERA.PERMISSION_DENIED;
    if (name === "NotFoundError" || name === "DevicesNotFoundError" || name === "OverconstrainedError" ||
        name === "NotReadableError" || name === "TrackStartError" || name === "TypeError") return CAMERA.UNAVAILABLE;
    return CAMERA.ERROR;
  }

  /** 후면 카메라 선호, 과도한 해상도 요구 없음. */
  function cameraConstraints() {
    return { audio: false, video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } } };
  }

  /** stream이 끊겼는가 (background 복귀 등) → 재시작 필요. */
  function streamNeedsRestart(stream) {
    if (!stream) return true;
    if (stream.active === false) return true;
    const tracks = (stream.getVideoTracks && stream.getVideoTracks()) || [];
    return tracks.length === 0 || tracks.every(t => t.readyState === "ended");
  }

  /** capture 크기: 전체 frame 그대로(crop 없음), 긴 변만 maxEdge 이하로. preview도 object-fit: contain으로 전체를 보여준다. */
  function captureSize(videoWidth, videoHeight, maxEdge) {
    maxEdge = maxEdge || 1920;
    if (!videoWidth || !videoHeight) return null;
    const s = Math.min(1, maxEdge / Math.max(videoWidth, videoHeight));
    return { width: Math.round(videoWidth * s), height: Math.round(videoHeight * s), scale: s, crop: false };
  }

  function stepMode(view) {
    return view && view.step && view.step.visual_check && view.step.visual_check.available ? "AUTO_CHECK" : "MANUAL";
  }

  /** [상태 확인] 가능 여부. checkInFlight면 막는다 (중복 요청 방지). */
  function canCheck(s) {
    if (s.checkInFlight) return { ok: false, reason: "in_flight" };
    if (s.mode !== "AUTO_CHECK") return { ok: false, reason: "manual_step" };
    if (s.camera !== CAMERA.READY && !s.photo) return { ok: false, reason: "no_frame_source" };
    return { ok: true, reason: null };
  }

  /**
   * [다음] gate. 확인이 끝나지 않았으면 첫 탭은 짧은 안내만 (이동 안 함), 일정 시간 안 두 번째 탭에 이동.
   * AUTO_CHECK: 마지막 결과가 COMPLETE면 바로 이동. MANUAL: manual_confirmed면 바로 이동.
   * 어떤 경우에도 이동 자체를 막지는 않는다 (사용자 판단 우선).
   */
  function nextGate(s, now, windowMs) {
    windowMs = windowMs || 4000;
    if (s.isLast) return { action: "none", message: null };
    const done = s.mode === "AUTO_CHECK" ? !!((s.lastResult && s.lastResult.status === "COMPLETE") || s.manualConfirmed)
                                         : !!s.manualConfirmed;   // AI_ASSIST: AI가 확신 못 하면 사람이 확인해 진행
    if (done) return { action: "move", message: null };
    if (s.pendingNextAt && now - s.pendingNextAt <= windowMs) return { action: "move", message: null };
    const message = s.mode === "AUTO_CHECK"
      ? "아직 상태 확인이 완료되지 않았습니다. 그래도 이동하려면 [다음]을 한 번 더 누르세요."
      : "아직 직접 확인하지 않았습니다. 그래도 이동하려면 [다음]을 한 번 더 누르세요.";
    return { action: "confirm", message };
  }

  /** 서버 결과(step_check_result/1) → 결과 card. COMPLETE는 서버가 COMPLETE라고 한 경우뿐. */
  function resultCard(r) {
    if (!r) return null;
    const ui = r.ui || {};
    const recheck = ["INCOMPLETE", "UNKNOWN", "CHECK_ERROR"].indexOf(r.status) >= 0;
    return { status: r.status, tone: ui.tone || "neutral", title: ui.title || "", message: ui.message || "",
             reason: r.reason || null, recheck, latencyMs: r.latency_ms, autoAdvance: false };
  }

  /** 좌표가 없는 Visual Target은 의미 안내만 (가짜 박스 없음). */
  /** Step capability → 확인 버튼 의미 (trigger mode와 무관). */
  function confirmButton(step) {
    const cap = step && step.capability;
    if (cap === "AUTO_VERIFY") return null;                                   // [상태 확인] 또는 자동 관찰
    if (cap === "ASSISTED_MANUAL") return { label: "완료 기준 확인", done: "✓ 완료 기준 확인함", kind: "CRITERIA_CHECK" };
    if (cap === "AI_ASSIST") return { label: "직접 확인했어요", done: "✓ 직접 확인함", kind: "CRITERIA_CHECK" };
    return { label: "확인했어요", done: "✓ 확인함", kind: "SIMPLE_CONFIRM" };
  }

  function targetGuide(step) {
    const vt = step && step.visual_target;
    if (!vt || !vt.name) return null;
    const where = vt.where ? `${vt.where}의 ` : "";
    return { chip: `👁 지금 볼 곳: ${where}${vt.name}`, name: vt.name, where: vt.where || "",
             overlayBox: null /* 신뢰할 좌표가 없으면 그리지 않는다 */ };
  }

  /* ------------------------------------------------------------------
   * View 순서 보호: 서버 view_version보다 낮은(늦게 도착한 옛) view는 그리지 않는다.
   * ------------------------------------------------------------------ */
  function shouldApplyView(currentVersion, view) {
    if (!view || typeof view.view_version !== "number") return true;      // 구버전 서버 호환
    return currentVersion == null || view.view_version >= currentVersion;
  }

  /* ------------------------------------------------------------------
   * AUTO_MONITOR (실험). AI 모델 없이 작은 luma buffer 차이로 장면 안정성을 본다.
   * 모바일 앱에서도 "작은 grayscale buffer 비교"로 그대로 재구현할 수 있는 수준만 쓴다.
   * ------------------------------------------------------------------ */
  /* MANUAL_TRIGGER: [상태 확인] 버튼 (정확도 baseline)
   * STRICT_AUTO   : 완전 안정(frame difference) 후 자동 check — 기존 AUTO_MONITOR 그대로 (A/B/C 비교용으로 보존)
   * HANDHELD_AUTO : 손-held 실험 — motion_estimator.js 의 전역 translation 보정 + 국소 residual 분류 */
  const CHECK_MODE = Object.freeze({ MANUAL_TRIGGER: "MANUAL_TRIGGER", STRICT_AUTO: "STRICT_AUTO", HANDHELD_AUTO: "HANDHELD_AUTO",
                                     AUTO_MONITOR: "STRICT_AUTO" /* 이전 이름 (= STRICT_AUTO) */ });
  const AUTO_MODES = ["STRICT_AUTO", "HANDHELD_AUTO", "AUTO_MONITOR"];
  function isAutoMode(m) { return AUTO_MODES.indexOf(m) >= 0; }
  /** URL ?check_mode= manual | strict | handheld (auto = strict, 이전 URL 호환). */
  function parseCheckMode(v) {
    v = String(v || "").toLowerCase();
    if (v === "handheld") return CHECK_MODE.HANDHELD_AUTO;
    if (v === "strict" || v === "auto") return CHECK_MODE.STRICT_AUTO;
    if (v === "manual") return CHECK_MODE.MANUAL_TRIGGER;
    // server 기본값: 손에 든 휴대폰이 일반적인 사용 형태 → HANDHELD_AUTO (docs/handheld_review.md)
    return CHECK_MODE.HANDHELD_AUTO;
  }

  const MONITOR_DEFAULTS = Object.freeze({
    sampleIntervalMs: 250,          // 저해상도 sample 주기
    sampleWidth: 160,               // sample 폭 (높이는 frame 비율)
    diffThreshold: 0.035,           // 연속 sample 평균 |Δluma| / 255 — 넘으면 MOVING
    blockGrid: [8, 6],              // 국소 움직임(손·손가락) 감지용 block 격자
    blockDiffThreshold: 0.12,       // 어느 한 block의 평균 |Δluma| / 255 — 넘으면 MOVING
    anchorThreshold: 0.06,          // 안정 시작 시점 대비 누적 변화 — 천천히 움직여도 MOVING
    stableDurationMs: 1200,         // 이만큼 조용하면 STABLE
    minCheckIntervalMs: 1500,       // check 사이 최소 간격 (결과 도착 기준)
    recheckSameSceneMs: 6000,       // 같은 장면에서 INCOMPLETE/UNKNOWN/ERROR 후 재확인 간격
    completeConfirmationCount: 2,   // 연속 COMPLETE 횟수 → COMPLETE_STABLE
  });

  /** RGBA (ImageData.data) → luma Uint8Array. */
  function lumaFromRGBA(data, n) {
    const out = new Uint8Array(n);
    for (let i = 0, j = 0; i < n; i++, j += 4) out[i] = (data[j] * 77 + data[j + 1] * 150 + data[j + 2] * 29) >> 8;
    return out;
  }

  /** 두 luma buffer의 평균 절대 차이 (0..1). 크기가 다르면 1 (장면 바뀜). */
  function meanAbsDiff(a, b) {
    if (!a || !b || a.length !== b.length || a.length === 0) return 1;
    let s = 0;
    for (let i = 0; i < a.length; i++) s += Math.abs(a[i] - b[i]);
    return s / (a.length * 255);
  }

  /** block 격자별 평균 절대 차이 중 최댓값 (0..1). 화면 일부만 움직여도 잡는다. */
  function maxBlockDiff(a, b, w, h, grid) {
    if (!a || !b || a.length !== b.length || !w || !h) return 1;
    const gx = grid[0], gy = grid[1], sums = new Float64Array(gx * gy), cnt = new Uint32Array(gx * gy);
    for (let y = 0; y < h; y++) {
      const by = Math.min(gy - 1, Math.floor(y * gy / h));
      for (let x = 0; x < w; x++) {
        const k = by * gx + Math.min(gx - 1, Math.floor(x * gx / w)), i = y * w + x;
        sums[k] += Math.abs(a[i] - b[i]); cnt[k] += 1;
      }
    }
    let m = 0;
    for (let k = 0; k < sums.length; k++) if (cnt[k]) m = Math.max(m, sums[k] / (cnt[k] * 255));
    return m;
  }

  /**
   * 장면 안정성: MOVING → STABILIZING → STABLE. MOVING에 들어갈 때마다 sceneVersion 증가.
   * 분석 중(sceneVersion이 바뀌면) 도착한 결과는 STALE로 버린다.
   */
  function createSceneStability(cfg) {
    cfg = Object.assign({}, MONITOR_DEFAULTS, cfg || {});
    let prev = null, anchor = null, state = "STABILIZING", since = null, sceneVersion = 0;
    return {
      update(luma, now, w, h) {
        const diff = prev ? meanAbsDiff(prev, luma) : 0;
        const anchorDiff = anchor ? meanAbsDiff(anchor, luma) : 0;
        const blockDiff = prev && w && h ? maxBlockDiff(prev, luma, w, h, cfg.blockGrid) : 0;
        prev = luma;
        if (since === null) { since = now; anchor = luma; }
        if (diff > cfg.diffThreshold || anchorDiff > cfg.anchorThreshold || blockDiff > cfg.blockDiffThreshold) {
          if (state !== "MOVING") sceneVersion += 1;
          state = "MOVING"; since = now; anchor = luma;
        } else if (state === "MOVING") {
          state = "STABILIZING"; since = now; anchor = luma;
        } else if (state === "STABILIZING" && now - since >= cfg.stableDurationMs) {
          state = "STABLE";
        }
        return { state, sceneVersion, diff: +diff.toFixed(4), anchorDiff: +anchorDiff.toFixed(4), blockDiff: +blockDiff.toFixed(4) };
      },
      reset() { prev = null; anchor = null; state = "STABILIZING"; since = null; sceneVersion += 1; },
      get sceneVersion() { return sceneVersion; },
    };
  }

  /** AUTO_MONITOR가 이 화면에서 check를 보낼 수 있는가. MANUAL Step·사진 모드·카메라 미준비면 절대 안 보낸다. */
  function autoCheckAllowed(s) {
    return isAutoMode(s.checkMode) && s.stepMode === "AUTO_CHECK" && !!s.session && !s.photo &&
           s.camera === CAMERA.READY;
  }

  const MONITOR = Object.freeze({
    IDLE: "IDLE", MOVING: "MOVING", STABILIZING: "STABILIZING", CHECKING: "CHECKING",
    CANDIDATE_COMPLETE: "CANDIDATE_COMPLETE", COMPLETE_STABLE: "COMPLETE_STABLE",
    INCOMPLETE: "INCOMPLETE", UNKNOWN: "UNKNOWN", ERROR: "ERROR",
  });

  /** AUTO_MONITOR 상태 (순수 값). generation은 Step이 바뀔 때마다 증가. */
  function monitorInit(generation) {
    return { phase: MONITOR.IDLE, scene: null, sceneVersion: null, inFlight: null, completeCount: 0,
             lastCheckEndAt: -Infinity, lastResultScene: null, lastResultAt: -Infinity, lastStatus: null,
             generation: generation || 0, seq: 0 };
  }

  /** 장면 상태 반영. 장면이 바뀌면(sceneVersion 변화) COMPLETE 후보와 표시 결과를 초기화. */
  function monitorScene(m, scene, sceneVersion) {
    const n = Object.assign({}, m, { scene });
    if (m.sceneVersion !== null && sceneVersion !== m.sceneVersion) {
      n.completeCount = 0; n.lastStatus = null; n.lastResultScene = null;
    }
    n.sceneVersion = sceneVersion;
    if (!n.inFlight) {
      if (scene === "MOVING") n.phase = MONITOR.MOVING;
      else if (scene === "STABILIZING" && (n.lastStatus === null)) n.phase = MONITOR.STABILIZING;
      else if (scene === "STABLE" && n.lastStatus === null) n.phase = MONITOR.STABILIZING;
    }
    return n;
  }

  /** 지금 자동 check를 보낼까? (scene STABLE + 진행 중 check 없음 + cooldown + 같은 장면 정책) */
  function monitorWantCheck(m, now, cfg) {
    cfg = Object.assign({}, MONITOR_DEFAULTS, cfg || {});
    if (m.inFlight) return { ok: false, reason: "in_flight" };
    if (m.scene !== "STABLE") return { ok: false, reason: "scene_not_stable" };
    // 첫 COMPLETE 후 같은 장면: confirmIntervalMs(있으면)로 짧게 재확인. 그래도 실제 2번째 verifier 결과가 필요하다.
    const candidate = m.lastResultScene === m.sceneVersion && m.phase === MONITOR.CANDIDATE_COMPLETE;
    const gap = candidate && cfg.confirmIntervalMs != null ? cfg.confirmIntervalMs : cfg.minCheckIntervalMs;
    if (now - m.lastCheckEndAt < gap) return { ok: false, reason: "cooldown" };
    if (m.lastResultScene === m.sceneVersion) {
      if (m.phase === MONITOR.COMPLETE_STABLE) return { ok: false, reason: "complete_stable" };
      if (m.phase === MONITOR.CANDIDATE_COMPLETE) return { ok: true, reason: "confirm_candidate" };
      if (now - m.lastResultAt < cfg.recheckSameSceneMs) return { ok: false, reason: "same_scene_wait" };
      return { ok: true, reason: "recheck_same_scene" };
    }
    return { ok: true, reason: "scene_stable" };
  }

  function monitorStart(m, checkId, now) {
    return Object.assign({}, m, { phase: MONITOR.CHECKING, seq: m.seq + 1,
      inFlight: { checkId, sceneVersion: m.sceneVersion, generation: m.generation, startedAt: now } });
  }

  /**
   * 결과 반영. 분석 중 장면이 바뀌었거나(sceneVersion) Step이 바뀌었으면(generation) STALE → 버림.
   * COMPLETE는 같은 장면에서 completeConfirmationCount번 연속일 때만 COMPLETE_STABLE.
   */
  function monitorResult(m, checkId, result, now, cfg, generation) {
    cfg = Object.assign({}, MONITOR_DEFAULTS, cfg || {});
    const f = m.inFlight;
    const base = Object.assign({}, m, { inFlight: null, lastCheckEndAt: now });
    const stale = !f || f.checkId !== checkId || f.sceneVersion !== m.sceneVersion ||
                  f.generation !== m.generation || (generation !== undefined && generation !== m.generation);
    if (stale) {
      base.phase = m.scene === "MOVING" ? MONITOR.MOVING : (m.lastStatus ? phaseOf(m) : MONITOR.STABILIZING);
      return { m: base, outcome: "STALE" };
    }
    const st = result && result.status;
    base.lastResultScene = m.sceneVersion; base.lastResultAt = now; base.lastStatus = st || "CHECK_ERROR";
    if (st === "COMPLETE") {
      base.completeCount = m.completeCount + 1;
      base.phase = base.completeCount >= cfg.completeConfirmationCount ? MONITOR.COMPLETE_STABLE : MONITOR.CANDIDATE_COMPLETE;
    } else {
      base.completeCount = 0;
      base.phase = st === "INCOMPLETE" ? MONITOR.INCOMPLETE : st === "UNKNOWN" ? MONITOR.UNKNOWN : MONITOR.ERROR;
    }
    return { m: base, outcome: "APPLIED" };
  }

  function phaseOf(m) {
    if (m.lastStatus === "COMPLETE") return m.completeCount >= MONITOR_DEFAULTS.completeConfirmationCount ? MONITOR.COMPLETE_STABLE : MONITOR.CANDIDATE_COMPLETE;
    return m.lastStatus === "INCOMPLETE" ? MONITOR.INCOMPLETE : m.lastStatus === "UNKNOWN" ? MONITOR.UNKNOWN : MONITOR.ERROR;
  }

  /* HANDHELD_AUTO 상태 문구: 완전 정지를 요구하지 않는다 ("카메라를 움직이지 마세요" 없음). */
  const HANDHELD_TEXT = {
    MANIPULATION: "작업 중 — 손을 떼면 자동으로 확인합니다", LARGE_CAMERA_MOVE: "화면이 크게 바뀌었습니다 — 작업 위치를 비춰 주세요",
    STABILIZING: "확인 준비 중…", IDLE: "자동 관찰 준비 중",
  };
  function monitorText(mode, phase, motionCls) {
    if (mode === CHECK_MODE.HANDHELD_AUTO) {
      if (phase === MONITOR.MOVING) return HANDHELD_TEXT[motionCls] || HANDHELD_TEXT.MANIPULATION;
      if (HANDHELD_TEXT[phase]) return HANDHELD_TEXT[phase];
    }
    return MONITOR_TEXT[phase] || phase;
  }

  const MONITOR_TEXT = {
    IDLE: "자동 관찰 준비 중", MOVING: "움직임 감지 — 멈추면 자동으로 확인합니다", STABILIZING: "장면이 멈추기를 기다리는 중…",
    CHECKING: "AI가 현재 상태를 확인하고 있습니다…", CANDIDATE_COMPLETE: "완료로 보입니다 — 한 번 더 확인하는 중",
    COMPLETE_STABLE: "✓ 완료 기준과 일치합니다", INCOMPLETE: "현재 상태가 완료 기준과 다릅니다",
    UNKNOWN: "현재 화면으로는 확실히 확인할 수 없습니다", ERROR: "상태 확인에 실패했습니다",
  };

  /* ------------------------------------------------------------------
   * Overlay 좌표 변환 (renderer 전용). 엔진 좌표는 IMAGE_NORMALIZED, 화면 좌표는 renderer가 계산한다.
   * ------------------------------------------------------------------ */
  const USER_ROLES = ["target", "focus"];

  /** object-fit: contain 일 때 container 안 실제 이미지가 그려진 사각형 (letterbox 제외). */
  function containRect(containerW, containerH, imageW, imageH) {
    if (!containerW || !containerH || !imageW || !imageH) return null;
    const s = Math.min(containerW / imageW, containerH / imageH);
    const w = imageW * s, h = imageH * s;
    return { x: (containerW - w) / 2, y: (containerH - h) / 2, width: w, height: h, scale: s };
  }

  /** 정규화 점 → 화면 점. mirror=true면 좌우 반전 (preview를 반전해 그릴 때 같은 변환을 적용). */
  function normToView(p, rect, mirror) {
    const x = mirror ? 1 - p[0] : p[0];
    return [rect.x + x * rect.width, rect.y + p[1] * rect.height];
  }

  function boxToView(b, rect, mirror) {
    const a = normToView([b.x, b.y], rect, mirror), c = normToView([b.x + b.width, b.y + b.height], rect, mirror);
    return { x: Math.min(a[0], c[0]), y: a[1], width: Math.abs(c[0] - a[0]), height: c[1] - a[1] };
  }

  /**
   * guidance/1 → 그릴 도형 목록 (화면 좌표). 분석 frame과 현재 video의 비율이 다르면(회전 등) 그리지 않는다.
   */
  function overlayShapes(guidance, container, video, opts) {
    opts = opts || {};
    if (opts.hide) return { shapes: [], reason: opts.hide };                         // tracking 신뢰 불가 (큰 이동 등)
    // Target-Only: 일반 화면은 target/focus 영역만. 움직이는 물체 bbox·화살표는 debug 표시에서만 (opts.debug)
    const off = opts.offset || [0, 0];
    const keep = (opts.roles || USER_ROLES).filter(r => opts.debug || USER_ROLES.indexOf(r) >= 0);
    const mv = p => [p[0] + off[0], p[1] + off[1]];
    if (!guidance || guidance.coordinate_space !== "IMAGE_NORMALIZED") return { shapes: [], reason: "no_guidance" };
    const fr = guidance.frame || {};
    if (fr.width && fr.height && video.width && video.height) {
      const a = fr.width / fr.height, b = video.width / video.height;
      if (Math.abs(a - b) / b > 0.03) return { shapes: [], reason: "aspect_mismatch" };   // 회전·해상도 변경
    }
    const rect = containRect(container.width, container.height, video.width, video.height);
    if (!rect) return { shapes: [], reason: "no_rect" };
    const shapes = [];
    const add = (role, region) => {
      if (!region || region.type !== "BOX" || (keep && keep.indexOf(role) < 0)) return;
      shapes.push(Object.assign({ role, kind: "box" }, boxToView({ x: region.x + off[0], y: region.y + off[1], width: region.width, height: region.height }, rect, opts.mirror)));
    };
    add("target", guidance.target_region);
    add("focus", guidance.focus_region);
    add("detected", guidance.detected_region);
    if (guidance.arrow && guidance.arrow.from && guidance.arrow.to && (!keep || keep.indexOf("arrow") >= 0)) {
      shapes.push({ role: "arrow", kind: "arrow", from: normToView(mv(guidance.arrow.from), rect, opts.mirror), to: normToView(mv(guidance.arrow.to), rect, opts.mirror) });
    }
    return { shapes, rect, reason: null };
  }

  return { CAMERA, CAMERA_TEXT, cameraSupport, classifyCameraError, cameraConstraints, streamNeedsRestart,
           captureSize, stepMode, canCheck, nextGate, resultCard, targetGuide, confirmButton, USER_ROLES,
           shouldApplyView, CHECK_MODE, isAutoMode, parseCheckMode, MONITOR_DEFAULTS, MONITOR, MONITOR_TEXT, HANDHELD_TEXT, monitorText, lumaFromRGBA, meanAbsDiff, maxBlockDiff,
           createSceneStability, autoCheckAllowed, monitorInit, monitorScene, monitorWantCheck, monitorStart, monitorResult,
           containRect, normToView, boxToView, overlayShapes };
});
