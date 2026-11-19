// Chrome DevTools Protocol로 실시간 screenshot (Node 22+ 내장 WebSocket, 설치 없음).
//   node cdp_screenshot.js <debugPort> <pageUrl> <outPng> <readyExpr> [timeoutMs]
// readyExpr: 페이지에서 true가 될 때까지 기다릴 JS 식 (예: harness iframe의 상태).
"use strict";
const fs = require("node:fs");
const [port, pageUrl, outPng, readyExpr, timeoutArg] = process.argv.slice(2);
const timeoutMs = Number(timeoutArg || 120000);
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function main() {
  const tgt = await (await fetch(`http://127.0.0.1:${port}/json/new?${encodeURIComponent(pageUrl)}`, { method: "PUT" })).json();
  const ws = new WebSocket(tgt.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let id = 0; const pending = new Map();
  ws.onmessage = ev => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } };
  const send = (method, params = {}) => new Promise(res => { const i = ++id; pending.set(i, res); ws.send(JSON.stringify({ id: i, method, params })); });
  await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 780, deviceScaleFactor: 2, mobile: true });
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    const r = await send("Runtime.evaluate", { expression: `!!(${readyExpr})`, returnByValue: true });
    if (r.result && r.result.result && r.result.result.value === true) break;
    await sleep(250);
  }
  await sleep(600);
  const shot = await send("Page.captureScreenshot", { format: "png", clip: { x: 0, y: 0, width: 390, height: 780, scale: 1 } });
  fs.writeFileSync(outPng, Buffer.from(shot.result.data, "base64"));
  await send("Page.close"); ws.close();
}
main().then(() => process.exit(0), e => { console.error(e); process.exit(1); });
