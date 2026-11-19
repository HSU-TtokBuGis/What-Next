// node --test server/tests/js   (Node 내장 test runner, 설치 없음)
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const P = require("../../whatnext/static/performer_ui.js");
const C = P.CAMERA;

test("camera support: insecure context / no mediaDevices → UNAVAILABLE (앱은 계속)", () => {
  assert.equal(P.cameraSupport({ isSecureContext: false, navigator: {} }).state, C.UNAVAILABLE);
  assert.equal(P.cameraSupport({ isSecureContext: true, navigator: {} }).reason, "no_media_devices");
  assert.equal(P.cameraSupport({ isSecureContext: true, navigator: { mediaDevices: { getUserMedia() {} } } }).ok, true);
  assert.equal(P.cameraSupport(undefined).ok, false);
});

test("getUserMedia 오류 분류 — AI CHECK_ERROR와 별개의 CAMERA_* 상태", () => {
  assert.equal(P.classifyCameraError({ name: "NotAllowedError" }), C.PERMISSION_DENIED);
  assert.equal(P.classifyCameraError({ name: "SecurityError" }), C.PERMISSION_DENIED);
  assert.equal(P.classifyCameraError({ name: "NotFoundError" }), C.UNAVAILABLE);
  assert.equal(P.classifyCameraError({ name: "NotReadableError" }), C.UNAVAILABLE);
  assert.equal(P.classifyCameraError({ name: "AbortError" }), C.ERROR);
  assert.equal(P.classifyCameraError(null), C.ERROR);
  for (const s of Object.values(C)) assert.ok(s.startsWith("CAMERA_"));
  for (const s of [C.PERMISSION_DENIED, C.UNAVAILABLE, C.ERROR]) assert.ok(P.CAMERA_TEXT[s].action);  // 재시도 버튼
});

test("후면 카메라 선호, 과도한 해상도 요구 없음", () => {
  const c = P.cameraConstraints();
  assert.deepEqual(c.video.facingMode, { ideal: "environment" });
  assert.equal(c.audio, false);
  assert.ok(c.video.width.ideal <= 1920 && !c.video.width.exact && !c.video.width.min);
});

test("stream 재시작 판단 (background 복귀)", () => {
  const live = { active: true, getVideoTracks: () => [{ readyState: "live" }] };
  const ended = { active: true, getVideoTracks: () => [{ readyState: "ended" }] };
  assert.equal(P.streamNeedsRestart(live), false);
  assert.equal(P.streamNeedsRestart(ended), true);
  assert.equal(P.streamNeedsRestart({ active: false, getVideoTracks: () => [] }), true);
  assert.equal(P.streamNeedsRestart(null), true);
});

test("capture는 전체 frame (crop 없음), 긴 변만 축소, 비율 유지", () => {
  assert.deepEqual(P.captureSize(1280, 720, 1920), { width: 1280, height: 720, scale: 1, crop: false });
  const s = P.captureSize(4032, 3024, 1920);
  assert.equal(s.width, 1920); assert.equal(s.height, 1440); assert.equal(s.crop, false);
  assert.equal(P.captureSize(0, 0), null);
});

test("[상태 확인] gate: 중복 요청·manual Step·frame source 없음 차단", () => {
  const base = { mode: "AUTO_CHECK", camera: C.READY, checkInFlight: false, photo: null };
  assert.equal(P.canCheck(base).ok, true);
  assert.equal(P.canCheck({ ...base, checkInFlight: true }).reason, "in_flight");
  assert.equal(P.canCheck({ ...base, mode: "MANUAL" }).reason, "manual_step");
  assert.equal(P.canCheck({ ...base, camera: C.PERMISSION_DENIED }).reason, "no_frame_source");
  assert.equal(P.canCheck({ ...base, camera: C.PERMISSION_DENIED, photo: "data:..." }).ok, true);  // 사진 fallback
});

test("[다음] gate: 확인 완료면 바로, 아니면 1회 안내 후 두 번째 탭에 이동 (막지 않음)", () => {
  const now = 100000;
  assert.equal(P.nextGate({ mode: "AUTO_CHECK", lastResult: { status: "COMPLETE" } }, now).action, "move");
  for (const st of ["INCOMPLETE", "UNKNOWN", "CHECK_ERROR"]) {
    assert.equal(P.nextGate({ mode: "AUTO_CHECK", lastResult: { status: st } }, now).action, "confirm");
  }
  const m = P.nextGate({ mode: "MANUAL", manualConfirmed: false }, now);
  assert.equal(m.action, "confirm"); assert.match(m.message, /직접 확인/);
  assert.equal(P.nextGate({ mode: "MANUAL", manualConfirmed: true }, now).action, "move");
  assert.equal(P.nextGate({ mode: "MANUAL", manualConfirmed: false, pendingNextAt: now - 1000 }, now).action, "move");
  assert.equal(P.nextGate({ mode: "MANUAL", manualConfirmed: false, pendingNextAt: now - 9000 }, now).action, "confirm");
  assert.equal(P.nextGate({ mode: "MANUAL", isLast: true }, now).action, "none");
  // AI_ASSIST: AI가 확신하지 못해도 사용자가 직접 확인하면 바로 이동
  assert.equal(P.nextGate({ mode: "AUTO_CHECK", lastResult: { status: "UNKNOWN" }, manualConfirmed: true }, now).action, "move");
});

test("결과 card: 서버 status 그대로, 자동 이동 없음, 재확인은 C 외", () => {
  const r = P.resultCard({ status: "UNKNOWN", reason: "x", latency_ms: 850, ui: { tone: "neutral", title: "t", message: "m" } });
  assert.equal(r.status, "UNKNOWN"); assert.equal(r.recheck, true); assert.equal(r.autoAdvance, false);
  assert.equal(P.resultCard({ status: "COMPLETE", ui: {} }).recheck, false);
  assert.equal(P.resultCard(null), null);
});

test("Visual Target: 좌표 없으면 의미 안내만, 가짜 박스 없음", () => {
  const g = P.targetGuide({ visual_target: { name: "헤드", where: "머신 상단" } });
  assert.equal(g.chip, "👁 지금 볼 곳: 머신 상단의 헤드"); assert.equal(g.overlayBox, null);
  assert.equal(P.targetGuide({ visual_target: null }), null);
  assert.equal(P.stepMode({ step: { visual_check: { available: true } } }), "AUTO_CHECK");
  assert.equal(P.stepMode({ step: { visual_check: { available: false } } }), "MANUAL");
});
