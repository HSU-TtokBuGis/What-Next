// 백엔드 호출 (앱은 백엔드 주소 하나만 안다. AI 경로 /api/*는 백엔드가 AI 서버로 중계한다)
import AsyncStorage from "@react-native-async-storage/async-storage";
import { Platform } from "react-native";

const K_BASE = "wn.baseUrl", K_USER = "wn.user", K_ENV = "wn.envBaseUrl";

export type Role = "expert" | "performer";
export type User = { user_id: string; role: Role; name?: string | null };

const defaultBase = () => {
  if (Platform.OS === "web" && typeof location !== "undefined") {
    const q = new URLSearchParams(location.search).get("api");
    if (q) return q;
    return `${location.protocol}//${location.hostname}:8900`;
  }
  return process.env.EXPO_PUBLIC_API_URL || "http://192.168.0.2:8900";
};

let base = "";
let user: User | null = null;

export async function loadConfig() {
  // 실행기가 준 주소(EXPO_PUBLIC_API_URL)가 바뀌면(터널 주소는 실행마다 다름) 그 주소를 쓴다. 같으면 설정 화면에서 바꾼 값 유지
  const env = process.env.EXPO_PUBLIC_API_URL || "";
  try {
    const seen = await AsyncStorage.getItem(K_ENV);
    if (env && env !== seen) { await AsyncStorage.setItem(K_ENV, env); await AsyncStorage.setItem(K_BASE, env); }
    base = (await AsyncStorage.getItem(K_BASE)) || defaultBase();
  } catch { base = defaultBase(); }
  if (Platform.OS === "web" && typeof location !== "undefined" && new URLSearchParams(location.search).get("api")) base = defaultBase();
  try { const u = await AsyncStorage.getItem(K_USER); user = u ? JSON.parse(u) : null; } catch { user = null; }
  return { base, user };
}
export const getBase = () => base;
export async function setBase(url: string) {
  base = url.trim().replace(/\/+$/, "");
  try { await AsyncStorage.setItem(K_BASE, base); } catch { /* 저장 실패해도 이번 실행엔 쓴다 */ }
}
export const getUser = () => user;
export async function setUser(u: User | null) {
  user = u;
  try { if (u) await AsyncStorage.setItem(K_USER, JSON.stringify(u)); else await AsyncStorage.removeItem(K_USER); } catch { /* 무시 */ }
}

/** 상대 경로(/api/...) → 백엔드 절대 주소 (이미지·영상 URL) */
export const abs = (p?: string | null) => (!p ? "" : /^(https?:|data:|blob:|file:)/.test(p) ? p : base + p);

export class ApiError extends Error {
  status: number; code?: string;
  constructor(status: number, message: string, code?: string) { super(message); this.status = status; this.code = code; }
}

export async function api<T = any>(method: string, path: string, body?: unknown, timeoutMs = 30000): Promise<T> {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), timeoutMs);
  let r: Response;
  try {
    r = await fetch(base + path, {
      method, signal: ctl.signal,
      headers: { "Content-Type": "application/json", ...(user ? { "X-User-Id": user.user_id } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e: any) {
    throw new ApiError(0, e?.name === "AbortError" ? "응답이 늦어요. 잠시 후 다시 해 주세요." : "서버에 연결하지 못했어요", "NETWORK");
  } finally { clearTimeout(t); }
  let j: any = null;
  try { j = await r.json(); } catch { /* 본문 없음 */ }
  if (!r.ok) throw new ApiError(r.status, (j && j.error) || `오류 ${r.status}`, j && j.code);
  return j as T;
}

export const userHeaders = (): Record<string, string> => (user ? { "X-User-Id": user.user_id } : {});
