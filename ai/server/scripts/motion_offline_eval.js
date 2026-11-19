// HANDHELD motion offline 평가 — .lseq(synthetic 또는 녹화) 시퀀스에 STRICT 안정성과 HANDHELD estimator를 같이 돌려
// browser 실험 로그와 같은 schema(type=motion_sample)의 JSONL을 쓴다. 이후 performer_motion_calib.py로 분포를 본다.
//
//   node server/scripts/motion_offline_eval.js <out.jsonl> <A.lseq> [<B.lseq> ...] [--cfg '{"cellThreshold":0.06}']
"use strict";
const fs = require("fs");
const path = require("path");
const P = require("../whatnext/static/performer_ui.js");
const M = require("../whatnext/static/motion_estimator.js");

const args = process.argv.slice(2);
let cfg = {};
const ci = args.indexOf("--cfg");
if (ci >= 0) { cfg = JSON.parse(args[ci + 1]); args.splice(ci, 2); }
const [outPath, ...inputs] = args;
const lines = [];
let totalMs = 0, nUpd = 0;
for (const inp of inputs) {
  const rows = fs.readFileSync(inp, "utf8").split("\n").filter(Boolean).map(JSON.parse);
  const head = rows.shift();
  const strict = P.createSceneStability(P.MONITOR_DEFAULTS);
  const est = M.createMotionEstimator(cfg);
  lines.push(JSON.stringify({ type: "calibration_start", label: head.kind, source: path.basename(inp), synthetic: !!head.synthetic, ts: 0 }));
  for (const r of rows) {
    const t = r.t * 1000;
    const [sw, sh, sb] = r.strict, [hw, hh, hb] = r.hand;
    const s = strict.update(new Uint8Array(Buffer.from(sb, "base64")), t, sw, sh);
    const t0 = process.hrtime.bigint();
    const m = est.update(new Uint8Array(Buffer.from(hb, "base64")), t, hw, hh, null);
    totalMs += Number(process.hrtime.bigint() - t0) / 1e6; nUpd++;
    const rec = M.motionLogRecord(m, s, { mode: "OFFLINE", calibLabel: head.kind, truthMoving: r.moving });
    rec.ts = r.t; rec.truth_phase = r.phase;
    lines.push(JSON.stringify(rec));
  }
  lines.push(JSON.stringify({ type: "calibration_end", label: head.kind, ts: rows.length ? rows[rows.length - 1].t : 0 }));
}
fs.writeFileSync(outPath, lines.join("\n") + "\n");
console.log(JSON.stringify({ out: outPath, samples: nUpd, estimator_ms_per_sample: +(totalMs / Math.max(1, nUpd)).toFixed(2) }));
