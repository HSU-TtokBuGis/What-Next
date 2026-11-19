// 레슨(튜토리얼) 화면 흐름 (E27): headless Chrome + CDP. scripts/learn_ui_smoke.py가 실행한다.
//   node learn_flow_cdp.js <debugPort> <baseUrl> <outDir> <skillId>
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const [port, base, outDir, skillId, mode] = process.argv.slice(2);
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
  await send("Page.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
  await send("Page.navigate", { url });
  const ev = async expr => { const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true });
                             return r.result && r.result.result ? r.result.result.value : undefined; };
  const until = async (expr, ms = 30000) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (await ev(`!!(${expr})`)) return true; await sleep(200); } throw new Error("timeout: " + expr); };
  const shot = async name => { const s = await send("Page.captureScreenshot", { format: "png" }); fs.writeFileSync(path.join(outDir, name), Buffer.from(s.result.data, "base64")); };
  return { send, ev, until, shot, errors };
}

async function main() {
  const report = { steps: [] };
  const p = await open(base + "/");
  const on = id => `document.getElementById("${id}").classList.contains("on")`;
  await p.until(`document.querySelectorAll("#cards .card").length > 0`);
  report.steps.push("home cards=" + await p.ev(`document.querySelectorAll("#cards .card").length`));
  await p.shot("1_home.png");
  await p.ev(`openIntro(${JSON.stringify(skillId)})`);
  await p.until(on("intro"));
  await sleep(500); await p.shot("2_intro.png");
  await p.ev(`document.getElementById("introStart").click()`);
  const n = await (async () => { await p.until(`S.view && S.view.n_steps`); return p.ev(`S.view.n_steps`); })();
  for (let i = 0; i < n; i++) {
    await p.until(on("learn"));
    await p.until(`!document.querySelector("#learnMedia video") || document.querySelector("#learnMedia video").readyState >= 2 || document.querySelector("#learnMedia img")`, 60000);
    const media = await p.ev(`(() => { const v = document.querySelector("#learnMedia video"); return v ? {clip: true, dur: v.duration, w: v.videoWidth} : {clip: false}; })()`);
    report.steps.push(`step ${i + 1} learn media=${JSON.stringify(media)} instr=${await p.ev(`document.getElementById("learnInstr").textContent`)}`);
    if (i < 2) await p.shot(`3_learn_${i + 1}.png`);
    await p.ev(`document.getElementById("learnGo").click()`);
    await p.until(on("try"));
    const st = await p.ev(`({cap: step().capability, checkable: !!(step().visual_check && step().visual_check.available)})`);
    await p.until(`S.ready === true`, 15000);
    report.steps.push(`  baseline=${await p.ev("S.baseline")}`);
    if (await p.ev(`!!(step().target && step().target.locatable)`)) {     // "여기" 상자: 멈춘 화면에서 두 번 연속 비슷하면 그린다
      await p.ev(`(clearInterval(S.autoTimer), S.autoTimer = null, true)`);   // 기다리는 동안 자동 확인이 먼저 통과하지 않게
      const t0 = Date.now();
      try { await p.until(`!!S.overlay`, mode === "pan" ? 15000 : 8000); report.steps.push(`  overlay after ${Date.now() - t0} ms: ${await p.ev("JSON.stringify(S.overlay && [S.overlay.x, S.overlay.y, S.overlay.width, S.overlay.height])")}`);
        if (mode === "pan") {                // 화면이 좌우로 움직일 때 상자 x가 따라 움직이는가 (0.5초 간격 6번)
          const xs = [];
          for (let k = 0; k < 6; k++) { xs.push(await p.ev("S.overlay ? +S.overlay.x.toFixed(3) : null")); await sleep(500); }
          report.steps.push("  tracking x: " + JSON.stringify(xs) + " track=" + await p.ev("!!S.track"));
        } }
      catch (_) { report.steps.push("  overlay: none"); }
    }
    await sleep(400);
    if (i < 2) await p.shot(`4_try_${i + 1}.png`);
    await p.ev(`document.getElementById("tryDone").click()`);
    await p.until(`${on("passSheet")} || ${on("checkSheet")}`, 20000);
    if (await p.ev(on("checkSheet"))) {
      await sleep(500); if (i < 3) await p.shot(`5_check_${i + 1}.png`);
      report.steps.push(`step ${i + 1} → ${st.checkable ? "AI 미확인 → 직접 확인" : "직접 비교 → 같아요"}`);
      await p.ev(`document.getElementById("checkSelf").click()`);
      await p.until(on("passSheet"));
    } else report.steps.push(`step ${i + 1} → AI 통과`);
    report.steps.push(`  badge=${await p.ev(`document.getElementById("passBadge").textContent`)}`);
    if (i === 0) { await sleep(500); await p.shot("6_pass.png"); }
    await p.ev(`document.getElementById("passNext").click()`);
  }
  await p.until(on("done"));
  await sleep(400); await p.shot("7_done.png");
  report.steps.push("done stats=" + await p.ev(`[...document.querySelectorAll("#doneStats .stat")].map(s => s.textContent).join(" | ")`));
  // 질문 시트
  report.errors = p.errors;
  fs.writeFileSync(path.join(outDir, "flow_report.json"), JSON.stringify(report, null, 1));
  console.log(report.steps.join("\n"));
  if (p.errors.length) { console.log("JS errors:\n" + p.errors.join("\n")); process.exit(2); }
  process.exit(0);
}
main().catch(e => { console.error("FAIL", e.message); process.exit(1); });
