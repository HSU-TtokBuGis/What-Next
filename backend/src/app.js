// What-Next 앱 백엔드 (프로토타입)
//  - /api/v1/*  : 백엔드가 직접 맡는 것 (사용자·역할, 북마크, 저장한 답변, 보낸 도움 요청, 내 작업, 레슨 기록)
//  - /api/*     : AI 서버로 그대로 중계 (판정·위치·질문·인식·전수자 분석). 영상 업로드·Range 재생은 스트리밍.
// 판정 규칙은 AI 서버가 정한다 (confirmed, hint, assist). 백엔드는 값을 바꾸지 않고 기록만 덧붙인다.
import http from "node:http";
import https from "node:https";
import { URL } from "node:url";

export const JOB_STAGES = { queued: 2, stt: 5, activity: 15, observe: 20, structure: 60, validate: 72, references: 76,
  recognition: 80, refine: 85, capability: 90, targets: 95, done: 100 };

const HOP = new Set(["host", "connection", "keep-alive", "transfer-encoding", "upgrade", "proxy-connection", "te", "trailer", "x-user-id", "origin", "referer"]);

class HttpError extends Error { constructor(status, message, code) { super(message); this.status = status; this.code = code; } }

export function createApp({ repo, aiUrl, aiKey = "", fetchTimeoutMs = 60000, logger = console, logRequests = false }) {
  const ai = new URL(aiUrl);
  // 오류 응답은 백엔드 창에 한 줄씩 남긴다 (팀원이 잘못 부른 요청·AI 서버 오류를 바로 보이게). logRequests면 모든 요청.
  // 409 stale(단계가 바뀐 뒤 도착한 판정)은 정상 흐름이라 남기지 않는다.
  const t = () => new Date().toTimeString().slice(0, 8);
  function logLine(req, status, ms, msg, from) {
    if (status < 400 && !logRequests) return;
    const line = `[${t()}] ${status} ${req.method} ${req.url.split("?")[0]} ${ms}ms${msg ? ` — ${msg}` : ""}${from ? ` (${from})` : ""}`;
    (status >= 500 ? logger.error : status >= 400 ? logger.warn : logger.log).call(logger, line);
  }
  const errMsg = (buf, ct) => {
    if (!/json/.test(ct || "")) return "";
    try { const j = JSON.parse(buf.toString("utf8")); return j && j.stale ? null : (j && j.error) || ""; } catch { return ""; }
  };
  const client = ai.protocol === "https:" ? https : http;             // 팀 공용 AI 서버(cloudflared 터널)는 https
  const basePath = ai.pathname.replace(/\/$/, "");

  /* ---------- AI 서버 호출 ---------- */
  function aiRequest(method, path, { body, headers = {}, stream } = {}) {
    return new Promise((resolve, reject) => {
      const h = aiKey ? { ...headers, "X-Access-Key": aiKey } : headers;   // 공용 AI 서버 접속 키 (앱에는 보내지 않는다)
      const req = client.request({ hostname: ai.hostname, port: ai.port || (ai.protocol === "https:" ? 443 : 80), path: basePath + path, method,
        headers: h, timeout: fetchTimeoutMs }, res => resolve(res));
      req.on("timeout", () => req.destroy(new Error("AI 서버 응답 시간 초과")));
      req.on("error", reject);
      if (stream) stream.pipe(req);
      else req.end(body);
    });
  }
  async function readAll(stream) { const chunks = []; for await (const c of stream) chunks.push(c); return Buffer.concat(chunks); }
  async function aiJson(method, path, payload) {
    const body = payload === undefined ? undefined : Buffer.from(JSON.stringify(payload));
    const res = await aiRequest(method, path, { body, headers: body ? { "Content-Type": "application/json", "Content-Length": body.length } : {} });
    const buf = await readAll(res);
    let j = null; try { j = JSON.parse(buf.toString("utf8")); } catch { /* 본문이 JSON이 아님 */ }
    if (res.statusCode === 401 && j && j.code === "ACCESS_KEY") throw new HttpError(502, "AI 서버 접속 키가 맞지 않아요 (backend AI_KEY)", "AI_KEY");
    if (res.statusCode >= 400) throw new HttpError(res.statusCode, (j && j.error) || `AI 서버 오류 ${res.statusCode}`, "AI_ERROR");
    return j;
  }

  /* ---------- 응답 ---------- */
  function cors(res) {
    res.setHeader("Access-Control-Allow-Origin", "*");
    res.setHeader("Access-Control-Allow-Methods", "GET,POST,PATCH,DELETE,OPTIONS");
    res.setHeader("Access-Control-Allow-Headers", "Content-Type,X-User-Id,Range");
    res.setHeader("Access-Control-Expose-Headers", "Content-Range,Accept-Ranges,Content-Length");
  }
  function send(res, status, payload) {
    const b = Buffer.from(JSON.stringify(payload));
    res.writeHead(status, { "Content-Type": "application/json; charset=utf-8", "Content-Length": b.length });
    res.end(b);
  }
  async function jsonBody(req) {
    const buf = await readAll(req);
    if (!buf.length) return {};
    try { return JSON.parse(buf.toString("utf8")); } catch { throw new HttpError(400, "JSON 본문이 아니에요", "BAD_JSON"); }
  }
  const userOf = req => repo.user(req.headers["x-user-id"]);
  function needUser(req, role) {
    const u = userOf(req);
    if (!u) throw new HttpError(401, "사용자 정보가 없어요. 앱을 다시 시작해 주세요.", "NO_USER");
    if (role && u.role !== role) throw new HttpError(403, "이 기능은 다른 역할에서 쓸 수 있어요.", "ROLE_MISMATCH");
    return u;
  }

  /* ---------- 중계 (기본) ---------- */
  function forwardHeaders(req, extra = {}) {
    const h = {};
    for (const [k, v] of Object.entries(req.headers)) if (!HOP.has(k.toLowerCase())) h[k] = v;
    return { ...h, ...extra };
  }
  async function pipeThrough(req, res, path) {
    const up = await aiRequest(req.method, path, { headers: forwardHeaders(req), stream: req });
    const h = {};
    for (const [k, v] of Object.entries(up.headers)) if (!HOP.has(k.toLowerCase()) && !k.toLowerCase().startsWith("access-control-")) h[k] = v;
    if (up.statusCode >= 400) {                          // 오류 본문은 작다 → 읽어서 남기고 그대로 보낸다
      const buf = await readAll(up);
      const msg = errMsg(buf, up.headers["content-type"]);
      if (msg !== null) logLine(req, up.statusCode, Date.now() - req._t0, msg, "AI 서버");
      h["content-length"] = buf.length;
      res.writeHead(up.statusCode, h);
      return res.end(buf);
    }
    logLine(req, up.statusCode, Date.now() - req._t0);
    res.writeHead(up.statusCode, h);
    up.pipe(res);
  }
  // JSON 응답을 받아 기록을 덧붙인 뒤 그대로 돌려준다 (값은 바꾸지 않는다)
  async function relayJson(req, res, path, after) {
    const up = await aiRequest(req.method, path, { headers: forwardHeaders(req), stream: req });
    const buf = await readAll(up);
    let j = null; try { j = JSON.parse(buf.toString("utf8")); } catch { /* 그대로 보냄 */ }
    if (j && up.statusCode < 400) { try { await after(j); } catch (e) { logger.warn(`[${t()}] 기록 실패 ${req.method} ${path}: ${e.message}`); } }
    if (!(j && j.stale)) logLine(req, up.statusCode, Date.now() - req._t0, up.statusCode >= 400 ? (j && j.error) || "" : "", up.statusCode >= 400 ? "AI 서버" : "");
    res.writeHead(up.statusCode, { "Content-Type": up.headers["content-type"] || "application/json; charset=utf-8", "Content-Length": buf.length });
    res.end(buf);
  }

  /* ---------- /api/v1 ---------- */
  const skillTitle = async skillId => {
    try { return (await aiJson("GET", `/api/skills/${encodeURIComponent(skillId)}`)).title || null; } catch { return null; }
  };

  async function works() {
    const [skills, jobs] = await Promise.all([aiJson("GET", "/api/expert/skills"), Promise.resolve(repo.jobs())]);
    const bySkill = new Map((skills || []).map(s => [s.skill_id, s]));
    const items = [], seen = new Set();
    const jobViews = await Promise.all(jobs.map(async j => { try { return { j, v: await aiJson("GET", `/api/expert/jobs/${j.job_id}`) }; } catch { return { j, v: null }; } }));
    for (const { j, v } of jobViews) {                     // 최신 job부터: 같은 작업을 다시 분석했으면 최신 상태만
      if (!v || seen.has(j.skill_id)) continue;
      if (v.status === "done" && bySkill.has(j.skill_id)) continue;      // 분석이 끝나면 Skill 항목으로 보인다
      seen.add(j.skill_id);
      const last = (v.progress || []).slice(-1)[0];
      items.push({ kind: "job", job_id: j.job_id, skill_id: j.skill_id, title: j.title || j.skill_id, equipment: j.equipment,
        status: v.status === "failed" ? "failed" : "analyzing",
        progress: v.status === "failed" ? null : JOB_STAGES[v.stage || v.status] ?? 2,
        stage_message: last ? last.message : "분석 준비 중", error: v.error || null, created_at: Math.round((v.created_at || 0) * 1000) });
    }
    for (const s of skills || []) {
      if (seen.has(s.skill_id)) continue;
      items.push({ kind: "skill", skill_id: s.skill_id, title: s.title || s.skill_id, n_steps: s.n_steps,
        status: s.status === "approved" ? "approved" : "review", open_requests: s.open_requests || 0, legacy: !!s.legacy });
    }
    const order = { analyzing: 0, review: 1, failed: 2, approved: 3 };
    return items.sort((a, b) => order[a.status] - order[b.status]);
  }

  async function myRequests(user) {
    const mine = repo.sentRequests(user.user_id);
    if (!mine.length) return [];
    const all = await aiJson("GET", "/api/expert/requests/all");
    const byId = new Map((all || []).map(r => [r.request_id, r]));
    return mine.map(m => {
      const r = byId.get(m.request_id) || {};
      return { request_id: m.request_id, skill_id: m.skill_id, step_id: m.step_id, skill_title: m.skill_title, question: r.question || m.question,
        status: r.status || "open", answer: r.answer || null, answered_at: r.answered_at ? Math.round(r.answered_at * 1000) : null, created_at: m.created_at };
    });
  }

  async function startSession(req, body) {
    if (!body.skill_id) throw new HttpError(400, "skill_id가 필요해요", "BAD_REQUEST");
    let view = await aiJson("POST", "/api/sessions", { skill_id: body.skill_id });
    const u = userOf(req);
    repo.recordSession(view.session_id, u && u.user_id, body.skill_id);
    if (body.start_step_id) {                            // 북마크에서 이어 하기: 그 Step까지 이동 (AI 판정과 무관한 사용자 이동)
      for (let i = 0; i < (view.n_steps || 0) && view.step && view.step.step_id !== body.start_step_id; i++) {
        if (view.is_last) break;
        view = await aiJson("POST", `/api/sessions/${view.session_id}/next`);
      }
    }
    return view;
  }

  const V1 = [
    ["GET", /^\/api\/v1\/health$/, async () => {
      let aiOk = false, aiError = null;
      try { await aiJson("GET", "/api/skills"); aiOk = true; } catch (e) { aiError = e.code === "AI_KEY" ? "AI_KEY" : "AI_UNAVAILABLE"; }
      return { ok: true, ai: aiOk, ai_error: aiError, ai_url: aiUrl };
    }],
    ["POST", /^\/api\/v1\/users$/, async (req, m, b) => {
      if (!["expert", "performer"].includes(b.role)) throw new HttpError(400, "role은 expert 또는 performer", "BAD_ROLE");
      return repo.createUser(b.role, b.name);
    }],
    ["GET", /^\/api\/v1\/me$/, async req => needUser(req)],
    ["PATCH", /^\/api\/v1\/me$/, async (req, m, b) => {
      const u = needUser(req);
      if (!["expert", "performer"].includes(b.role)) throw new HttpError(400, "role은 expert 또는 performer", "BAD_ROLE");
      return repo.setRole(u.user_id, b.role);
    }],
    ["GET", /^\/api\/v1\/me\/bookmarks$/, async req => repo.bookmarks(needUser(req).user_id)],
    ["POST", /^\/api\/v1\/me\/bookmarks$/, async (req, m, b) => {
      const u = needUser(req);
      if (!b.skill_id || !b.step_id) throw new HttpError(400, "skill_id, step_id가 필요해요", "BAD_REQUEST");
      return repo.addBookmark(u.user_id, { ...b, skill_title: b.skill_title || await skillTitle(b.skill_id) });
    }],
    ["DELETE", /^\/api\/v1\/me\/bookmarks\/([^/]+)$/, async (req, m) => ({ removed: repo.removeBookmark(needUser(req).user_id, m[1]) })],
    ["GET", /^\/api\/v1\/me\/saved-answers$/, async req => repo.savedAnswers(needUser(req).user_id)],
    ["POST", /^\/api\/v1\/me\/saved-answers$/, async (req, m, b) => {
      const u = needUser(req);
      if (!b.question || !b.answer) throw new HttpError(400, "question, answer가 필요해요", "BAD_REQUEST");
      return repo.saveAnswer(u.user_id, { ...b, skill_title: b.skill_title || (b.skill_id ? await skillTitle(b.skill_id) : null) });
    }],
    ["DELETE", /^\/api\/v1\/me\/saved-answers\/([^/]+)$/, async (req, m) => ({ removed: repo.removeSavedAnswer(needUser(req).user_id, m[1]) })],
    ["GET", /^\/api\/v1\/me\/requests$/, async req => myRequests(needUser(req))],
    ["GET", /^\/api\/v1\/me\/lesson-runs$/, async req => repo.lessonRuns(needUser(req).user_id)],
    ["POST", /^\/api\/v1\/me\/lesson-runs$/, async (req, m, b) => repo.addLessonRun(needUser(req).user_id, b)],
    ["GET", /^\/api\/v1\/works$/, async req => { needUser(req, "expert"); return works(); }],
    ["POST", /^\/api\/v1\/works\/([^/]+)\/retry$/, async (req, m) => {
      const u = needUser(req, "expert");
      const job = await aiJson("POST", `/api/expert/jobs/${encodeURIComponent(m[1])}/retry`, {});
      const p = job.payload || {};
      repo.recordJob({ job_id: job.job_id, user_id: u.user_id, skill_id: p.skill_id, title: p.title, equipment: p.equipment });
      return job;
    }],
    ["POST", /^\/api\/v1\/sessions$/, async (req, m, b) => startSession(req, b)],
  ];

  // AI 경로 중 기록을 덧붙이는 것
  async function hooked(req, res, path) {
    const p = path.split("?")[0];
    let m;
    if (req.method === "POST" && p === "/api/sessions") {
      return relayJson(req, res, path, async v => { const u = userOf(req); repo.recordSession(v.session_id, u && u.user_id, v.skill_id); });
    }
    if (req.method === "POST" && (m = p.match(/^\/api\/sessions\/([^/]+)\/(ask|escalate)$/))) {
      return relayJson(req, res, path, async r => {
        const u = userOf(req) || (repo.session(m[1]) && repo.user(repo.session(m[1]).user_id));
        if (u && r.status === "NEEDS_EXPERT" && r.request_id) {
          repo.recordRequest(u.user_id, { request_id: r.request_id, skill_id: r.skill_id, step_id: r.step_id, question: r.question,
            session_id: m[1], skill_title: await skillTitle(r.skill_id) });
        }
      });
    }
    if (req.method === "POST" && p === "/api/expert/videos") {
      return relayJson(req, res, path, async job => {
        const u = userOf(req); const pl = job.payload || {};
        repo.recordJob({ job_id: job.job_id, user_id: u && u.user_id, skill_id: pl.skill_id, title: pl.title, equipment: pl.equipment });
      });
    }
    return pipeThrough(req, res, path);
  }

  return http.createServer(async (req, res) => {
    cors(res);
    req._t0 = Date.now();
    if (req.method === "OPTIONS") { res.writeHead(204); res.end(); return; }
    const url = new URL(req.url, "http://x");
    try {
      for (const [meth, re, fn] of V1) {
        const m = url.pathname.match(re);
        if (m && meth === req.method) {
          const body = ["POST", "PATCH"].includes(req.method) ? await jsonBody(req) : {};
          const out = await fn(req, m, body);
          logLine(req, 200, Date.now() - req._t0);
          return send(res, 200, out);
        }
      }
      if (url.pathname.startsWith("/api/v1/")) throw new HttpError(404, `없는 경로: ${req.method} ${url.pathname}`, "NOT_FOUND");
      if (url.pathname.startsWith("/api/")) return await hooked(req, res, url.pathname + url.search);
      throw new HttpError(404, "없는 경로", "NOT_FOUND");
    } catch (e) {
      if (res.headersSent) { res.destroy(); return; }
      const aiDown = e && (e.code === "ECONNREFUSED" || e.code === "ECONNRESET" || e.code === "ENOTFOUND" || e.code === "EAI_AGAIN" || /시간 초과/.test(e.message || ""));
      const status = e instanceof HttpError ? e.status : aiDown ? 502 : 500;
      const code = e.code && typeof e.code === "string" && !aiDown ? e.code : (aiDown ? "AI_UNAVAILABLE" : "ERROR");
      const msg = aiDown ? "AI 서버에 연결하지 못했어요" : (e.message || "서버 오류");
      logLine(req, status, Date.now() - req._t0, `${msg} [${code}]${aiDown ? ` (AI_URL=${aiUrl}, ${e.code || e.message})` : ""}`);
      if (status === 500 && e.stack) logger.error(e.stack);
      send(res, status, { error: msg, code });
    }
  });
}
