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
  | 'ALREADY_ANSWERED' // 409 답변이 달린 요청은 질문 수정 불가
  | 'CANCELLED' // 사용자가 요청을 취소함 (서버 응답 아님)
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
    return e.message || fallback;
  }
  return fallback;
}
