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

/** 서버 공통 오류 응답: { "code": "ROLE_MISMATCH", "message": "..." } */
async function toApiError(res: Response) {
  let code = 'SERVER';
  let message = '';
  try {
    const body = await res.json();
    code = body?.code ?? code;
    message = body?.message ?? '';
  } catch {
    // 본문이 JSON이 아니면 상태 코드로만 판단
  }
  if (res.status === 401 && code === 'SERVER') code = 'UNAUTHORIZED';
  if (res.status === 403 && code === 'SERVER') code = 'FORBIDDEN';
  if (res.status === 404 && code === 'SERVER') code = 'NOT_FOUND';
  return new ApiError(code, message, res.status);
}

export async function request<T>(
  method: Method,
  path: string,
  options: { body?: unknown; form?: FormData; timeout?: number; signal?: AbortSignal } = {},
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
  if (options.form) {
    body = options.form;
  } else if (options.body !== undefined) {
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

/** fetch는 업로드 진행률을 주지 않아서 영상 업로드만 XMLHttpRequest를 쓴다. */
export function uploadWithProgress<T>(path: string, form: FormData, onProgress?: (pct: number) => void, signal?: AbortSignal): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    // [업로드 멈추기]: 전송을 끊고 CANCELLED로 끝낸다
    if (signal?.aborted) {
      reject(new ApiError('CANCELLED', '업로드를 멈췄어요.'));
      return;
    }
    signal?.addEventListener('abort', () => xhr.abort());
    xhr.onabort = () => reject(new ApiError('CANCELLED', '업로드를 멈췄어요.'));
    xhr.open('POST', `${API_BASE_URL}${path}`);
    xhr.timeout = TIMEOUT.upload;
    xhr.setRequestHeader('Accept', 'application/json');
    if (authToken) xhr.setRequestHeader('Authorization', `Bearer ${authToken}`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      let body: any = undefined;
      try {
        body = xhr.responseText ? JSON.parse(xhr.responseText) : undefined;
      } catch {
        body = undefined;
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as T);
      else {
        const err = new ApiError(
          body?.code ?? (xhr.status === 401 ? 'UNAUTHORIZED' : 'SERVER'),
          body?.message ?? '업로드에 실패했어요.',
          xhr.status,
        );
        notifyUnauthorized(err);
        reject(err);
      }
    };
    xhr.onerror = () => reject(new ApiError('NETWORK', '네트워크 오류'));
    xhr.ontimeout = () => reject(new ApiError('TIMEOUT', '업로드 시간 초과'));
    xhr.send(form);
  });
}

/** React Native FormData 파일 항목 */
export function fileField(uri: string, name: string, type: string) {
  return { uri, name, type } as unknown as Blob;
}
