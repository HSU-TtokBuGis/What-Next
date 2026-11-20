export type ApiErrorCode =
  | 'NETWORK' // 연결 없음 / 서버에 닿지 않음
  | 'TIMEOUT'
  | 'UNAUTHORIZED' // 401
  | 'FORBIDDEN' // 403 (다른 조직 정보 등)
  | 'NOT_FOUND'
  | 'INVALID_CREDENTIALS'
  | 'ROLE_MISMATCH'
  | 'INVALID_ORG_CODE'
  | 'EMAIL_TAKEN' // 409 이미 가입된 이메일
  | 'CANCELLED' // 사용자가 요청을 취소함 (서버 응답 아님)
  | 'STALE' // 409 단계가 바뀐 뒤 도착한 판정 → 무시
  | 'AI_UNAVAILABLE' // AI 서버가 꺼졌거나 접속 키 문제 (백엔드 502·504 · AI 401)
  | 'UNAVAILABLE' // 503 그 기능을 지금 쓸 수 없음 (예: 장비 인식기 없음)
  | 'TOO_LARGE' // 413 영상이 너무 큼
  | 'FILE' // 단말 파일을 열지 못함
  | 'NO_ENDPOINT' // 404 백엔드에 아직 없는 경로
  | 'SERVER'
  | string;

export class ApiError extends Error {
  status: number;
  code: ApiErrorCode;

  constructor(code: ApiErrorCode, message: string, status = 0) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

/** 사용자가 [취소]로 멈춘 요청 → 오류로 안내하지 않는다 */
export function isCancelled(e: unknown) {
  return e instanceof ApiError && e.code === 'CANCELLED';
}

export function isNetworkError(e: unknown) {
  return e instanceof ApiError && (e.code === 'NETWORK' || e.code === 'TIMEOUT');
}

/** 사용자에게 보여 줄 문구. 오류 코드나 사용자를 탓하는 표현은 쓰지 않는다. */
export function errorMessage(e: unknown, fallback = '잠시 후 다시 시도해 주세요.') {
  if (e instanceof ApiError) {
    if (e.code === 'NETWORK') return '네트워크 연결이 필요합니다.';
    if (e.code === 'TIMEOUT') return '응답이 늦어지고 있어요. 다시 시도해 주세요.';
    if (e.code === 'AI_UNAVAILABLE') return 'AI 서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.';
    if (e.code === 'NO_ENDPOINT') return '서버에 아직 준비되지 않은 기능이에요.';
    if (e.code === 'TOO_LARGE') return '영상이 너무 커요. 화질을 낮추거나 더 짧게 촬영해 주세요.';
    return e.message || fallback;
  }
  return fallback;
}
