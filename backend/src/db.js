// 저장소: node:sqlite (Node 22.13+ 내장, 설치 없음). 프로토타입 범위 — 운영 DB로 옮길 때 스키마만 그대로 쓰면 된다.
import { DatabaseSync } from "node:sqlite";
import { mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { randomUUID } from "node:crypto";

const SCHEMA = `
CREATE TABLE IF NOT EXISTS users (
  user_id TEXT PRIMARY KEY, role TEXT NOT NULL CHECK (role IN ('expert','performer')),
  name TEXT, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS bookmarks (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, skill_id TEXT NOT NULL, step_id TEXT NOT NULL,
  step_index INTEGER, skill_title TEXT, instruction TEXT, created_at INTEGER NOT NULL,
  UNIQUE (user_id, skill_id, step_id));
CREATE TABLE IF NOT EXISTS saved_answers (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, skill_id TEXT, step_id TEXT, skill_title TEXT,
  question TEXT NOT NULL, answer TEXT NOT NULL, source TEXT, clip_url TEXT, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sent_requests (
  request_id TEXT NOT NULL, user_id TEXT NOT NULL, skill_id TEXT, step_id TEXT, skill_title TEXT,
  question TEXT, session_id TEXT, created_at INTEGER NOT NULL, PRIMARY KEY (request_id, user_id));
CREATE TABLE IF NOT EXISTS sessions (
  session_id TEXT PRIMARY KEY, user_id TEXT, skill_id TEXT, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (
  job_id TEXT PRIMARY KEY, user_id TEXT, skill_id TEXT, title TEXT, equipment TEXT, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS lesson_runs (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, skill_id TEXT, skill_title TEXT, session_id TEXT,
  n_steps INTEGER, n_ai INTEGER, n_self INTEGER, duration_sec INTEGER, records TEXT, created_at INTEGER NOT NULL);
`;

export function openDb(path = ":memory:") {
  if (path !== ":memory:") mkdirSync(dirname(path), { recursive: true });
  const db = new DatabaseSync(path);
  db.exec("PRAGMA journal_mode = WAL;");
  db.exec(SCHEMA);
  return new Repo(db);
}

const now = () => Date.now();
const id = () => randomUUID().replace(/-/g, "").slice(0, 16);

export class Repo {
  constructor(db) { this.db = db; }
  q(sql) { return this.db.prepare(sql); }

  createUser(role, name) {
    const u = { user_id: "u-" + id(), role, name: name || null, created_at: now() };
    this.q("INSERT INTO users VALUES (?,?,?,?)").run(u.user_id, u.role, u.name, u.created_at);
    return u;
  }
  user(userId) { return userId ? this.q("SELECT * FROM users WHERE user_id = ?").get(userId) || null : null; }
  setRole(userId, role) { this.q("UPDATE users SET role = ? WHERE user_id = ?").run(role, userId); return this.user(userId); }

  bookmarks(userId) { return this.q("SELECT * FROM bookmarks WHERE user_id = ? ORDER BY created_at DESC").all(userId); }
  addBookmark(userId, b) {
    const ex = this.q("SELECT * FROM bookmarks WHERE user_id = ? AND skill_id = ? AND step_id = ?").get(userId, b.skill_id, b.step_id);
    if (ex) return ex;
    const row = { id: "b-" + id(), user_id: userId, skill_id: b.skill_id, step_id: b.step_id, step_index: b.step_index ?? null,
      skill_title: b.skill_title || null, instruction: b.instruction || null, created_at: now() };
    this.q("INSERT INTO bookmarks VALUES (?,?,?,?,?,?,?,?)").run(...Object.values(row));
    return row;
  }
  removeBookmark(userId, bid) { return this.q("DELETE FROM bookmarks WHERE user_id = ? AND id = ?").run(userId, bid).changes > 0; }

  savedAnswers(userId) { return this.q("SELECT * FROM saved_answers WHERE user_id = ? ORDER BY created_at DESC").all(userId); }
  saveAnswer(userId, a) {
    const row = { id: "s-" + id(), user_id: userId, skill_id: a.skill_id || null, step_id: a.step_id || null, skill_title: a.skill_title || null,
      question: a.question, answer: a.answer, source: a.source || null, clip_url: a.clip_url || null, created_at: now() };
    this.q("INSERT INTO saved_answers VALUES (?,?,?,?,?,?,?,?,?,?)").run(...Object.values(row));
    return row;
  }
  removeSavedAnswer(userId, sid) { return this.q("DELETE FROM saved_answers WHERE user_id = ? AND id = ?").run(userId, sid).changes > 0; }

  recordRequest(userId, r) {
    this.q(`INSERT OR IGNORE INTO sent_requests VALUES (?,?,?,?,?,?,?,?)`)
      .run(r.request_id, userId, r.skill_id || null, r.step_id || null, r.skill_title || null, r.question || null, r.session_id || null, now());
  }
  sentRequests(userId) { return this.q("SELECT * FROM sent_requests WHERE user_id = ? ORDER BY created_at DESC").all(userId); }

  recordSession(sessionId, userId, skillId) {
    this.q("INSERT OR IGNORE INTO sessions VALUES (?,?,?,?)").run(sessionId, userId || null, skillId || null, now());
  }
  session(sessionId) { return this.q("SELECT * FROM sessions WHERE session_id = ?").get(sessionId) || null; }

  recordJob(j) {
    this.q("INSERT OR IGNORE INTO jobs VALUES (?,?,?,?,?,?)").run(j.job_id, j.user_id || null, j.skill_id || null, j.title || null, j.equipment || null, now());
  }
  jobs() { return this.q("SELECT * FROM jobs ORDER BY created_at DESC").all(); }

  addLessonRun(userId, r) {
    const recs = Array.isArray(r.records) ? r.records : [];
    const row = { id: "l-" + id(), user_id: userId, skill_id: r.skill_id || null, skill_title: r.skill_title || null, session_id: r.session_id || null,
      n_steps: recs.length, n_ai: recs.filter(x => x.kind === "ai").length, n_self: recs.filter(x => x.kind !== "ai").length,
      duration_sec: Math.max(0, Math.round(Number(r.duration_sec) || 0)),
      records: JSON.stringify(recs.map(x => ({ step_id: x.step_id, instruction: x.instruction, kind: x.kind }))), created_at: now() };
    this.q("INSERT INTO lesson_runs VALUES (?,?,?,?,?,?,?,?,?,?,?)").run(...Object.values(row));
    return { ...row, records: JSON.parse(row.records) };
  }
  lessonRuns(userId) {
    return this.q("SELECT * FROM lesson_runs WHERE user_id = ? ORDER BY created_at DESC").all(userId).map(r => ({ ...r, records: JSON.parse(r.records) }));
  }
}
