// frontend/.env 파일에서 바꿀 수 있다 (EXPO_PUBLIC_ 접두사만 앱에 들어감).
//   EXPO_PUBLIC_USE_MOCK=false
//   EXPO_PUBLIC_API_BASE_URL=http://192.168.0.12:8080
// 실제 기기에서 테스트할 때 localhost는 휴대폰 자신을 가리키므로, 서버 PC의 IP나 배포 주소를 써야 한다.

export const USE_MOCK = (process.env.EXPO_PUBLIC_USE_MOCK ?? 'true') !== 'false';

export const API_BASE_URL = (process.env.EXPO_PUBLIC_API_BASE_URL ?? 'http://localhost:8080').replace(/\/$/, '');

/** 일반 요청 / AI 응답(질문·검증) / 영상 업로드 타임아웃 (ms) */
export const TIMEOUT = {
  default: 15_000,
  ai: 30_000,
  upload: 300_000,
};

/** 분석 상태 폴링 주기 (ms) */
export const POLL_INTERVAL = 3_000;

/** 레슨 해보기 중 프레임 전송 주기 (ms) */
export const LESSON_CHECK_INTERVAL = 2_500;
