import { API_BASE_URL, TIMEOUT } from './config';
import { ApiError } from './errors';

let authToken: string | null = null;
export function setAuthToken(token: string | null) {
  authToken = token;
}

/** 토큰이 만료·무효(401)일 때 실행할 동작. AuthProvider가 등록한다 (로그아웃 → 로그인 화면) */
let unauthorizedHandler: (() => void) | null = null;
export function onUnauthorized(handler: (() => void) | null) {
  unauthorizedHandler = handler;
}
function notifyUnauthorized(err: ApiError) {
  // 로그인 시도 자체의 실패(이메일·비밀번호 불일치)는 만료가 아니다
  if (err.status === 401 && err.code !== 'INVALID_CREDENTIALS' && authToken) unauthorizedHandler?.();
}

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

/**
 * 경로 안에 넣는 id 한 칸. 화면 주소(딥 링크)로 받은 값이 '/'·'..'·'?'를 담고 있어도
 * 다른 API 경로로 바뀌지 않게 인코딩한다 (보통 id는 영문·숫자·_라 그대로 나간다)
 */
export const seg = (value: string | number) => encodeURIComponent(String(value));

/**
 * 오류 응답은 두 가지 모양이 온다.
 * - 백엔드: { "isSuccess": false, "code": "...", "message": "..." }
 * - AI 서버(백엔드가 그대로 중계): { "error": "사람이 읽는 설명", "stale"?: true, "code"?: "ACCESS_KEY" }
 */
function parseError(status: number, body: any) {
  let code: string = body?.code ?? 'SERVER';
  const message: string = body?.message ?? body?.error ?? '';
  // Step이 바뀐 뒤 도착한 판정 → 조용히 무시한다
  if (status === 409 && body?.stale) code = 'STALE';
  // AI 서버 접속 키 문제는 앱 사용자에게 'AI 서버 연결 실패'로 보여 준다
  if (status === 401 && code === 'ACCESS_KEY') code = 'AI_UNAVAILABLE';
  // 백엔드: AI 서버와 통신 실패 502 AI_502 · 시간 초과 504 AI_504
  if (status === 502 || status === 504) code = 'AI_UNAVAILABLE';
  // 백엔드에 아직 없는 경로 (404 GLOBAL_404) — AI 서버의 '없는 세션·작업' 404와 구분한다
  if (status === 404 && code === 'GLOBAL_404') code = 'NO_ENDPOINT';
  if (status === 503 && code === 'SERVER') code = 'UNAVAILABLE';
  if (status === 401 && code === 'SERVER') code = 'UNAUTHORIZED';
  if (status === 403 && code === 'SERVER') code = 'FORBIDDEN';
  if (status === 404 && code === 'SERVER') code = 'NOT_FOUND';
  if (status === 413 && code === 'SERVER') code = 'TOO_LARGE';
  return new ApiError(code, message, status);
}

async function toApiError(res: Response) {
  let body: any = null;
  try {
    body = await res.json();
  } catch {
    // 본문이 JSON이 아니면(예: 터널의 413 HTML) 상태 코드로만 판단
  }
  return parseError(res.status, body);
}

export async function request<T>(
  method: Method,
  path: string,
  options: { body?: unknown; timeout?: number; signal?: AbortSignal } = {},
): Promise<T> {
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, options.timeout ?? TIMEOUT.default);
  // 화면의 [취소]: 바깥 신호가 오면 같은 요청을 멈춘다
  const cancel = () => controller.abort();
  if (options.signal?.aborted) controller.abort();
  options.signal?.addEventListener('abort', cancel);
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (authToken) headers.Authorization = `Bearer ${authToken}`;
  let body: BodyInit | undefined;
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.body);
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, { method, headers, body, signal: controller.signal });
  } catch (e) {
    const aborted = (e as Error)?.name === 'AbortError';
    if (aborted && !timedOut) throw new ApiError('CANCELLED', '요청을 취소했어요.');
    throw new ApiError(aborted ? 'TIMEOUT' : 'NETWORK', aborted ? '응답 시간 초과' : '네트워크 오류');
  } finally {
    clearTimeout(timer);
    options.signal?.removeEventListener('abort', cancel);
  }

  if (!res.ok) {
    const err = await toApiError(res);
    notifyUnauthorized(err);
    throw err;
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

/** 업로드처럼 request()를 거치지 않는 요청이 붙일 로그인 헤더 */
export function authHeaders(): Record<string, string> {
  return authToken ? { Authorization: `Bearer ${authToken}` } : {};
}

/** 업로드처럼 request()를 거치지 않는 요청의 실패 응답 → ApiError (401이면 로그인 만료 처리도 한다) */
export function failedResponse(status: number, bodyText: string | null | undefined, fallback = '업로드에 실패했어요.') {
  let body: any = null;
  try {
    body = bodyText ? JSON.parse(bodyText) : null;
  } catch {
    // 본문이 JSON이 아니면(예: 터널의 413 HTML) 상태 코드로만 판단
  }
  const err = parseError(status, body);
  if (!err.message) err.message = fallback;
  notifyUnauthorized(err);
  return err;
}

/**
 * 웹 업로드: 본문 = Blob(또는 그 조각) bytes 그대로 (JSON·multipart 아님).
 * fetch는 업로드 진행률을 주지 않아서 XMLHttpRequest를 쓴다. onSent: 지금까지 보낸 bytes.
 * 휴대폰(iOS·Android)은 src/api/upload.ts가 파일을 디스크에서 바로 보내는 방식을 쓴다.
 */
export function postBlob<T>(
  path: string,
  blob: Blob,
  contentType: string,
  onSent?: (bytes: number) => void,
  signal?: AbortSignal,
): Promise<T> {
  if (signal?.aborted) return Promise.reject(new ApiError('CANCELLED', '업로드를 멈췄어요.'));
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    // [업로드 멈추기]: 전송을 끊고 CANCELLED로 끝낸다
    const abort = () => xhr.abort();
    signal?.addEventListener('abort', abort);
    const done = () => signal?.removeEventListener('abort', abort);
    xhr.onabort = () => {
      done();
      reject(new ApiError('CANCELLED', '업로드를 멈췄어요.'));
    };
    xhr.open('POST', `${API_BASE_URL}${path}`);
    xhr.timeout = TIMEOUT.upload;
    xhr.setRequestHeader('Accept', 'application/json');
    xhr.setRequestHeader('Content-Type', contentType);
    if (authToken) xhr.setRequestHeader('Authorization', `Bearer ${authToken}`);
    xhr.upload.onprogress = (e) => onSent?.(e.loaded);
    xhr.onload = () => {
      done();
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve((xhr.responseText ? JSON.parse(xhr.responseText) : undefined) as T);
        } catch {
          resolve(undefined as T);
        }
      } else reject(failedResponse(xhr.status, xhr.responseText));
    };
    xhr.onerror = () => {
      done();
      reject(new ApiError('NETWORK', '네트워크 오류'));
    };
    xhr.ontimeout = () => {
      done();
      reject(new ApiError('TIMEOUT', '업로드 시간 초과'));
    };
    xhr.send(blob);
  });
}
