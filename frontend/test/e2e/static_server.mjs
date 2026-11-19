// E2E용 정적 서버 (expo export 결과 dist/)
import http from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join, normalize } from "node:path";
const [root, port] = process.argv.slice(2);
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "application/javascript", ".ttf": "font/ttf", ".png": "image/png", ".ico": "image/x-icon", ".json": "application/json" };
http.createServer(async (req, res) => {
  let p = decodeURIComponent(new URL(req.url, "http://x").pathname);
  if (p === "/") p = "/index.html";
  const f = normalize(join(root, p));
  if (!f.startsWith(normalize(root))) { res.writeHead(403); return res.end(); }
  try { const b = await readFile(f); res.writeHead(200, { "Content-Type": TYPES[extname(f)] || "application/octet-stream", "Content-Length": b.length }); res.end(b); }
  catch { res.writeHead(404); res.end(); }
}).listen(Number(port), "127.0.0.1");
