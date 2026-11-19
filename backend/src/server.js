// 실행: node src/server.js  (환경 변수: PORT=8900, HOST=0.0.0.0, AI_URL=http://127.0.0.1:8800, AI_KEY=(공용 AI 서버 접속 키), DB_PATH=data/whatnext.db,
//       LOG_REQUESTS=1 이면 모든 요청을 한 줄씩 출력. 오류 응답(4xx·5xx)은 항상 출력)
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { createApp } from "./app.js";
import { openDb } from "./db.js";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const port = Number(process.env.PORT || 8900);
const host = process.env.HOST || "0.0.0.0";
const aiUrl = process.env.AI_URL || "http://127.0.0.1:8800";
const repo = openDb(process.env.DB_PATH || join(root, "data", "whatnext.db"));

const aiKey = process.env.AI_KEY || "";
const logRequests = process.env.LOG_REQUESTS === "1";
createApp({ repo, aiUrl, aiKey, logRequests }).listen(port, host, () => {
  console.log(`What-Next backend  http://${host}:${port}  (AI 서버: ${aiUrl}${aiKey ? ", 접속 키 사용" : ""})`);
});
