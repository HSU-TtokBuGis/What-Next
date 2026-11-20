// 프론트엔드 ↔ 백엔드 데이터 계약. docs/API.md와 같은 내용을 유지한다.
// Step 필드는 ai/src/structuring/adapter.py 의 초안 스키마(snake_case)를 camelCase로 옮긴 것이다.

export type Role = 'EXPERT' | 'PERFORMER'; // 업무 전수자 | 업무 수행자

export type Organization = { id: string; name: string };

export type User = {
  id: string;
  name: string;
  email: string;
  role: Role;
  organization: Organization;
};

export type AuthResult = { token: string; user: User };

export type SignupInput = { name: string; email: string; password: string; role: Role; organizationId: string };

export type EquipmentType = 'PRINTER_3D' | 'RASPBERRY_PI';

export type Equipment = {
  id: string;
  name: string; // 예: Ender-3 3D 프린터
  code: string; // 장비번호 예: 3DP-01
  type: EquipmentType;
  typeLabel: string; // 예: 3D 프린터
};

/** UPLOADING은 단말에서만 쓰는 상태(서버 응답에는 없음) */
export type SkillStatus = 'UPLOADING' | 'ANALYZING' | 'REVIEW_PENDING' | 'APPROVED' | 'FAILED';

export type FailureReason =
  | 'SPEECH_UNCLEAR' // 음성 불명확
  | 'EQUIPMENT_NOT_VISIBLE' // 장비 시야
  | 'EQUIPMENT_NOT_IDENTIFIED' // 장비 식별
  | 'FRAME_EXTRACTION_FAILED' // 영상에서 분석할 장면(프레임)을 뽑지 못함
  | 'UPLOAD_FAILED'
  | 'UNKNOWN';

export type VisualCheck = {
  enabled: boolean;
  /** 완료 기준: 화면에서 확인할 기대 상태 (예: "레버가 끝까지 눌려 있음") */
  expectedState: string | null;
};

export type Clip = { startSec: number; endSec: number };

export type Step = {
  order: number; // 1부터
  instruction: string; // 행동 지시 (화면의 단계 제목)
  description: string | null; // 보조 설명
  warning: string | null; // 주의사항
  expertTip: string | null; // Expert Tip
  visualTarget: string | null; // 봐야 할 대상
  visualCheck: VisualCheck;
  needsReview: boolean;
  reviewNotes: string[];
  /** 레슨 '배우기'에서 보여 줄 전수자 영상 구간 */
  clip: Clip | null;
  /** 영상이 없을 때 대체로 보여 줄 사진 (시작 전 / 완료 장면) */
  beforeImageUrl: string | null;
  afterImageUrl: string | null;
};

export type SkillSummary = {
  id: string;
  title: string;
  equipment: Equipment;
  status: SkillStatus;
  /** ANALYZING일 때 0~100 */
  progress: number | null;
  stepCount: number;
  failureReason: FailureReason | null;
  updatedAt: string; // ISO-8601
};

export type Skill = SkillSummary & {
  videoUrl: string | null;
  steps: Step[];
};

export type CreateSkillInput = {
  title: string;
  equipmentId: string;
  videoUri: string; // 단말 파일 경로 (file://...)
};

// ── 레슨 (수행자가 전수자의 실행 방법을 따라 하는 과정) ──

/** 해보기 중 AI가 카메라 프레임을 보고 판단한 진행 상태 */
export type LessonCheckState =
  | 'READY' // 준비: 대상을 화면에 비춰 주세요
  | 'OBSERVING' // 관찰: 대상 감지
  | 'CHECKING' // AI 확인 중
  | 'PROGRESSING' // 진행: 변화 감지
  | 'ALMOST' // 거의: 완료 장면과 유사
  | 'HOLDING' // 유지: 그대로 유지
  | 'NOT_STARTED' // 시작 전: 작업 전과 같음
  | 'OUT_OF_VIEW' // 시야 주의: 대상이 화면 밖
  | 'MANUAL'; // 직접 확인: AI가 판단하기 어려움

/**
 * Visual Target 위치: 보낸 카메라 프레임(세로로 바로 세운 사진) 기준 비율 0~1.
 * x·y는 왼쪽 위 모서리, width·height는 크기. 화면 좌표로 바꾸는 일은 앱이 한다.
 */
export type TargetBox = { x: number; y: number; width: number; height: number };

export type LessonCheckResult = {
  state: LessonCheckState;
  progress: number; // 완료까지 0~100
  message: string | null;
  /** 봐야 할 대상의 위치 (찾지 못했거나 아직 지원 안 하면 null · 생략) */
  target?: TargetBox | null;
};

export type LessonVerifyResult = {
  result: 'PASS' | 'RETRY';
  verifiedBy: 'AI' | 'MANUAL';
  /** RETRY일 때: UNCONFIRMED(AI가 아직 확인 못 함) | NOT_STARTED(작업 전과 같음) */
  reason: 'UNCONFIRMED' | 'NOT_STARTED' | null;
};

// ── AI 질문 · 답변 ──

export type AnswerSourceType = 'EXPERT_VIDEO' | 'EXPERT_ANSWER' | 'MANUAL';

export type AnswerSource = {
  type: AnswerSourceType;
  stepOrder: number | null;
  clip: Clip | null;
};

export type AskInput = {
  skillId: string;
  stepOrder: number;
  question: string;
  imageUri: string | null; // 질문 시점 카메라 프레임 (서버 분석 후 폐기, 단말에도 저장하지 않음)
};

export type AskResult = {
  answerable: boolean;
  answer: string | null;
  source: AnswerSource | null;
  /** answerable=false일 때 이유: NO_EVIDENCE(승인된 작업 내용에 근거 없음) | EQUIPMENT_NOT_FOUND(질문 프레임에서 장비를 못 찾음) */
  reason?: 'NO_EVIDENCE' | 'EQUIPMENT_NOT_FOUND' | null;
};

/** 카메라 장비 인식 결과 (Figma 4.1-07 장비 인식) */
export type IdentifyEquipmentResult = {
  /** 알아본 장비. 못 알아보면 null */
  equipment: Equipment | null;
  confidence: number | null;
};

// ── 도움 요청 ──

export type HelpRequestStatus = 'UNANSWERED' | 'ANSWERED';

export type HelpRequest = {
  id: string;
  skillId: string;
  skillTitle: string;
  equipmentName: string;
  stepOrder: number;
  question: string;
  requesterName: string;
  status: HelpRequestStatus;
  answer: string | null;
  createdAt: string;
  answeredAt: string | null;
};
