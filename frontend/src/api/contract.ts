import type {
  AskInput,
  AskResult,
  AuthResult,
  CreateSkillInput,
  Equipment,
  HelpRequest,
  IdentifyEquipmentResult,
  LessonCheckResult,
  LessonVerifyResult,
  Organization,
  Role,
  SignupInput,
  Skill,
  SkillSummary,
  Step,
  User,
} from './types';

export type LessonFrameInput = { skillId: string; stepOrder: number; imageUri: string | null };

/** 화면이 쓰는 모든 서버 기능. mock.ts와 remote.ts가 같은 모양으로 구현한다. */
export interface WhatNextApi {
  // 인증 · 조직
  verifyOrganization(code: string): Promise<Organization>;
  login(input: { email: string; password: string; role: Role; organizationId: string }): Promise<AuthResult>;
  /** 회원가입 후 바로 로그인된 상태(토큰)를 돌려준다 */
  signup(input: SignupInput): Promise<AuthResult>;
  me(): Promise<User>;

  // 장비
  listEquipments(): Promise<Equipment[]>;
  /** 카메라 프레임 한 장으로 장비를 알아본다 (AI) */
  identifyEquipment(imageUri: string): Promise<IdentifyEquipmentResult>;

  // 전수자: Skill 등록 · 분석 · 검토 · 승인
  /** signal: 화면의 [업로드 멈추기] → CANCELLED */
  createSkill(input: CreateSkillInput, onProgress?: (pct: number) => void, signal?: AbortSignal): Promise<SkillSummary>;
  listMySkills(): Promise<SkillSummary[]>;
  getSkill(id: string): Promise<Skill>;
  /** 단계 전체 덮어쓰기. 승인된 작업을 고치면 서버가 REVIEW_PENDING으로 되돌린다 */
  updateSteps(id: string, steps: Step[]): Promise<Skill>;
  /** 작업 이름 수정 (상태는 그대로) */
  renameSkill(id: string, title: string): Promise<SkillSummary>;
  /** 작업 삭제 (영상·단계 포함, 수행자 목록에서도 사라짐) */
  deleteSkill(id: string): Promise<void>;
  approveSkill(id: string): Promise<Skill>;
  reanalyzeSkill(id: string): Promise<SkillSummary>;

  // 수행자: 승인된 Skill · 레슨 · 질문
  listApprovedSkills(equipmentId: string): Promise<SkillSummary[]>;
  checkLesson(input: LessonFrameInput): Promise<LessonCheckResult>;
  /** signal: '다 했어요' 확인 중 [취소] → CANCELLED */
  verifyLesson(input: LessonFrameInput, signal?: AbortSignal): Promise<LessonVerifyResult>;
  /** signal: 질문 시트의 [취소] · 시트 닫기 → CANCELLED */
  ask(input: AskInput, signal?: AbortSignal): Promise<AskResult>;

  // 도움 요청
  createHelpRequest(input: { skillId: string; stepOrder: number; question: string }): Promise<HelpRequest>;
  listMyHelpRequests(): Promise<HelpRequest[]>;
  listReceivedHelpRequests(): Promise<HelpRequest[]>;
  /** 답변 등록 · 수정 (같은 경로로 덮어쓴다) */
  answerHelpRequest(id: string, answer: string): Promise<HelpRequest>;
  /** 수행자: 답변 전 질문 수정 (답변 후에는 409 ALREADY_ANSWERED) */
  updateHelpRequest(id: string, question: string): Promise<HelpRequest>;
  /**
   * 내 목록에서 삭제.
   * 수행자: 답변 전이면 요청 취소(전수자 목록에서도 사라짐), 답변 후면 내 목록에서만 숨김.
   * 전수자: 답변한 요청만, 내 받은 목록에서만 숨김.
   */
  deleteHelpRequest(id: string): Promise<void>;
}
