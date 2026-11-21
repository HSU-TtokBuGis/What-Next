// frontend/.env 파일에서 바꿀 수 있다 (EXPO_PUBLIC_ 접두사만 앱에 들어감).
//   EXPO_PUBLIC_API_BASE_URL=http://192.168.0.12:8080
// 앱은 백엔드 주소 하나만 부르고, 백엔드가 /api/* 를 AI 서버로 중계한다 (ai/AI_API_GUIDE.md §1-2).
// 개발 중에는 가짜 AI 서버(http://<PC IP>:8800)를 바로 넣어도 레슨·전수자 기능을 시험할 수 있다 (로그인은 백엔드 필요).
// 실제 기기에서 테스트할 때 localhost는 휴대폰 자신을 가리키므로, 서버 PC의 IP나 배포 주소를 써야 한다.
// AI 서버 접속 키(X-Access-Key)는 앱에 넣지 않는다. 백엔드만 가진다.

export const API_BASE_URL = (process.env.EXPO_PUBLIC_API_BASE_URL ?? 'http://localhost:8080').replace(/\/$/, '');

/** 서버가 주는 미디어 경로(/api/skills/.../clip/...mp4)를 앱에서 열 수 있는 주소로 */
export function mediaUrl(path: string | null | undefined) {
  if (!path) return null;
  return path.startsWith('/') ? `${API_BASE_URL}${path}` : path;
}

/** 타임아웃 (ms) — AI_API_GUIDE §2-2 권장값 */
export const TIMEOUT = {
  default: 15_000,
  /** 자동 확인 · "여기" · 작업 전 화면 */
  check: 15_000,
  /** [다 했어요] */
  claim: 20_000,
  ask: 45_000,
  recognize: 15_000,
  approve: 120_000,
  upload: 600_000,
};

/** 분석 상태 폴링 주기 (ms) */
export const POLL_INTERVAL = 3_000;

/**
 * 레슨 해보기 중 판정 차례 (ms, AI 서버 권장 0.5초).
 * 휴대폰이 멈춰 있을 때만, 앞 요청의 응답이 온 뒤에만 보내서 실제로는 더 드물게 간다.
 */
export const LESSON_CHECK_INTERVAL = 500;

/** 해보기 중 "여기" 작업 위치를 찾는 최소 간격 (ms, AI 서버 권장 0.9초) */
export const LOCATE_INTERVAL = 900;

/** 질문을 전수자에게 보낸 뒤 답 도착 확인 주기 (ms) */
export const ANSWER_POLL_INTERVAL = 4_000;
