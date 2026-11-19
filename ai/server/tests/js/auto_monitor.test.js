// node --test server/tests/js/auto_monitor.test.js — AUTO_MONITOR · view 순서 보호 · overlay 좌표 변환 (순수 로직)
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const P = require("../../whatnext/static/performer_ui.js");
const M = P.MONITOR;
const CFG = Object.assign({}, P.MONITOR_DEFAULTS, { stableDurationMs: 1000, minCheckIntervalMs: 500, recheckSameSceneMs: 4000 });

const flat = (v, n = 16 * 9) => new Uint8Array(n).fill(v);

test("view 순서 보호: 늦게 도착한 옛 view는 버린다", () => {
  assert.equal(P.shouldApplyView(null, { view_version: 3 }), true);
  assert.equal(P.shouldApplyView(5, { view_version: 4 }), false);
  assert.equal(P.shouldApplyView(5, { view_version: 5 }), true);
  assert.equal(P.shouldApplyView(5, {}), true);                     // 구버전 서버 호환
});

test("luma / frame 차이", () => {
  const rgba = new Uint8ClampedArray([255, 255, 255, 255, 0, 0, 0, 255]);
  assert.deepEqual(Array.from(P.lumaFromRGBA(rgba, 2)), [255, 0]);
  assert.equal(P.meanAbsDiff(flat(10), flat(10)), 0);
  assert.ok(Math.abs(P.meanAbsDiff(flat(0), flat(255)) - 1) < 1e-9);
  assert.equal(P.meanAbsDiff(flat(0, 4), flat(0, 8)), 1);          // 크기가 다르면 장면 바뀜
});

test("장면 안정성: 움직이는 동안 STABLE 아님, 조용히 stableDuration 지나면 STABLE, MOVING마다 sceneVersion++", () => {
  const s = P.createSceneStability(CFG);
  let r;
  for (let t = 0, v = 0; t <= 2000; t += 250, v = (v + 60) % 255) r = s.update(flat(v), t);   // 계속 변하는 장면
  assert.equal(r.state, "MOVING");
  const vMoving = r.sceneVersion;
  r = s.update(flat(100), 2250); r = s.update(flat(100), 2500);
  assert.equal(r.state, "STABILIZING");
  r = s.update(flat(100), 3600);
  assert.equal(r.state, "STABLE");
  assert.equal(r.sceneVersion, vMoving);                           // 안정만으로는 version 그대로
  r = s.update(flat(200), 3850);
  assert.equal(r.state, "MOVING"); assert.equal(r.sceneVersion, vMoving + 1);
});

test("국소 움직임 (화면 일부만 변함)도 MOVING — block 최대 차이", () => {
  const w = 16, h = 12, s = P.createSceneStability(CFG);
  const frame = v => { const a = new Uint8Array(w * h).fill(100); for (let y = 0; y < 2; y++) for (let x = 0; x < 2; x++) a[y * w + x] = v; return a; };
  assert.ok(P.meanAbsDiff(frame(100), frame(250)) < CFG.diffThreshold);   // 전체 평균으로는 못 잡는 변화
  assert.ok(P.maxBlockDiff(frame(100), frame(250), w, h, CFG.blockGrid) > CFG.blockDiffThreshold);
  let r, t = 0;
  for (let i = 0; i < 8; i++, t += 250) r = s.update(frame(i % 2 ? 250 : 100), t, w, h);
  assert.equal(r.state, "MOVING");
});

test("천천히 누적되는 변화도 MOVING (anchor 비교)", () => {
  const s = P.createSceneStability(CFG);
  let r; let t = 0;
  for (let i = 0; i < 6; i++, t += 250) r = s.update(flat(100), t);
  assert.equal(r.state, "STABLE");
  const v0 = r.sceneVersion;
  let sawMoving = false;
  for (let v = 100; v < 140; v += 5, t += 250) { r = s.update(flat(v), t); sawMoving = sawMoving || r.state === "MOVING"; }
  assert.ok(sawMoving);                                             // 한 번에 5씩(diff 0.02 < 0.035)이어도 누적 변화로 감지
  assert.ok(r.sceneVersion > v0);                                   // → 그 사이 결과는 STALE 처리된다
  assert.notEqual(r.state, "STABLE");
});

function stable(m, sv) { return P.monitorScene(m, "STABLE", sv); }

test("movement 중 check 0, stable → check 1, in-flight 중 추가 check 0", () => {
  let m = P.monitorInit(1);
  m = P.monitorScene(m, "MOVING", 1);
  assert.equal(P.monitorWantCheck(m, 10000, CFG).ok, false);
  m = P.monitorScene(m, "STABILIZING", 1);
  assert.equal(P.monitorWantCheck(m, 10000, CFG).ok, false);
  m = stable(m, 1);
  const w = P.monitorWantCheck(m, 10000, CFG);
  assert.deepEqual(w, { ok: true, reason: "scene_stable" });
  m = P.monitorStart(m, 1, 10000);
  assert.equal(m.phase, M.CHECKING);
  assert.equal(P.monitorWantCheck(m, 20000, CFG).reason, "in_flight");
});

test("분석 중 장면이 바뀌면 결과는 STALE (표시 안 함)", () => {
  let m = P.monitorStart(stable(P.monitorInit(1), 1), 7, 0);
  m = P.monitorScene(m, "MOVING", 2);                               // 컵을 다시 움직임
  const out = P.monitorResult(m, 7, { status: "COMPLETE" }, 900, CFG, 1);
  assert.equal(out.outcome, "STALE");
  assert.equal(out.m.completeCount, 0); assert.equal(out.m.lastStatus, null); assert.equal(out.m.inFlight, null);
  assert.equal(out.m.phase, M.MOVING);
});

test("Step이 바뀌면(generation) 결과는 STALE", () => {
  const m = P.monitorStart(stable(P.monitorInit(1), 1), 3, 0);
  assert.equal(P.monitorResult(m, 3, { status: "COMPLETE" }, 900, CFG, 2).outcome, "STALE");
});

test("COMPLETE 1회 → CANDIDATE, 같은 장면 2회 → COMPLETE_STABLE, 이후 추가 check 없음", () => {
  let m = stable(P.monitorInit(1), 4);
  m = P.monitorStart(m, 1, 0);
  let o = P.monitorResult(m, 1, { status: "COMPLETE" }, 800, CFG); m = o.m;
  assert.equal(o.outcome, "APPLIED"); assert.equal(m.phase, M.CANDIDATE_COMPLETE); assert.equal(m.completeCount, 1);
  assert.equal(P.monitorWantCheck(m, 1000, CFG).reason, "cooldown");
  assert.deepEqual(P.monitorWantCheck(m, 1400, CFG), { ok: true, reason: "confirm_candidate" });
  m = P.monitorStart(m, 2, 1400);
  m = P.monitorResult(m, 2, { status: "COMPLETE" }, 2200, CFG).m;
  assert.equal(m.phase, M.COMPLETE_STABLE);
  assert.equal(P.monitorWantCheck(m, 99999, CFG).reason, "complete_stable");
});

test("candidate 후 장면 변화 / INCOMPLETE / UNKNOWN / ERROR → candidate reset", () => {
  const cand = () => P.monitorResult(P.monitorStart(stable(P.monitorInit(1), 1), 1, 0), 1, { status: "COMPLETE" }, 800, CFG).m;
  let m = P.monitorScene(cand(), "MOVING", 2);
  assert.equal(m.completeCount, 0); assert.equal(m.phase, M.MOVING);
  for (const [st, ph] of [["INCOMPLETE", M.INCOMPLETE], ["UNKNOWN", M.UNKNOWN], ["CHECK_ERROR", M.ERROR]]) {
    m = P.monitorResult(P.monitorStart(cand(), 2, 1400), 2, { status: st }, 2200, CFG).m;
    assert.equal(m.completeCount, 0); assert.equal(m.phase, ph);
  }
});

test("같은 장면에서 INCOMPLETE 후에는 recheckSameSceneMs 동안 재확인 안 함 (queue 없음)", () => {
  let m = P.monitorResult(P.monitorStart(stable(P.monitorInit(1), 1), 1, 0), 1, { status: "INCOMPLETE" }, 800, CFG).m;
  assert.equal(P.monitorWantCheck(m, 2000, CFG).reason, "same_scene_wait");
  assert.deepEqual(P.monitorWantCheck(m, 4900, CFG), { ok: true, reason: "recheck_same_scene" });
  m = P.monitorScene(m, "MOVING", 2); m = stable(m, 2);
  assert.deepEqual(P.monitorWantCheck(m, 2000, CFG), { ok: true, reason: "scene_stable" });   // 새 장면이면 바로
});

test("manual Step·사진 모드·카메라 미준비·MANUAL_TRIGGER 에서는 자동 check 금지", () => {
  const ok = { checkMode: "AUTO_MONITOR", stepMode: "AUTO_CHECK", session: "s1", photo: null, camera: P.CAMERA.READY };
  assert.equal(P.autoCheckAllowed(ok), true);
  assert.equal(P.autoCheckAllowed({ ...ok, stepMode: "MANUAL" }), false);
  assert.equal(P.autoCheckAllowed({ ...ok, checkMode: "MANUAL_TRIGGER" }), false);
  assert.equal(P.autoCheckAllowed({ ...ok, photo: "data:" }), false);
  assert.equal(P.autoCheckAllowed({ ...ok, camera: P.CAMERA.STARTING }), false);
});

test("letterbox: contain 사각형 안으로만 변환 (검은 여백으로 밀리지 않음)", () => {
  const r = P.containRect(390, 400, 720, 960);                     // 세로 frame, 가로 여백
  assert.equal(r.height, 400); assert.equal(r.width, 300); assert.equal(r.x, 45); assert.equal(r.y, 0);
  assert.deepEqual(P.normToView([0, 0], r), [45, 0]);
  assert.deepEqual(P.normToView([1, 1], r), [345, 400]);
  const g = { coordinate_space: "IMAGE_NORMALIZED", frame: { width: 720, height: 960 },
              target_region: { type: "BOX", x: 0.5, y: 0.5, width: 0.25, height: 0.25 },
              detected_region: { type: "BOX", x: 0, y: 0, width: 0.1, height: 0.1 },
              arrow: { type: "ARROW", from: [0.05, 0.05], to: [0.6, 0.6] } };
  const user = P.overlayShapes(g, { width: 390, height: 400 }, { width: 720, height: 960 });
  assert.deepEqual(user.shapes.map(s => s.role), ["target"]);       // Target-Only: 일반 화면엔 물체 bbox·화살표 없음
  const o = P.overlayShapes(g, { width: 390, height: 400 }, { width: 720, height: 960 }, { debug: true, roles: ["target", "focus", "detected", "arrow"] });
  const t = o.shapes.find(s => s.role === "target");
  assert.deepEqual([t.x, t.y, t.width, t.height], [195, 200, 75, 100]);
  const d = o.shapes.find(s => s.role === "detected");
  assert.equal(d.x, 45);                                            // 왼쪽 여백(45px) 안쪽에서 시작
  assert.equal(o.shapes.find(s => s.role === "arrow").kind, "arrow");
});

test("가로 frame / 세로 container: 위아래 여백", () => {
  const r = P.containRect(390, 700, 1280, 720);
  assert.equal(r.width, 390); assert.ok(Math.abs(r.height - 219.375) < 1e-9); assert.ok(r.y > 0);
});

test("회전 등으로 분석 frame 비율 ≠ 현재 video 비율 → overlay 그리지 않음", () => {
  const g = { coordinate_space: "IMAGE_NORMALIZED", frame: { width: 720, height: 960 }, target_region: { type: "BOX", x: 0, y: 0, width: 1, height: 1 } };
  assert.equal(P.overlayShapes(g, { width: 390, height: 400 }, { width: 960, height: 720 }).reason, "aspect_mismatch");
  assert.equal(P.overlayShapes(null, { width: 1, height: 1 }, { width: 1, height: 1 }).reason, "no_guidance");
});

test("mirror로 그릴 때는 좌표도 같은 변환", () => {
  const r = P.containRect(100, 100, 100, 100);
  assert.deepEqual(P.normToView([0.2, 0.5], r, true), [80, 50]);
  const b = P.boxToView({ x: 0.1, y: 0, width: 0.2, height: 1 }, r, true);
  assert.deepEqual([Math.round(b.x), b.width], [70, 20]);
});
