// node --test server/tests/js/handheld_motion.test.js — HANDHELD_AUTO: motion estimator · 분류 · material scene · stale · overlay tracking
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const P = require("../../whatnext/static/performer_ui.js");
const MO = require("../../whatnext/static/motion_estimator.js");
const C = MO.MOTION, M = P.MONITOR;
const W = 108, H = 144;

/* 결정적 texture 장면 (장면 좌표 → luma). 카메라 이동 = 장면을 (cx,cy)만큼 옮겨 보기 (subpixel bilinear). */
function scene(objects) {
  return (x, y) => {
    let v = 110 + 40 * Math.sin(x * 0.21) * Math.cos(y * 0.17) + 25 * Math.sin((x + 2 * y) * 0.09) + 18 * Math.cos(x * 0.53 + y * 0.11);
    for (const o of objects || []) if (x >= o.x && x < o.x + o.s && y >= o.y && y < o.y + o.s) v = o.v + 10 * Math.sin(x + y);
    return v;
  };
}
function render(f, cx = 0, cy = 0, gain = 1, rot = 0) {
  const a = new Uint8Array(W * H), c = Math.cos(rot), s = Math.sin(rot);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const xr = (x - W / 2) * c - (y - H / 2) * s + W / 2, yr = (x - W / 2) * s + (y - H / 2) * c + H / 2;
    const sx = xr - cx, sy = yr - cy, x0 = Math.floor(sx), y0 = Math.floor(sy), fx = sx - x0, fy = sy - y0;
    const v = f(x0, y0) * (1 - fx) * (1 - fy) + f(x0 + 1, y0) * fx * (1 - fy) + f(x0, y0 + 1) * (1 - fx) * fy + f(x0 + 1, y0 + 1) * fx * fy;
    a[y * W + x] = Math.max(0, Math.min(255, Math.round(v * gain)));
  }
  return a;
}
const jitter = i => [0.9 * Math.sin(i * 1.3), 0.7 * Math.cos(i * 0.9)];   // 손떨림 (±1px 수준, subpixel)

test("전역 translation 추정: 알려진 이동을 복원 (subpixel 포함)", () => {
  const f = scene();
  const e = MO.estimateShift(render(f), render(f, 3.4, -2.2), W, H);
  assert.ok(Math.abs(e.sx - 3.4) < 0.5 && Math.abs(e.sy + 2.2) < 0.5, JSON.stringify(e));
  assert.equal(e.edge, false);
  assert.ok(e.residual < 0.02);
});

test("작은 전역 이동 + residual 낮음 → HANDHELD_OK, material_scene_version 유지", () => {
  const f = scene(), est = MO.createMotionEstimator();
  let r = est.update(render(f), 0, W, H);
  const v0 = r.material_scene_version;
  for (let i = 1; i <= 16; i++) {
    const [cx, cy] = jitter(i);
    r = est.update(render(f, cx, cy, 1 + 0.01 * Math.sin(i)), i * 250, W, H);
    assert.ok(r.cls === C.HANDHELD_OK || r.cls === C.VERY_STABLE, `${i}: ${r.cls} ${r.why} cell=${r.cell_max_eff}`);
  }
  assert.equal(r.material_scene_version, v0);
  assert.equal(r.scene, "STABLE");                      // 완전 정지 없이 gate 열림
  assert.ok(r.raw_global_diff > r.aligned_global_diff); // 보정 효과
});

test("같은 손떨림(±2.5px ≈ 화면 2%): STRICT는 MOVING으로 막고, HANDHELD는 허용 (STRICT 동작 자체는 그대로)", () => {
  const f = scene([{ x: 30, y: 80, s: 20, v: 230 }]), st = P.createSceneStability(P.MONITOR_DEFAULTS), est = MO.createMotionEstimator();
  let moving = 0, ok = 0;
  for (let i = 0; i <= 16; i++) {
    const cx = 2.5 * Math.sin(i * 1.3), cy = 2.0 * Math.cos(i * 0.9), fr = render(f, cx, cy);
    if (st.update(fr, i * 250, W, H).state === "MOVING") moving++;
    const r = est.update(fr, i * 250, W, H);
    if (r.cls === C.HANDHELD_OK || r.cls === C.VERY_STABLE) ok++;
  }
  assert.ok(moving >= 8, `strict moving=${moving}`);
  assert.ok(ok >= 15, `handheld ok=${ok}`);
});

test("국소 물체 이동 → MANIPULATION (연속 2 sample에서 material_scene_version 증가)", () => {
  const est = MO.createMotionEstimator();
  let r;
  for (let i = 0; i < 4; i++) { const [cx, cy] = jitter(i); r = est.update(render(scene([{ x: 30, y: 80, s: 20, v: 230 }]), cx, cy), i * 250, W, H); }
  const v0 = r.material_scene_version;
  r = est.update(render(scene([{ x: 40, y: 80, s: 20, v: 230 }]), 0.3, 0.2), 1000, W, H);
  assert.equal(r.cls, C.MANIPULATION); assert.equal(r.material_pending, true); assert.equal(r.scene, "STABILIZING");
  assert.equal(r.material_scene_version, v0);           // 1 sample spike는 version 유지 (gate만 닫음)
  r = est.update(render(scene([{ x: 52, y: 82, s: 20, v: 230 }]), -0.4, 0.5), 1250, W, H);
  assert.equal(r.cls, C.MANIPULATION); assert.equal(r.scene, "MOVING");
  assert.equal(r.material_scene_version, v0 + 1);
});

test("천천히 옮긴 물체도 anchor 비교로 MANIPULATION", () => {
  const est = MO.createMotionEstimator();
  let r, saw = false;
  for (let i = 0; i < 4; i++) r = est.update(render(scene([{ x: 30, y: 80, s: 20, v: 230 }])), i * 250, W, H);
  for (let i = 0; i < 6; i++) {                          // sample당 1.5px — 순간 차이는 작지만 누적된다
    r = est.update(render(scene([{ x: 30 + 1.5 * (i + 1), y: 80, s: 20, v: 230 }])), 1000 + i * 250, W, H);
    saw = saw || r.cls === C.MANIPULATION;
  }
  assert.ok(saw);
});

test("큰 이동 → LARGE_CAMERA_MOVE (즉시 material 변화, track 끊김)", () => {
  const f = scene(), est = MO.createMotionEstimator();
  let r = est.update(render(f), 0, W, H); r = est.update(render(f, 0.5, 0), 250, W, H);
  const v0 = r.material_scene_version, t0 = r.trackId;
  r = est.update(render(f, 30, 12), 500, W, H);
  assert.equal(r.cls, C.LARGE_CAMERA_MOVE);
  assert.equal(r.material_scene_version, v0 + 1); assert.equal(r.trackId, t0 + 1);
  r = est.update(render(f, 0, 0, 1, 0.12), 750, W, H);   // 큰 회전(≈7°): translation으로 설명 안 됨
  assert.ok(r.cls === C.LARGE_CAMERA_MOVE || r.cls === C.MANIPULATION, r.cls);
});

test("ROI: ROI 밖 배경 움직임은 덜 민감, ROI 안 변화는 더 민감", () => {
  const roi = { x: 0.0, y: 0.0, width: 0.4, height: 0.4 };
  const base = [{ x: 85, y: 115, s: 14, v: 200 }];
  const mk = () => MO.createMotionEstimator();
  const step = (est, objs, t) => est.update(render(scene(objs)), t, W, H, roi);
  // 배경(ROI 밖)에서 약한 변화: ROI 없으면 MANIPULATION, ROI 있으면 허용
  const weak = [{ x: 85, y: 115, s: 14, v: 175 }];
  let a = MO.createMotionEstimator(); a.update(render(scene(base)), 0, W, H); const ra = a.update(render(scene(weak)), 250, W, H);
  let b = mk(); step(b, base, 0); const rb = step(b, weak, 250);
  assert.ok(rb.cell_max_eff < ra.cell_max_eff);
  assert.equal(rb.roi_diff != null, true);
});

test("HANDHELD 정책: HANDHELD_OK 지속 → check 허용, MANIPULATION → 금지, in-flight → 추가 요청 없음", () => {
  const cfg = MO.HANDHELD_DEFAULTS;
  let m = P.monitorInit(1);
  m = P.monitorScene(m, MO.sceneFromMotion(C.HANDHELD_OK, 300, cfg), 0);
  assert.equal(P.monitorWantCheck(m, 10000, cfg).ok, false);                 // 아직 지속 시간 부족
  m = P.monitorScene(m, MO.sceneFromMotion(C.HANDHELD_OK, cfg.handheldStableMs, cfg), 0);
  assert.deepEqual(P.monitorWantCheck(m, 10000, cfg), { ok: true, reason: "scene_stable" });
  m = P.monitorStart(m, 1, 10000);
  assert.equal(P.monitorWantCheck(m, 20000, cfg).reason, "in_flight");
  let n = P.monitorInit(1);
  n = P.monitorScene(n, MO.sceneFromMotion(C.MANIPULATION, 5000, cfg), 1);
  assert.equal(P.monitorWantCheck(n, 10000, cfg).ok, false);
});

test("inference 중 손떨림만 → 결과 유효 / material 변화 → STALE", () => {
  const cfg = MO.HANDHELD_DEFAULTS;
  const start = () => P.monitorStart(P.monitorScene(P.monitorInit(1), "STABLE", 3), 7, 1000);
  let m = start();
  m = P.monitorScene(m, "STABLE", 3);                    // HANDHELD_OK jitter: material version 그대로
  assert.equal(P.monitorResult(m, 7, { status: "INCOMPLETE" }, 1800, cfg).outcome, "APPLIED");
  m = start();
  m = P.monitorScene(m, "MOVING", 4);                    // 작업물 이동: material version 증가
  assert.equal(P.monitorResult(m, 7, { status: "COMPLETE" }, 1800, cfg).outcome, "STALE");
});

test("COMPLETE 2회 gate 유지 + 짧은 confirmation interval (실제 2번째 결과 필요)", () => {
  const cfg = MO.HANDHELD_DEFAULTS;
  let m = P.monitorStart(P.monitorScene(P.monitorInit(1), "STABLE", 2), 1, 0);
  m = P.monitorResult(m, 1, { status: "COMPLETE" }, 1000, cfg).m;
  assert.equal(m.phase, M.CANDIDATE_COMPLETE);
  assert.equal(P.monitorWantCheck(m, 1000 + cfg.confirmIntervalMs - 1, cfg).ok, false);
  assert.deepEqual(P.monitorWantCheck(m, 1000 + cfg.confirmIntervalMs, cfg), { ok: true, reason: "confirm_candidate" });
  assert.equal(m.phase, M.CANDIDATE_COMPLETE);           // 시간만으로는 PASS 아님
  m = P.monitorResult(P.monitorStart(m, 2, 1400), 2, { status: "COMPLETE" }, 2200, cfg).m;
  assert.equal(m.phase, M.COMPLETE_STABLE);
  // STRICT(confirmIntervalMs 없음)는 기존대로 minCheckIntervalMs
  let s = P.monitorStart(P.monitorScene(P.monitorInit(1), "STABLE", 2), 1, 0);
  s = P.monitorResult(s, 1, { status: "COMPLETE" }, 1000, P.MONITOR_DEFAULTS).m;
  assert.equal(P.monitorWantCheck(s, 1000 + 400, P.MONITOR_DEFAULTS).reason, "cooldown");
});

test("best-frame: 최근·선명·같은 material scene만, 오래된 frame 절대 안 씀", () => {
  const cur = { material_scene_version: 3, trackId: 1 };
  const f = (t, sharp, extra) => Object.assign({ t, cls: C.HANDHELD_OK, material_scene_version: 3, trackId: 1, sharpness: sharp, aligned_global_diff: 0.01 }, extra);
  const cands = [f(0, 0.9), f(700, 0.05), f(900, 0.08), f(950, 0.06, { material_scene_version: 2 }), f(980, 0.2, { cls: C.MANIPULATION })];
  const pick = MO.selectBestFrame(cands, 1000, cur, MO.HANDHELD_DEFAULTS);
  assert.equal(pick.t, 900);                              // t=0은 더 선명하지만 1000ms 전 → 제외
  assert.equal(MO.selectBestFrame([f(0, 0.9)], 1000, cur, MO.HANDHELD_DEFAULTS), null);
});

test("overlay tracking: 작은 이동은 translation 적용, 큰 이동·track 끊김은 숨김, 작업물 이동 중엔 기준 영역만", () => {
  const ref = { trackId: 2, camPos: [10, 5], w: 108, h: 144 };
  const t1 = MO.overlayTracking(ref, { cls: C.HANDHELD_OK, trackId: 2, camPos: [12.16, 3.56], w: 108, h: 144 });
  assert.equal(t1.mode, "apply");
  assert.ok(Math.abs(t1.offset[0] - 0.02) < 1e-6 && Math.abs(t1.offset[1] + 0.01) < 1e-6);
  assert.equal(MO.overlayTracking(ref, { cls: C.LARGE_CAMERA_MOVE, trackId: 3, camPos: [0, 0], w: 108, h: 144 }).mode, "hide");
  assert.equal(MO.overlayTracking(ref, { cls: C.HANDHELD_OK, trackId: 3, camPos: [10, 5], w: 108, h: 144 }).reason, "track_lost");
  assert.equal(MO.overlayTracking(ref, { cls: C.HANDHELD_OK, trackId: 2, camPos: [30, 5], w: 108, h: 144 }).reason, "shift_too_large");
  assert.deepEqual(MO.overlayTracking(ref, { cls: C.MANIPULATION, trackId: 2, camPos: [10, 5], w: 108, h: 144 }).roles, ["target", "focus"]);
  // renderer 변환: offset이 표시 좌표에 반영되고, hide면 그리지 않는다
  const g = { coordinate_space: "IMAGE_NORMALIZED", frame: { width: 300, height: 400 },
              target_region: { type: "BOX", x: 0.2, y: 0.2, width: 0.2, height: 0.2 }, detected_region: { type: "BOX", x: 0.1, y: 0.1, width: 0.1, height: 0.1 },
              arrow: { from: [0.15, 0.15], to: [0.3, 0.3] } };
  const a = P.overlayShapes(g, { width: 300, height: 400 }, { width: 300, height: 400 }, { offset: t1.offset });
  assert.ok(Math.abs(a.shapes[0].x - (0.22 * 300)) < 1e-6);
  assert.equal(P.overlayShapes(g, { width: 300, height: 400 }, { width: 300, height: 400 }, { hide: "tracking_large_camera_move" }).shapes.length, 0);
  const roles = P.overlayShapes(g, { width: 300, height: 400 }, { width: 300, height: 400 }, { roles: ["target"] }).shapes.map(s => s.role);
  assert.deepEqual(roles, ["target"]);
});

test("실제 estimator 연동: 결과 후 손떨림 → overlay 이동 적용 / 큰 이동 → 숨김", () => {
  const f = scene(), est = MO.createMotionEstimator();
  let r;
  for (let i = 0; i < 4; i++) r = est.update(render(f, 0.2 * i, 0), i * 250, W, H);
  const ref = { trackId: r.trackId, camPos: r.camPos.slice(), w: r.w, h: r.h };
  r = est.update(render(f, 0.6 + 2, 1.5), 1000, W, H);    // 약 2px 오른쪽, 1.5px 아래
  const tr = MO.overlayTracking(ref, r);
  assert.equal(tr.mode, "apply");
  assert.ok(Math.abs(tr.offset[0] * W - 2) < 0.6 && Math.abs(tr.offset[1] * H - 1.5) < 0.6, JSON.stringify(tr));
  r = est.update(render(f, 40, -20), 1250, W, H);
  assert.equal(MO.overlayTracking(ref, r).mode, "hide");
});

test("모드: manual/strict/handheld URL, MANUAL Step·MANUAL_TRIGGER에서는 자동 check 0", () => {
  assert.equal(P.parseCheckMode("handheld"), "HANDHELD_AUTO");
  assert.equal(P.parseCheckMode("strict"), "STRICT_AUTO");
  assert.equal(P.parseCheckMode("auto"), "STRICT_AUTO");
  assert.equal(P.parseCheckMode(null), "HANDHELD_AUTO");   // server 기본값
  assert.equal(P.parseCheckMode("manual"), "MANUAL_TRIGGER");
  const ok = { checkMode: "HANDHELD_AUTO", stepMode: "AUTO_CHECK", session: "s1", photo: null, camera: P.CAMERA.READY };
  assert.equal(P.autoCheckAllowed(ok), true);
  assert.equal(P.autoCheckAllowed({ ...ok, stepMode: "MANUAL" }), false);
  assert.equal(P.autoCheckAllowed({ ...ok, checkMode: "MANUAL_TRIGGER" }), false);
  assert.equal(P.autoCheckAllowed({ ...ok, checkMode: "AUTO_MONITOR" }), true);   // 이전 이름 = STRICT
  assert.ok(!/움직이지|그대로 두/.test(Object.values(P.HANDHELD_TEXT).join(" ")));  // HANDHELD는 정지를 요구하지 않는다
});

test("ROI는 guidance generic region에서만 (장비 이름 없음), 없으면 null", () => {
  assert.equal(MO.roiFromGuidance(null), null);
  const r = MO.roiFromGuidance({ focus_region: { type: "BOX", x: 0.3, y: 0.3, width: 0.2, height: 0.2 } }, 0.05);
  assert.deepEqual(Object.keys(r), ["x", "y", "width", "height"]);
  assert.ok(Math.abs(r.x - 0.25) < 1e-9 && Math.abs(r.width - 0.3) < 1e-9);
});

test("motion_sample 로그 schema (frame 없음, metric만)", () => {
  const f = scene(), est = MO.createMotionEstimator(), st = P.createSceneStability(P.MONITOR_DEFAULTS);
  est.update(render(f), 0, W, H); st.update(render(f), 0, W, H);
  const rec = MO.motionLogRecord(est.update(render(f, 0.5, 0), 250, W, H), st.update(render(f, 0.5, 0), 250, W, H), { mode: "HANDHELD_AUTO" });
  for (const k of ["raw_global_diff", "aligned_global_diff", "estimated_shift_x", "estimated_shift_y", "max_grid_diff", "mean_grid_diff",
                   "roi_diff", "exposure_like_global_change", "classification", "material_scene_version", "check_in_flight",
                   "strict_gate_open", "handheld_gate_open", "overlay_tracking_applied"]) assert.ok(k in rec, k);
  assert.ok(!Object.values(rec).some(v => v instanceof Uint8Array));
});

test("연산량: 192px sample 1회 update가 가볍다", () => {
  const f = scene(), est = MO.createMotionEstimator();
  const frames = Array.from({ length: 20 }, (_, i) => render(f, ...jitter(i)));
  const t0 = process.hrtime.bigint();
  frames.forEach((fr, i) => est.update(fr, i * 250, W, H));
  const ms = Number(process.hrtime.bigint() - t0) / 1e6 / frames.length;
  assert.ok(ms < 25, `${ms} ms/sample`);
});
