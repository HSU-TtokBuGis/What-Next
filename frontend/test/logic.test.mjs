import { test } from "node:test";
import assert from "node:assert/strict";
import jpeg from "jpeg-js";
import { Buffer } from "node:buffer";
import * as L from "../src/logic/lesson.js";
import * as O from "../src/logic/overlay.js";
import * as F from "../src/logic/frames.js";
import * as W from "../src/logic/works.js";

const AI_STEP = { capability: "AI_ASSIST", visual_check: { available: true }, reference_image_url: "/r.jpg", completion_criteria: ["뚜껑이 열려 있다."] };
const ASSIST_STEP = { capability: "ASSISTED_MANUAL", visual_check: { available: false }, reference_image_url: "/r.jpg", completion_criteria: ["링이 붙어 있다."] };
const MANUAL_STEP = { capability: "MANUAL_ONLY", visual_check: { available: false } };

test("Step 종류: AI 확인 · 참고 의견 · 직접", () => {
  assert.equal(L.checkable(AI_STEP), true);
  assert.equal(L.assistable(ASSIST_STEP), true);
  assert.equal(L.needsBaseline(AI_STEP) && L.needsBaseline(ASSIST_STEP), true);
  assert.equal(L.needsBaseline(MANUAL_STEP), false);
  assert.equal(L.windowFrames({ window: { seconds: 20 } }), 40);
});

test("상태 알약: 서버 값 → Figma 문구·막대 (backend_contract 규칙)", () => {
  assert.deepEqual([L.meterFromResult({ status: "COMPLETE" }).level, L.meterFromResult({ status: "COMPLETE" }).text], [0.9, "거의 됐어요! 그대로 잠깐만요"]);
  assert.equal(L.meterFromResult({ status: "NOT_CONFIRMED", evidence: { rule: "complete_low_probability" } }).level, 0.7);
  assert.equal(L.meterFromResult({ status: "NOT_CONFIRMED", evidence: { choice: "in_progress" } }).text, "진행 중이에요");
  assert.equal(L.meterFromResult({ status: "NOT_CONFIRMED", evidence: { selfcal: { rule: "selfcal_no_change" } } }).level, 0.12);
  const t = L.meterFromResult({ status: "UNKNOWN", evidence: { rule: "no_target" } });
  assert.deepEqual([t.tone, t.level], ["warn", 0.1]);
  assert.equal(L.meterFromResult({ status: "MANUAL", assist: { similar: true } }).level, 0.85);
  assert.equal(L.meterFromResult({ status: "UNKNOWN" }).text, "AI가 지켜보고 있어요");
});

test("통과는 서버 confirmed만 따른다", () => {
  assert.equal(L.isConfirmed({ status: "COMPLETE", confirmed: false }, { claim: false, consec: 5 }), false);
  assert.equal(L.isConfirmed({ status: "NOT_CONFIRMED", confirmed: true }, { claim: true, consec: 0 }), true);
  assert.equal(L.isConfirmed({ status: "COMPLETE" }, { claim: false, consec: 1 }), false);         // 예전 서버: 연속 2회
  assert.equal(L.isConfirmed({ status: "COMPLETE" }, { claim: true, consec: 0 }), true);
});

test("[다 했어요] 결과 시트 3종 + 통과", () => {
  assert.equal(L.claimOutcome(AI_STEP, { confirmed: true }).kind, "pass");
  const nc = L.claimOutcome(AI_STEP, { status: "NOT_CONFIRMED", confirmed: false, hint: { code: "NO_CHANGE", message: "작업 전 화면과 거의 같아요." } });
  assert.deepEqual([nc.kind, nc.variant, nc.message], ["retry", "nochange", "작업 전 화면과 거의 같아요."]);
  const un = L.claimOutcome(AI_STEP, { status: "NOT_CONFIRMED", confirmed: false });
  assert.deepEqual([un.kind, un.variant, un.selfLabel], ["retry", "unconfirmed", "맞게 했어요 (직접 확인)"]);
  const d = L.claimOutcome(ASSIST_STEP, { status: "MANUAL", assist: { similar: true } });
  assert.deepEqual([d.kind, d.variant, d.aiSimilar, d.message], ["self", "direct", true, "링이 붙어 있다."]);
  assert.equal(L.claimOutcome(MANUAL_STEP, null).variant, "direct");
  assert.equal(L.claimOutcome(AI_STEP, null, new Error("x")).kind, "retry");
});

test("통과 시트·진행 막대·완료 통계", () => {
  assert.equal(L.passSheet({ is_last: false, step_index: 1 }, "ai", "기존 필라멘트 제거").next, "다음: 3단계 · 기존 필라멘트 제거");
  assert.deepEqual(Object.values(L.passSheet({ is_last: true, step_index: 7 }, "self")), ["마지막 단계도 해냈어요!", "✓ 직접 확인", "모든 단계를 마쳤어요", "결과 보기"]);
  assert.deepEqual(L.progressSegments(4, 1, "try"), [1, 2 / 3, 0, 0]);
  const s = L.lessonSummary([{ kind: "ai" }, { kind: "self" }, { kind: "ai" }], 0, 248000);
  assert.deepEqual([s.done, s.ai, s.clock], [3, 2, "4:08"]);
});

test("질문 출처 칩·근거 영상", () => {
  assert.equal(L.sourceChip({ status: "NEEDS_EXPERT" }).label, "전수자에게 전달됨");
  assert.equal(L.sourceChip({ status: "ANSWERED", source: "expert_qna" }).label, "전수자 답변");
  assert.equal(L.sourceChip({ status: "ANSWERED", source: "expert_video", sources: [{ kind: "speech" }] }).label, "전수자 영상");
  assert.equal(L.sourceChip({ status: "ANSWERED", source: "fast_path", intent: "done" }).label, "레슨 안내");
  assert.equal(L.sourceChip({ status: "ANSWERED", source: "fast_path", intent: "next" }).label, "작업 순서 안내");
  assert.equal(L.answerClip({ clip: { start: 12.2, end: 18, url: "/c.mp4" } }).label, "▶ 전수자 영상 보기 (12~18초)");
  assert.equal(L.answerClip({ related: { clip: { start: 1, end: 3, url: "/r.mp4" } } }).url, "/r.mp4");
  assert.equal(L.learnNotes({ cautions: [{ text: "뜨거워요", origin: "manual" }] })[0].label, "주의 · 설명서");
});

test("'여기' 상자: 정밀 방법은 바로, dino_patch는 두 번 연속", () => {
  const box = { x: 0.2, y: 0.2, width: 0.3, height: 0.3 };
  const r1 = O.nextOverlay({ guidance: { target_region: box }, match: { method: "dino_patch" } }, { overlay: null, lastBox: null, miss: 0 });
  assert.equal(r1.overlay, null);
  const r2 = O.nextOverlay({ guidance: { target_region: { ...box, x: 0.22 } }, match: { method: "dino_patch" } }, r1);
  assert.ok(r2.overlay && r2.fresh);
  const r3 = O.nextOverlay({ guidance: { target_region: box }, match: { method: "object_match" } }, { overlay: null, lastBox: null, miss: 0 });
  assert.ok(r3.overlay);
  const r4 = O.nextOverlay({ guidance: { target_region: null } }, r3);
  assert.deepEqual([r4.overlay, r4.miss], [null, 1]);                         // 못 찾으면 숨긴다 (learn.html과 같음)
  const rc = O.coverRect({ x: 0.5, y: 0, width: 0.5, height: 1 }, 1280, 720, 360, 800);   // 가로 영상을 세로 화면에 cover
  assert.ok(Math.abs(rc.top) < 1e-9 && Math.abs(rc.height - 800) < 1e-9);
  assert.ok(Math.abs(rc.width - 711.11) < 0.1);
});

test("프레임: base64 JPEG → 회색 화면, 멈춤 판단", () => {
  const w = 16, h = 12, data = Buffer.alloc(w * h * 4, 128);
  const b64 = "data:image/jpeg;base64," + jpeg.encode({ data, width: w, height: h }, 90).data.toString("base64");
  const a = F.grayFromJpeg(b64);
  assert.deepEqual([a.w, a.h], [w, h]);
  assert.ok(Math.abs(a.g[0] - 128) < 3);
  assert.equal(F.meanDiff(a, a), 0);
  assert.equal(F.updateStillness(0, 0.01, 1000), 1000);
  assert.equal(F.updateStillness(1000, 0.01, 1500), 1000);
  assert.equal(F.updateStillness(1000, 0.2, 1600), 0);
  assert.deepEqual([...F.b64ToBytes(Buffer.from([1, 2, 250]).toString("base64"))], [1, 2, 250]);
});

test("내 작업 칩·초안 검토 경고·skill_id", () => {
  assert.deepEqual(W.workChip({ status: "analyzing", progress: 65 }), { label: "AI 분석 중", tone: "soft", right: "65%" });
  assert.equal(W.workChip({ status: "failed" }).right, "다시 분석 ›");
  assert.equal(W.worksSummary([{ status: "analyzing" }, { status: "approved" }, { status: "review" }]), "전체 작업 3 · 분석 중 1");
  assert.deepEqual(W.lintLines({ lint: [{ code: "MULTI" }] }), ["조건이 여러 개예요 — 변화 하나만 남기세요"]);
  assert.equal(W.reviewFooter([{ lint: [{ code: "MULTI" }] }, { lint: [] }]).text, "2단계 · 완료 기준 1개를 수정해 주세요");
  assert.match(W.makeSkillId(1700000000000, 0.5), /^[a-z0-9][a-z0-9_]{1,40}$/);
  assert.equal(W.mmss(84), "01:24");
  assert.deepEqual(W.groupByEquipment([{ equipment: "A" }, { equipment: "A" }, {}]).map(g => g.skills.length), [2, 1]);
});

test("기존 추적 코드(motion_estimator) 재사용: 이동 추정", async () => {
  const M = (await import("../src/logic/motion_estimator.js")).default;
  const w = 64, h = 48, a = new Float32Array(w * h), b = new Float32Array(w * h); let seed = 7;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { seed = (seed * 1103515245 + 12345) % 2147483648; a[y * w + x] = seed % 256; }
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const sx = Math.min(w - 1, Math.max(0, x - 3)); b[y * w + x] = a[y * w + sx]; }
  const r = M.estimateShift(a, b, w, h, { coarseSearch: 6 });
  assert.ok(Math.abs(r.sx - 3) <= 1, JSON.stringify(r));
});
