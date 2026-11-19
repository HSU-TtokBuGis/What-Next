// node --test server/tests/js/target_only.test.js — Target-Only overlay · capability 버튼 · target tracking (순수 로직)
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const P = require("../../whatnext/static/performer_ui.js");
const MO = require("../../whatnext/static/motion_estimator.js");

const G = {   // 서버가 실수로 물체 bbox·화살표를 보내더라도 일반 화면은 그리지 않아야 한다
  coordinate_space: "IMAGE_NORMALIZED", frame: { width: 300, height: 400 },
  target_region: { type: "BOX", x: 0.3, y: 0.6, width: 0.3, height: 0.2 },
  focus_region: null,
  detected_region: { type: "BOX", x: 0.05, y: 0.7, width: 0.2, height: 0.2 },
  arrow: { type: "ARROW", from: [0.15, 0.8], to: [0.45, 0.7] },
};
const box = { width: 300, height: 400 };

test("일반 화면: target/focus만, 물체 bbox·화살표 없음", () => {
  const o = P.overlayShapes(G, box, box);
  assert.deepEqual(o.shapes.map(s => s.role), ["target"]);
  const o2 = P.overlayShapes(G, box, box, { roles: ["target", "focus", "detected", "arrow"] });   // tracking roles를 넘겨도
  assert.deepEqual(o2.shapes.map(s => s.role), ["target"]);
});

test("debug 화면에서만 raw 도형 허용", () => {
  const o = P.overlayShapes(G, box, box, { debug: true, roles: ["target", "detected", "arrow"] });
  assert.deepEqual(o.shapes.map(s => s.role).sort(), ["arrow", "detected", "target"]);
});

test("target 없음 (영역 미확보) → 아무것도 그리지 않음", () => {
  const o = P.overlayShapes({ ...G, target_region: null }, box, box);
  assert.equal(o.shapes.length, 0);
});

test("capability별 확인 버튼 의미 (trigger mode와 무관)", () => {
  assert.equal(P.confirmButton({ capability: "AUTO_VERIFY" }), null);
  assert.equal(P.confirmButton({ capability: "ASSISTED_MANUAL" }).label, "완료 기준 확인");
  assert.equal(P.confirmButton({ capability: "MANUAL_ONLY" }).label, "확인했어요");
  assert.equal(P.confirmButton({ capability: "AI_ASSIST" }).label, "직접 확인했어요");
  for (const mode of ["MANUAL_TRIGGER", "STRICT_AUTO", "HANDHELD_AUTO"]) {
    // MANUAL Step(ASSISTED/MANUAL_ONLY)은 어떤 trigger mode에서도 자동 check 없음
    assert.equal(P.autoCheckAllowed({ checkMode: mode, stepMode: "MANUAL", session: "s", photo: null, camera: P.CAMERA.READY }), false);
  }
});

test("작은 손떨림: target 영역이 카메라 이동만큼 따라감 / 작업물 이동 중에도 target은 유지", () => {
  const ref = { trackId: 1, camPos: [0, 0], w: 108, h: 144 };
  const tr = MO.overlayTracking(ref, { cls: "HANDHELD_OK", trackId: 1, camPos: [2.16, -1.44], w: 108, h: 144 });
  const o = P.overlayShapes(G, box, box, { offset: tr.offset, roles: tr.roles });
  assert.ok(Math.abs(o.shapes[0].x - (0.32 * 300)) < 1e-6 && Math.abs(o.shapes[0].y - (0.59 * 400)) < 1e-6);
  const m = MO.overlayTracking(ref, { cls: "MANIPULATION", trackId: 1, camPos: [0, 0], w: 108, h: 144 });
  assert.deepEqual(P.overlayShapes(G, box, box, { offset: m.offset, roles: m.roles }).shapes.map(s => s.role), ["target"]);
});

test("큰 카메라 이동·추적 실패 → target 숨김 (재확보 대상)", () => {
  const ref = { trackId: 1, camPos: [0, 0], w: 108, h: 144 };
  for (const now of [{ cls: "LARGE_CAMERA_MOVE", trackId: 2, camPos: [0, 0], w: 108, h: 144 },
                     { cls: "HANDHELD_OK", trackId: 2, camPos: [0, 0], w: 108, h: 144 },
                     { cls: "HANDHELD_OK", trackId: 1, camPos: [30, 0], w: 108, h: 144 }]) {
    const tr = MO.overlayTracking(ref, now);
    assert.equal(tr.mode, "hide");
    assert.equal(P.overlayShapes(G, box, box, { hide: "tracking_" + tr.reason }).shapes.length, 0);
  }
});
