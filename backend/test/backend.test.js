import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import { createApp } from "../src/app.js";
import { openDb } from "../src/db.js";

// 가짜 AI 서버: 실제 AI 서버 계약(backend_contract.md)의 모양만 흉내 낸다
const calls = [];
let fake, app, base;
const jobs = { "j-1": { job_id: "j-1", status: "running", stage: "observe", progress: [{ stage: "observe", message: "영상 관찰 중" }], created_at: 1 },
  "j-2": { job_id: "j-2", status: "failed", error: "RuntimeError: x", progress: [], created_at: 2 } };
const requests = [];
let step = 0;
const steps = ["s01", "s02", "s03"];
const view = sid => ({ session_id: sid, skill_id: "buds", n_steps: 3, step_index: step, is_last: step === 2, step: { step_id: steps[step] } });

before(async () => {
  fake = http.createServer(async (req, res) => {
    const chunks = []; for await (const c of req) chunks.push(c);
    const body = Buffer.concat(chunks);
    calls.push({ method: req.method, url: req.url, headers: req.headers, size: body.length });
    const json = (o, s = 200) => { const b = Buffer.from(JSON.stringify(o)); res.writeHead(s, { "Content-Type": "application/json", "Content-Length": b.length }); res.end(b); };
    const u = req.url.split("?")[0];
    if (u === "/api/skills") return json([{ skill_id: "buds", title: "버즈 충전" }]);
    if (u === "/api/skills/buds") return json({ skill_id: "buds", title: "버즈 충전" });
    if (u === "/api/sessions" && req.method === "POST") { step = 0; return json(view("sess1")); }
    if (u === "/api/sessions/sess1/next") { step = Math.min(2, step + 1); return json(view("sess1")); }
    if (u === "/api/sessions/sess1/ask") {
      const q = JSON.parse(body).question;
      if (q.includes("모름")) { const r = { request_id: "q-1", skill_id: "buds", step_id: "s01", question: q, status: "open", answer: null }; requests.push(r);
        return json({ contract: "qa_answer/1", status: "NEEDS_EXPERT", source: "escalated", request_id: "q-1", skill_id: "buds", step_id: "s01", question: q, answer: "전달했어요" }); }
      return json({ contract: "qa_answer/1", status: "ANSWERED", source: "expert_video", skill_id: "buds", step_id: "s01", question: q, answer: "이렇게 해요" });
    }
    if (u === "/api/sessions/sess1/check") return json({ status: "COMPLETE", confirmed: true, size: body.length });
    if (u === "/api/expert/requests/all") return json(requests);
    if (u === "/api/expert/skills") return json([{ skill_id: "buds", title: "버즈 충전", status: "approved", n_steps: 3 }, { skill_id: "draft1", title: "초안", status: "draft", n_steps: 4 }]);
    if (u === "/api/expert/videos" && req.url.includes("failjob")) return json({ job_id: "j-2", status: "queued", payload: { skill_id: "failjob", title: "실패 작업" } });
    if (u === "/api/expert/videos") return json({ job_id: "j-1", status: "queued", payload: { skill_id: "newjob", title: "새 작업", equipment: "프린터" }, received: body.length });
    if (u.startsWith("/api/expert/jobs/") && u.endsWith("/retry")) return json({ job_id: "j-3", status: "queued", payload: { skill_id: "failjob", title: "실패 작업" } });
    if (u.startsWith("/api/expert/jobs/")) return json(jobs[u.split("/").pop()] || { error: "없음" }, jobs[u.split("/").pop()] ? 200 : 404);
    if (u === "/api/skills/buds/clip/1-3.mp4") {
      const data = Buffer.from("0123456789");
      if (req.headers.range) { res.writeHead(206, { "Content-Type": "video/mp4", "Content-Range": "bytes 0-1/10", "Content-Length": 2 }); return res.end(data.subarray(0, 2)); }
      res.writeHead(200, { "Content-Type": "video/mp4", "Content-Length": 10 }); return res.end(data);
    }
    json({ error: "없는 경로" }, 404);
  }).listen(0);
  await new Promise(r => fake.on("listening", r));
  app = createApp({ repo: openDb(":memory:"), aiUrl: `http://127.0.0.1:${fake.address().port}` }).listen(0);
  await new Promise(r => app.on("listening", r));
  base = `http://127.0.0.1:${app.address().port}`;
});
after(() => { app.close(); fake.close(); });

async function call(method, path, body, user) {
  const r = await fetch(base + path, { method, headers: { "Content-Type": "application/json", ...(user ? { "X-User-Id": user } : {}) }, body: body ? JSON.stringify(body) : undefined });
  return { status: r.status, body: await r.json().catch(() => null), headers: r.headers };
}

test("사용자 생성·역할 확인·북마크·저장한 답변", async () => {
  const u = (await call("POST", "/api/v1/users", { role: "performer" })).body;
  assert.match(u.user_id, /^u-/);
  assert.equal((await call("GET", "/api/v1/me/bookmarks")).status, 401);            // 사용자 없으면 거절
  const b = (await call("POST", "/api/v1/me/bookmarks", { skill_id: "buds", step_id: "s02", step_index: 1, instruction: "꽂기" }, u.user_id)).body;
  assert.equal(b.skill_title, "버즈 충전");                                         // 제목은 AI 서버에서 채운다
  await call("POST", "/api/v1/me/bookmarks", { skill_id: "buds", step_id: "s02" }, u.user_id);
  assert.equal((await call("GET", "/api/v1/me/bookmarks", null, u.user_id)).body.length, 1);   // 같은 Step은 한 번만
  assert.equal((await call("DELETE", `/api/v1/me/bookmarks/${b.id}`, null, u.user_id)).body.removed, true);
  const s = (await call("POST", "/api/v1/me/saved-answers", { skill_id: "buds", question: "Q", answer: "A", source: "expert_video" }, u.user_id)).body;
  assert.equal(s.skill_title, "버즈 충전");
  assert.equal((await call("GET", "/api/v1/me/saved-answers", null, u.user_id)).body.length, 1);
  assert.equal((await call("GET", "/api/v1/works", null, u.user_id)).status, 403);      // 수행자는 전수자 기능 불가
  assert.equal((await call("PATCH", "/api/v1/me", { role: "expert" }, u.user_id)).body.role, "expert");
});

test("질문 중계: 전수자에게 전달된 질문만 '보낸 도움 요청'에 남고 답변 상태가 합쳐진다", async () => {
  const u = (await call("POST", "/api/v1/users", { role: "performer" })).body;
  const v = (await call("POST", "/api/sessions", { skill_id: "buds" }, u.user_id)).body;
  assert.equal(v.session_id, "sess1");
  assert.equal((await call("POST", "/api/sessions/sess1/ask", { question: "어떻게 해요" }, u.user_id)).body.status, "ANSWERED");
  const r = (await call("POST", "/api/sessions/sess1/ask", { question: "모름 질문" }, u.user_id)).body;
  assert.equal(r.status, "NEEDS_EXPERT");
  let mine = (await call("GET", "/api/v1/me/requests", null, u.user_id)).body;
  assert.deepEqual(mine.map(x => [x.request_id, x.status, x.skill_title]), [["q-1", "open", "버즈 충전"]]);
  requests[0].status = "answered"; requests[0].answer = "전수자 답"; requests[0].answered_at = 5;
  mine = (await call("GET", "/api/v1/me/requests", null, u.user_id)).body;
  assert.equal(mine[0].answer, "전수자 답");
});

test("북마크에서 이어 하기: 그 Step까지 이동한 세션", async () => {
  const v = (await call("POST", "/api/v1/sessions", { skill_id: "buds", start_step_id: "s03" })).body;
  assert.equal(v.step.step_id, "s03");
});

test("판정 요청은 본문·값을 그대로 중계한다 (서버가 정한 confirmed 유지)", async () => {
  const img = "data:image/jpeg;base64," + "A".repeat(200000);
  const r = await call("POST", "/api/sessions/sess1/check", { image_base64: img, meta: { trigger_reason: "user_claim" } });
  assert.equal(r.body.confirmed, true);
  assert.ok(r.body.size > 200000);
  assert.equal(r.headers.get("access-control-allow-origin"), "*");
});

test("영상 Range 요청 중계 (iPhone 재생 조건)", async () => {
  const r = await fetch(base + "/api/skills/buds/clip/1-3.mp4", { headers: { Range: "bytes=0-1" } });
  assert.equal(r.status, 206);
  assert.equal(r.headers.get("content-range"), "bytes 0-1/10");
  assert.equal((await r.arrayBuffer()).byteLength, 2);
});

test("영상 업로드 → 내 작업 (분석 중 진행률·실패·검토 대기·승인됨) + 다시 분석", async () => {
  const u = (await call("POST", "/api/v1/users", { role: "expert" })).body;
  const video = Buffer.alloc(300000, 1);
  const up = await fetch(base + "/api/expert/videos?skill_id=newjob&title=%EC%83%88", { method: "POST", headers: { "Content-Type": "video/mp4", "X-User-Id": u.user_id }, body: video });
  assert.equal((await up.json()).received, 300000);                               // 본문이 스트리밍으로 다 갔다
  const repo2Job = "j-2";
  // 실패 job도 내 작업에 보이도록 기록 (실제로는 업로드 때 기록된다)
  await fetch(base + "/api/expert/videos?skill_id=failjob", { method: "POST", headers: { "Content-Type": "video/mp4", "X-User-Id": u.user_id }, body: Buffer.alloc(10) });
  const w = (await call("GET", "/api/v1/works", null, u.user_id)).body;
  const an = w.find(x => x.status === "analyzing");
  assert.equal(an.progress, 20);                                                   // observe 단계 = 20%
  assert.equal(an.stage_message, "영상 관찰 중");
  assert.deepEqual(w.filter(x => x.kind === "skill").map(x => x.status), ["review", "approved"]);
  assert.equal(w.find(x => x.status === "failed").job_id, repo2Job);
  const rt = await call("POST", "/api/v1/works/j-2/retry", {}, u.user_id);
  assert.equal(rt.body.job_id, "j-3");
});

test("AI 서버가 꺼져 있으면 502와 안내 문구", async () => {
  const dead = createApp({ repo: openDb(":memory:"), aiUrl: "http://127.0.0.1:1" }).listen(0);
  await new Promise(r => dead.on("listening", r));
  const r = await fetch(`http://127.0.0.1:${dead.address().port}/api/skills`);
  assert.equal(r.status, 502);
  assert.equal((await r.json()).code, "AI_UNAVAILABLE");
  const h = await (await fetch(`http://127.0.0.1:${dead.address().port}/api/v1/health`)).json();
  assert.equal(h.ai, false);
  dead.close();
});

test("공용 AI 서버 접속 키: 모든 AI 요청에 X-Access-Key를 붙이고, 키가 틀리면 AI_KEY로 알린다", async () => {
  const seen = [];
  const keyed = http.createServer((req, res) => {
    seen.push(req.headers["x-access-key"] || null);
    const ok = req.headers["x-access-key"] === "team-key";
    const b = Buffer.from(JSON.stringify(ok ? [{ skill_id: "buds", title: "버즈" }] : { error: "접속 키가 맞지 않습니다", code: "ACCESS_KEY" }));
    res.writeHead(ok ? 200 : 401, { "Content-Type": "application/json", "Content-Length": b.length }); res.end(b);
  }).listen(0);
  await new Promise(r => keyed.on("listening", r));
  const aiUrl = `http://127.0.0.1:${keyed.address().port}/`;          // 끝의 / 도 받아들인다
  const good = createApp({ repo: openDb(":memory:"), aiUrl, aiKey: "team-key" }).listen(0);
  const bad = createApp({ repo: openDb(":memory:"), aiUrl, aiKey: "wrong" }).listen(0);
  await Promise.all([good, bad].map(s => new Promise(r => s.on("listening", r))));
  try {
    const h1 = await (await fetch(`http://127.0.0.1:${good.address().port}/api/v1/health`)).json();
    assert.equal(h1.ai, true);
    const p = await fetch(`http://127.0.0.1:${good.address().port}/api/skills`);            // 중계 경로에도 키가 붙는다
    assert.equal(p.status, 200);
    const h2 = await (await fetch(`http://127.0.0.1:${bad.address().port}/api/v1/health`)).json();
    assert.deepEqual([h2.ai, h2.ai_error], [false, "AI_KEY"]);
    assert.ok(seen.every(k => k === "team-key" || k === "wrong"), "키 없이 간 요청이 없다");
  } finally { good.close(); bad.close(); keyed.close(); }
});

test("AI 서버가 https 주소(cloudflared 터널)여도 연결한다 — 이름을 못 찾으면 502 AI_UNAVAILABLE", async () => {
  const s = createApp({ repo: openDb(":memory:"), aiUrl: "https://no-such-host.invalid", fetchTimeoutMs: 5000 }).listen(0);
  await new Promise(r => s.on("listening", r));
  try {
    const r = await fetch(`http://127.0.0.1:${s.address().port}/api/skills`);
    assert.equal(r.status, 502);
    assert.equal((await r.json()).code, "AI_UNAVAILABLE");
  } finally { s.close(); }
});
