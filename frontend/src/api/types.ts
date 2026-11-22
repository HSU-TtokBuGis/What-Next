// 화면이 쓰는 데이터 모양. 팀 AI 서버(ai/AI_API_GUIDE.md)의 응답은 remote.ts · lesson.ts가 이 모양으로 바꾼다.
// 로그인·회원가입·조직은 백엔드 몫이라 docs/API.md의 모양을 그대로 쓴다.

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

/**
 * 장비. AI 서버에는 장비 목록·장비 id가 없고, 작업(Skill)마다 장비 이름(equipment)만 있다.
 * 그래서 승인된 작업을 장비 이름으로 묶어 만들고, id도 장비 이름을 그대로 쓴다.
 */
export type Equipment = {
  id: string;
  name: string;
  /** 이 장비로 따라 할 수 있는 승인된 작업 수 */
  skillCount: number;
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

/**
 * 단계 확인 방식 (AI 서버 capability)
 * AUTO_VERIFY·AI_ASSIST: AI가 카메라로 완료를 확인 / ASSISTED_MANUAL: 사람이 확인(AI 참고 의견) / MANUAL_ONLY: 사람이 확인
 */
export type Capability = 'AUTO_VERIFY' | 'AI_ASSIST' | 'ASSISTED_MANUAL' | 'MANUAL_ONLY';

export type VisualCheck = {
  /** AI가 카메라로 완료를 확인하는 단계인가 (visual_check.available) */
  enabled: boolean;
  /** 완료 기준: 화면에서 확인할 상태. 여러 개면 줄바꿈으로 잇는다 */
  expectedState: string | null;
};

/** 전수자 시연 구간. url은 그 구간만 잘린 mp4 (처음부터 재생하면 된다) */
export type Clip = { startSec: number; endSec: number; url: string | null };

/** AI 서버의 완료 기준 경고 (고칠 때마다 서버가 다시 계산) */
export type CriteriaLint = {
  code: string; // VIEWPOINT(촬영 방향 표현) · MULTI(조건이 여러 개) 등
  criterion: string;
  message: string;
};

export type Step = {
  /** AI 서버의 단계 id (s01 …). 단계를 지워도 바뀌지 않는다 */
  stepId: string;
  order: number; // 1부터
  instruction: string; // 행동 지시 (화면의 단계 제목)
  /** 전수자가 영상에서 실제로 한 말 (읽기 전용, 없으면 null) */
  description: string | null;
  warning: string | null; // 주의사항 (여러 개면 줄바꿈)
  expertTip: string | null; // Expert Tip
  visualTarget: string | null; // 봐야 할 대상
  /** 대상이 있는 곳 (예: 손잡이) */
  where: string | null;
  visualCheck: VisualCheck;
  capability: Capability | null;
  /** 해보기에서 [맞게 했어요](직접 확인)를 보여도 되는가 */
  manualAllowed: boolean;
  /** 해보기에서 "여기" 위치를 찾을 수 있는 단계인가 */
  locatable: boolean;
  /** 완료 기준 경고 (초안 검토에서만) */
  lint: CriteriaLint[];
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
  /** ANALYZING일 때 지금 하는 일 (예: 음성 인식 중) */
  progressMessage?: string | null;
  stepCount: number;
  failureReason: FailureReason | null;
  updatedAt: string; // ISO-8601 (모르면 빈 문자열)
};

export type Skill = SkillSummary & {
  steps: Step[];
  /** 승인을 막는 검증 오류 (초안 검토) */
  validationErrors: string[];
};

export type CreateSkillInput = {
  title: string;
  /** 장비 이름 (목록에서 고르거나 직접 입력) */
  equipmentName: string;
  videoUri: string; // 단말 파일 경로 (file://...)
};

/** 단계 고치기: 보낸 칸만 바뀐다 */
export type StepEdit = {
  instruction?: string;
  /** 완료 기준 (한 줄에 하나) */
  complete?: string[];
  target?: string;
  where?: string;
  tip?: string;
  /** 주의사항 (한 줄에 하나) */
  warnings?: string[];
};

// ── 레슨 (수행자가 전수자의 실행 방법을 따라 하는 과정) ──

/** 해보기 중 AI가 카메라 프레임을 보고 판단한 진행 상태 */
export type LessonCheckState =
  | 'READY' // 준비: 대상을 화면에 비춰 주세요
  | 'OBSERVING' // 관찰: AI가 지켜보는 중
  | 'CHECKING' // AI 확인 중
  | 'PROGRESSING' // 진행: 변화 감지
  | 'ALMOST' // 거의: 완료 장면과 유사
  | 'HOLDING' // 유지: 그대로 유지
  | 'NOT_STARTED' // 시작 전: 작업 전과 같음
  | 'OUT_OF_VIEW' // 시야 주의: 대상이 화면 밖
  | 'MANUAL'; // 직접 확인 단계

/**
 * Visual Target 위치: 보낸 카메라 프레임(세로로 바로 세운 사진) 기준 비율 0~1.
 * x·y는 왼쪽 위 모서리, width·height는 크기. 화면 좌표로 바꾸는 일은 앱이 한다.
 */
export type TargetBox = { x: number; y: number; width: number; height: number };

export type LessonCheckResult = {
  state: LessonCheckState;
  progress: number; // 완료까지 0~100
  message: string | null;
  /** 봐야 할 대상의 위치 (찾지 못했으면 null · 생략) */
  target?: TargetBox | null;
  /** 서버가 통과를 확정했다 → 통과 시트 */
  confirmed?: boolean;
  /** AI 판정 규칙 이름 (evidence.rule). 통과 기록(lesson_pass)에 함께 보낸다 */
  rule?: string | null;
};

/** 프레임 한 장: base64는 JPEG (data: 접두사가 있어도 된다) */
export type LessonFrame = {
  base64: string;
  width?: number;
  height?: number;
  /** 찍은 시각(ms) · 찍는 데 걸린 시간(ms): AI 서버 실험 로그용 실기기 속도 기록 (판정과 무관, AI_API_GUIDE §5-5 meta) */
  capturedAt?: number;
  captureMs?: number;
};

export type LessonVerifyResult = {
  result: 'PASS' | 'RETRY';
  verifiedBy: 'AI' | 'MANUAL';
  /**
   * RETRY일 때
   * UNCONFIRMED: AI가 아직 확인 못 함 · NOT_STARTED: 작업 전과 같음(hint)
   * MANUAL: 사람이 확인하는 단계 · ERROR: 확인 요청이 실패함
   */
  reason: 'UNCONFIRMED' | 'NOT_STARTED' | 'MANUAL' | 'ERROR' | null;
  /** AI 판정 규칙 이름 (evidence.rule). 통과 기록(lesson_pass)에 함께 보낸다 */
  rule?: string | null;
  /** 서버의 잘못된 행동 안내 문구 (있을 때만) */
  hint?: string | null;
  /** 직접 확인 단계에서 AI도 완료 장면과 비슷하다고 봤는가 */
  aiSimilar?: boolean;
};

/** "여기" 위치 찾기 결과. method가 dino_patch면 덜 정확해서 두 번 연속 비슷할 때만 그린다 */
export type LocateResult = { box: TargetBox; method: string | null } | null;

// ── AI 질문 · 답변 ──

/** LESSON_GUIDE: 레슨 안내(승인된 단계 내용) · EXPERT_VIDEO: 전수자 영상 · EXPERT_ANSWER: 전수자 답변 · MANUAL: 설명서 */
export type AnswerSourceType = 'LESSON_GUIDE' | 'EXPERT_VIDEO' | 'EXPERT_ANSWER' | 'MANUAL';

export type AnswerSource = {
  type: AnswerSourceType;
  stepOrder: number | null;
  clip: Clip | null;
};

export type AskResult = {
  /** false면 AI가 답하지 못해 서버가 전수자에게 질문을 자동으로 전달했다 */
  answerable: boolean;
  answer: string | null;
  source: AnswerSource | null;
  /** 전수자에게 전달된 요청 번호 (전달됐을 때만) */
  requestId: string | null;
  /** 안전 관련 질문(연기·감전 등) → 경고색으로 보여 준다 */
  safety: boolean;
  /** 전달했지만 참고할 만한 전수자 원문 (확실하지 않음) */
  related: string | null;
};

/** 카메라 장비 인식 결과 (Figma 4.1-07 장비 인식) */
export type IdentifyEquipmentResult = {
  /** 알아본 장비. 못 알아보거나 후보가 여럿이면 null */
  equipment: Equipment | null;
  /** 비슷한 후보가 여럿일 때 고를 장비들 */
  candidates: Equipment[];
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
