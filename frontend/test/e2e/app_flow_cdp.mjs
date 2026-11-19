// 앱 전체 흐름 조작 (CDP, 의존성 없음 — Node 22+ 내장 WebSocket)
// 수행자: 역할 선택 → 장비 선택 → 레슨 소개 → (배우기 → 해보기 → 통과/다시·직접) × 모든 Step → 완료 → 보관함·보낸 도움 요청
// 전수자: 역할 바꾸기 → 내 작업 → 초안 검토(경고·수정·승인) → 받은 도움 요청 답변 → 새 작업 화면
import { writeFileSync } from "node:fs";
import { Buffer } from "node:buffer";
import { join } from "node:path";

const [dbg, appUrl, out] = process.argv.slice(2);
const log = [], errors = [];
const say = (...a) => { const s = a.join(" "); log.push(s); console.log(s); };

const targets = await (await fetch(`http://127.0.0.1:${dbg}/json/list`)).json();
const page = targets.find(t => t.type === "page");
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise(r => ws.addEventListener("open", r, { once: true }));
let id = 0; const pending = new Map();
ws.addEventListener("message", ev => {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  if (m.method === "Network.loadingFailed") log.push("loadingFailed: " + JSON.stringify(m.params).slice(0, 300));
  if (m.method === "Network.responseReceived" && m.params.response.status >= 400) log.push("http " + m.params.response.status + " " + m.params.response.url.slice(0, 200));
  if (m.method === "Runtime.exceptionThrown") errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
  if (m.method === "Runtime.consoleAPICalled" && m.params.type === "warning") log.push("console.warn: " + m.params.args.map(a => a.value ?? a.description ?? "").join(" ").slice(0, 300));
  if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") {
    const t = m.params.args.map(a => a.value ?? a.description ?? "").join(" ");
    if (!/Download the React DevTools|was not wrapped in act|ExperimentalWarning/.test(t)) errors.push("console.error: " + t.slice(0, 300));
  }
});
const send = (method, params = {}) => new Promise(r => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async expr => { const r = await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true }); return r.result?.result?.value; };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const q = tid => `document.querySelector('[data-testid="${tid}"]')`;
const has = tid => ev(`!!${q(tid)}`);
async function waitFor(cond, timeout = 15000, label = cond) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeout) { if (await ev(cond)) return true; await sleep(200); }
  throw new Error("시간 초과: " + label);
}
const waitTid = (tid, timeout) => waitFor(`!!${q(tid)}`, timeout, tid);
const waitText = (text, timeout) => waitFor(`document.body.innerText.includes(${JSON.stringify(text)})`, timeout, text);
async function click(tid, index = 0) {
  const r = await ev(`(() => { const e = document.querySelectorAll('[data-testid="${tid}"]')[${index}]; if (!e) return null; e.scrollIntoView({block:"center"}); const b = e.getBoundingClientRect(); return [b.x + b.width/2, b.y + b.height/2]; })()`);
  if (!r) throw new Error("없는 요소: " + tid);
  for (const type of ["mousePressed", "mouseReleased"]) await send("Input.dispatchMouseEvent", { type, x: r[0], y: r[1], button: "left", clickCount: 1 });
  await sleep(250);
}
async function type(tid, text) {
  await ev(`(() => { const e = ${q(tid)}; e.focus(); e.select && e.select(); })()`);
  await send("Input.insertText", { text });
  await sleep(150);
}
let shot = 0;
async function snap(name) {
  const r = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(join(out, `${String(++shot).padStart(2, "0")}_${name}.png`), Buffer.from(r.result.data, "base64"));
}
const text = tid => ev(`(${q(tid)} || {}).innerText || ""`);

await send("Runtime.enable"); await send("Page.enable"); await send("Network.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
await send("Emulation.setTouchEmulationEnabled", { enabled: false });
await send("Page.navigate", { url: appUrl });

const result = { steps: [], ok: false };
try {
  /* ---------- 시작 ---------- */
  await waitText("작업을 함께 해결해요", 20000); await snap("splash");
  await waitTid("role-performer", 20000); await snap("role_select");
  await click("role-performer"); await click("role-start");
  /* ---------- 수행자: 장비 선택 ---------- */
  await waitTid("equip-card", 15000); await snap("performer_equip");
  await click("equip-card"); await waitTid("lesson-card"); await snap("equip_works");
  await click("lesson-card"); await waitTid("intro-start", 15000); await sleep(800); await snap("lesson_intro");
  await click("intro-start");
  /* ---------- 레슨: Step마다 ---------- */
  let n = 0, qaDone = false, bookmarked = false;
  for (; n < 12; n++) {
    await waitTid("learn-go", 20000);
    const no = await text("learn-no"), instr = await text("learn-instr");
    const media = (await has("demo-clip")) ? "clip" : (await has("before-after")) ? "photos" : "none";
    if (n === 0) { await sleep(1500); await snap("learn"); }
    if (!bookmarked) { await click("bookmark"); await waitTid("toast", 5000); bookmarked = true; await snap("bookmark_toast"); }
    if (!qaDone) {                                  // 질문 시트: 추천 질문 → 답 → [도움 요청]
      await click("learn-ask"); await waitTid("qa-sheet", 5000); await sleep(400);
      await type("qa-input", "지금 뭐 해야 돼요?"); await click("qa-send");          // 진행 질문 = AI 즉답 (fast path)
      await waitFor(`!!document.querySelector('[data-testid="qa-answer-text"]')`, 30000, "qa answer");
      await sleep(400); await snap("qa_answer");
      if (await has("qa-escalate")) { await click("qa-escalate"); await waitText("전수자에게 전달됨", 10000); await snap("qa_escalated"); }
      else if (await ev(`document.body.innerText.includes("전수자에게 전달됨")`)) await snap("qa_escalated");
      if (await has("qa-save")) { await click("qa-save"); await sleep(600); }
      await click("qa-close"); await sleep(500); qaDone = true;
    }
    await click("learn-go");
    await waitTid("try-view", 10000);
    const t0 = Date.now(); let outcome = null, statuses = new Set(), boxSeen = false;
    // 자동 확인 통과를 잠깐 기다리고(홀수 Step), 아니면 [다 했어요]
    while (Date.now() - t0 < 9000) {
      statuses.add(await text("status-text")); boxSeen = boxSeen || await has("target-box");
      if (await has("pass-body")) { outcome = "auto_pass"; break; }
      await sleep(300);
    }
    if (n === 0) await snap("try");
    if (!outcome) {
      await click("try-done");
      await waitFor(`!!${q("pass-body")} || !!${q("check-title")}`, 25000, "claim result");
      outcome = (await has("pass-body")) ? "claim_pass" : "sheet:" + (await text("check-title"));
    }
    await sleep(500);                               // 시트가 다 올라온 뒤 누른다 (애니메이션 220 ms)
    if (await has("pass-body")) {
      if (!result.passShot) { await snap("pass_sheet"); result.passShot = true; }
      await click("pass-next");
    } else {
      if (!result.checkShot) { await snap("check_sheet"); result.checkShot = true; }
      await click("check-self"); await waitTid("pass-body", 10000); await sleep(400);
      if (!result.selfShot) { await snap("pass_self"); result.selfShot = true; }
      await click("pass-next");
    }
    result.steps.push({ no, instr, media, outcome, statuses: [...statuses].filter(Boolean), boxSeen });
    say(`[${no}] ${instr} | ${media} | ${outcome} | 여기 ${boxSeen} | ${[...statuses].filter(Boolean).join(" / ")}`);
    await sleep(600);
    if (await has("done-title")) break;
  }
  await waitTid("done-title", 15000); await sleep(500); await snap("lesson_done");
  result.doneStats = await ev(`[...document.querySelectorAll('[data-testid="done-stat"]')].map(e => e.innerText.replace(/\\n/g, " "))`);
  /* ---------- 보관함 · 보낸 도움 요청 ---------- */
  await click("done-home"); await waitTid("tab-library", 10000);
  await click("tab-library"); await waitTid("bookmark-item", 10000); await snap("library_bookmarks");
  await click("toptab-qa"); await sleep(800); result.savedAnswers = await ev(`document.querySelectorAll('[data-testid="saved-answer"]').length`); await snap("library_qa");
  await click("tab-sent"); await sleep(1200); result.sent = await ev(`document.querySelectorAll('[data-testid="sent-request"]').length`); await snap("sent_requests");
  // 북마크에서 이어 하기
  await click("tab-library"); await waitTid("bookmark-item", 10000); await click("bookmark-item"); await waitTid("learn-go", 15000);
  result.resumeAt = await text("learn-no"); await click("lesson-quit"); await waitTid("dialog", 5000); await snap("quit_dialog"); await click("dialog-confirm");
  /* ---------- 전수자 ---------- */
  await waitTid("open-settings", 10000); await click("open-settings"); await waitTid("settings-role", 5000); await click("settings-role");
  await waitTid("work-card", 15000); await snap("expert_works");
  result.works = await ev(`[...document.querySelectorAll('[data-testid="work-card"]')].map(e => e.innerText.replace(/\\n/g, " | "))`);
  const draftIdx = await ev(`[...document.querySelectorAll('[data-testid="work-card"]')].findIndex(e => e.innerText.includes("검토 대기"))`);
  await click("work-card", draftIdx); await waitTid("review-step", 15000); await sleep(800); await snap("draft_review");
  // 완료 기준에 조건 두 개를 넣으면 서버가 경고(MULTI)를 돌려준다
  await click("review-edit", 0); await waitTid("edit-sheet", 5000); await sleep(400);
  await ev(`(() => { const e = ${q("edit-crit")}; e.focus(); e.select(); })()`);
  await send("Input.insertText", { text: "케이스가 열려 있으며 이어폰이 보인다." });
  await click("edit-save"); await waitFor(`!${q("edit-sheet")}`, 10000, "edit close"); await waitTid("review-lint", 10000); await sleep(600);
  await snap("draft_lint");
  result.lintBefore = await ev(`document.querySelectorAll('[data-testid="review-lint"]').length`);
  result.footBefore = await text("review-foot");
  // 경고가 있으면 [완료 기준 수정하기] → 수정 시트 → 기준 하나로 저장. 모두 고칠 때까지
  for (let k = 0; k < 10 && (await text("review-foot")).includes("수정해"); k++) {
    await click("review-approve"); await waitTid("edit-sheet", 5000); if (k === 0) { await sleep(500); await snap("edit_sheet"); }
    await ev(`(() => { const e = ${q("edit-crit")}; e.focus(); e.select(); })()`);
    await send("Input.insertText", { text: "대상 부품이 제자리에 놓여 있다." });
    await click("edit-save"); await waitFor(`!${q("edit-sheet")}`, 10000, "edit close"); await sleep(800);
  }
  result.footAfter = await text("review-foot"); await snap("draft_fixed");
  await click("review-approve"); await waitTid("work-card", 60000); await sleep(800); await snap("expert_after_approve");
  result.worksAfter = await ev(`[...document.querySelectorAll('[data-testid="work-card"]')].map(e => e.innerText.replace(/\\n/g, " | "))`);
  // 받은 도움 요청 → 답변
  await click("tab-help"); await sleep(1500); await snap("help_requests");
  result.helpCount = await ev(`document.querySelectorAll('[data-testid="help-request"]').length`);
  if (result.helpCount) {
    await click("help-request"); await waitTid("answer-input", 5000); await type("answer-input", "케이스 뚜껑을 끝까지 열면 돼요.");
    await snap("answer_sheet"); await click("answer-send"); await sleep(1500);
    result.helpAfter = await ev(`document.querySelectorAll('[data-testid="help-request"]').length`);
  }
  // 새 작업 화면 (입력 전 버튼 비활성)
  await click("tab-new"); await waitTid("new-title", 5000); await type("new-title", "버즈 케이스 충전"); await type("new-equip", "갤럭시 버즈"); await snap("new_work");
  // 수행자로 돌아가 '보낸 도움 요청'에 전수자 답이 보이는지
  await click("open-settings"); await waitTid("settings-role", 5000); await click("settings-role");
  await waitTid("tab-sent", 10000); await click("tab-sent"); await sleep(1500); await snap("sent_answered");
  result.sentAnswered = await ev(`document.body.innerText.includes("답변 완료")`);
  result.ok = true;
} catch (e) {
  say("실패:", e.message); await snap("failure").catch(() => {});
  say("진단:", await ev(`JSON.stringify({fonts: [...document.fonts].map(f => f.family + ":" + f.status), body: document.body.innerText.slice(0, 300)})`));
  result.error = e.message;
}
result.errors = errors;
writeFileSync(join(out, "flow.json"), JSON.stringify({ ...result, log }, null, 1));
say(JSON.stringify({ ok: result.ok, steps: result.steps.length, doneStats: result.doneStats, savedAnswers: result.savedAnswers, sent: result.sent, resumeAt: result.resumeAt,
  works: result.works, lintBefore: result.lintBefore, footBefore: result.footBefore, footAfter: result.footAfter, worksAfter: result.worksAfter,
  helpCount: result.helpCount, helpAfter: result.helpAfter, sentAnswered: result.sentAnswered, errors }, null, 1));
ws.close();
process.exit(result.ok && !errors.length ? 0 : 1);
