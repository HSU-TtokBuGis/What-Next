// server UI flow (headless Chrome + CDP, Node 22 내장 WebSocket): 수행자 화면 → 작업 시작 → 카메라 → 질문 → 전수자 화면.
//   node branch_flow_cdp.js <debugPort> <baseUrl> <outDir>
// JS 예외(Runtime.exceptionThrown)와 console.error를 모아 실패로 보고한다. 화면 screenshot을 남긴다.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const [port, base, outDir] = process.argv.slice(2);
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function open(url) {
  const tgt = await (await fetch(`http://127.0.0.1:${port}/json/new?${encodeURIComponent(url)}`, { method: "PUT" })).json();
  const ws = new WebSocket(tgt.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let id = 0; const pending = new Map(), errors = [];
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
    if (m.method === "Runtime.exceptionThrown") errors.push("exception: " + JSON.stringify(m.params.exceptionDetails).slice(0, 400));
    if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") errors.push("console.error: " + JSON.stringify(m.params.args).slice(0, 300));
  };
  const send = (method, params = {}) => new Promise(res => { const i = ++id; pending.set(i, res); ws.send(JSON.stringify({ id: i, method, params })); });
  await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
  const ev = async expr => { const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true });
                             return r.result && r.result.result ? r.result.result.value : undefined; };
  const until = async (expr, ms = 20000) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (await ev(`!!(${expr})`)) return true; await sleep(200); } throw new Error("timeout: " + expr); };
  const shot = async name => { const s = await send("Page.captureScreenshot", { format: "png" }); fs.writeFileSync(path.join(outDir, name), Buffer.from(s.result.data, "base64")); };
  return { ws, send, ev, until, shot, errors };
}

async function main() {
  const report = { steps: [] };
  const p = await open(base + "/demo");
  await p.until(`document.querySelectorAll("#skill option").length > 0`);
  report.steps.push("home: skills=" + await p.ev(`[...document.querySelectorAll("#skill option")].map(o => o.value).join(",")`));
  await p.shot("1_home.png");
  await p.ev(`document.getElementById("start").click()`);
  await p.until(`!document.getElementById("intro").classList.contains("hidden")`);
  await p.ev(`document.getElementById("camStart").click()`);
  await p.until(`window.__whatnext.camera === "CAMERA_READY"`);
  report.steps.push("camera ready, checkMode=" + await p.ev(`window.__whatnext.checkMode`));
  await sleep(1500);
  await p.shot("2_step1.png");
  await p.ev(`document.getElementById("qaInput").value = "레버는 어느 방향으로 돌려야 열려요?"; document.getElementById("qaAsk").click()`);
  await p.until(`document.querySelectorAll("#qaLog .a").length >= 1`);
  await p.ev(`document.getElementById("qaInput").value = "물통은 어디에 있어요?"; document.getElementById("qaAsk").click()`);
  await p.until(`document.querySelectorAll("#qaLog .a").length >= 2`);
  report.steps.push("qa: " + await p.ev(`[...document.querySelectorAll("#qaLog .a")].map(e => e.textContent.slice(0, 60)).join(" | ")`));
  await p.ev(`document.querySelector(".panel").scrollTop = 9999`);
  await p.shot("3_qa.png");
  // 직접 확인 버튼(AI_ASSIST/ASSISTED) 존재 여부 + 다음 Step 이동
  await p.ev(`document.getElementById("next").click()`); await sleep(300); await p.ev(`document.getElementById("next").click()`);
  await p.until(`window.__whatnext.view && window.__whatnext.view.step_index === 1`);
  report.steps.push("step2 capability=" + await p.ev(`window.__whatnext.view.step.capability`) +
                    " manualVisible=" + await p.ev(`!document.getElementById("manualActions").classList.contains("hidden")`));
  await p.shot("4_step2.png");
  // 전수자 시점 PiP: 시작 전 장면 → [완료] 전환 → 접기/펼치기
  const q = await open(base + "/demo");
  await q.until(`[...document.querySelectorAll("#skill option")].some(o => o.value === "nespresso_auto")`);
  await q.ev(`document.getElementById("skill").value = "nespresso_auto"; document.getElementById("start").click()`);
  await q.until(`!document.getElementById("intro").classList.contains("hidden")`);
  await q.ev(`document.getElementById("camStart").click()`);
  await q.until(`window.__whatnext.camera === "CAMERA_READY"`);
  await q.until(`!document.getElementById("pip").classList.contains("hidden") && document.getElementById("pipImg").complete && document.getElementById("pipImg").naturalWidth > 0`);
  const pipBefore = await q.ev(`document.getElementById("pipImg").getAttribute("src")`);
  await sleep(500); await q.shot("7_pip_before.png");
  await q.ev(`document.getElementById("pipDone").click()`);
  const pipDone = await q.ev(`document.getElementById("pipImg").getAttribute("src")`);
  await q.ev(`document.getElementById("pipImg").click()`); await sleep(400); await q.shot("8_pip_complete_big.png");
  await q.ev(`document.getElementById("pipMin").click()`);
  const tabShown = await q.ev(`!document.getElementById("pipTab").classList.contains("hidden") && document.getElementById("pip").classList.contains("hidden")`);
  await q.ev(`document.getElementById("pipTab").click()`);
  report.steps.push(`pip: before=${pipBefore} complete=${pipDone} minimize=${tabShown}`);
  if (!/before\.jpg$/.test(pipBefore) || !/reference\.jpg$/.test(pipDone) || !tabShown) throw new Error("PiP 동작 실패");
  // 작업 위치 영역 (9라운드): 전수자가 확인한 영역이 수행자 화면에 상자로 (찾지 못하면 그리지 않음 — 실패 아님)
  let tgt = null;
  try { await q.until(`window.__whatnext.guidance && window.__whatnext.guidance.target_region`, 12000);
        tgt = await q.ev(`JSON.stringify(window.__whatnext.guidance.target_region)`); } catch (_) {}
  await sleep(300); await q.shot("9_target_overlay.png");
  report.steps.push("target overlay: " + (tgt || "없음 (영역을 찾지 못해 글자 안내)"));
  const e = await open(base + "/expert");
  await e.until(`document.getElementById("reqs").children.length > 0`);
  report.steps.push("expert requests: " + await e.ev(`document.getElementById("reqs").innerText.slice(0, 120)`));
  await e.shot("5_expert_requests.png");
  await e.ev(`document.querySelector('[data-tab="skills"]').click()`);
  await e.until(`document.querySelectorAll("#skillSel option").length > 0`);
  await sleep(800);
  await e.shot("6_expert_skills.png");
  await e.ev(`(() => { const s = document.getElementById("skillSel"); s.value = "nespresso_auto"; s.dispatchEvent(new Event("change")); })()`);
  await e.until(`[...document.querySelectorAll("h3")].some(h => h.textContent.startsWith("작업 위치 영역"))`, 15000);
  report.steps.push("expert targets: " + await e.ev(`[...document.querySelectorAll("h3")].find(h => h.textContent.startsWith("작업 위치 영역")).textContent`));
  await e.ev(`[...document.querySelectorAll("h3")].find(h => h.textContent.startsWith("작업 위치 영역")).scrollIntoView()`);
  await sleep(800); await e.shot("10_expert_targets.png");
  report.errors = [...p.errors, ...e.errors];
  fs.writeFileSync(path.join(outDir, "flow_report.json"), JSON.stringify(report, null, 1));
  console.log(JSON.stringify(report, null, 1));
  p.ws.close(); e.ws.close();
  process.exit(report.errors.length ? 2 : 0);
}
main().catch(err => { console.error(err); process.exit(1); });
