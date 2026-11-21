import type {
  AskResult,
  AuthResult,
  CreateSkillInput,
  Equipment,
  HelpRequest,
  IdentifyEquipmentResult,
  LessonCheckResult,
  LessonFrame,
  LessonVerifyResult,
  LocateResult,
  Organization,
  Role,
  SignupInput,
  Skill,
  SkillSummary,
  StepEdit,
  User,
} from './types';

/**
 * 레슨 한 번 (AI 서버의 세션).
 * 지금 어느 단계인지는 AI 서버의 세션이 기억한다 → 화면은 단계 번호(index, 0부터)만 넘기면
 * 세션을 그 단계로 맞춘 뒤 요청한다. AI 서버가 다시 켜져 세션이 없어지면(404) 새로 만들어 이어 간다.
 */
export interface LessonApi {
  /** [해볼게요] 직후 카메라 첫 장: 이 수행자 시점의 '작업 전' 화면 */
  baseline(index: number, frame: LessonFrame): Promise<void>;
  /** 자동 확인. 응답을 쓸 수 없으면(GPU 바쁨·판정 오류) null → 이전 상태 유지 */
  check(index: number, frame: LessonFrame): Promise<LessonCheckResult | null>;
  /** [다 했어요]. signal: 확인 중 [취소] → CANCELLED */
  verify(index: number, frame: LessonFrame | null, signal?: AbortSignal): Promise<LessonVerifyResult>;
  /** "여기" 작업 위치 */
  locate(index: number, frame: LessonFrame): Promise<LocateResult>;
  /** [맞게 했어요] / [네, 같아요] */
  manualConfirm(index: number): Promise<void>;
  /** 질문. 답하지 못하면 서버가 전수자에게 자동으로 전달한다. signal: [취소] → CANCELLED */
  ask(index: number, question: string, signal?: AbortSignal): Promise<AskResult>;
  /** AI가 답했어도 수행자가 원하면 전수자에게 보낸다 */
  escalate(index: number, question: string): Promise<AskResult>;
  /** 이 레슨에서 보낸 질문 중 전수자가 답한 것 */
  answers(): Promise<{ requestId: string; answer: string }[]>;
  /**
   * 사용자 행동 기록 (AI 팀 실험 로그, AI_API_GUIDE §5-8). 판정과 무관하고 응답을 기다리지 않는다. 실패해도 무시한다.
   * extra: lesson_pass일 때 { kind: 'ai' | 'self', rule }
   */
  event(index: number, action: LessonAction, extra?: Record<string, string | null>): void;
}

/** AI_API_GUIDE §5-8: 앱이 보내는 행동 이름 */
export type LessonAction = 'lesson_try' | 'lesson_back_to_learn' | 'lesson_claim' | 'lesson_retry' | 'lesson_pass' | 'lesson_quit';

/** 화면이 쓰는 모든 서버 기능. remote.ts가 팀 AI 서버(백엔드 중계)와 백엔드 인증 API로 구현한다. */
export interface WhatNextApi {
  // 인증 · 조직 (백엔드)
  verifyOrganization(code: string): Promise<Organization>;
  login(input: { email: string; password: string; role: Role; organizationId: string }): Promise<AuthResult>;
  /** 회원가입 후 바로 로그인된 상태(토큰)를 돌려준다 */
  signup(input: SignupInput): Promise<AuthResult>;
  me(): Promise<User>;

  // 장비 (승인된 작업을 장비 이름으로 묶은 것)
  listEquipments(): Promise<Equipment[]>;
  /** 카메라 프레임 한 장으로 장비를 알아본다 (AI) */
  identifyEquipment(frame: LessonFrame): Promise<IdentifyEquipmentResult>;

  // 전수자: Skill 등록 · 분석 · 검토 · 승인
  /** signal: 화면의 [업로드 멈추기] → CANCELLED */
  createSkill(input: CreateSkillInput, onProgress?: (pct: number) => void, signal?: AbortSignal): Promise<SkillSummary>;
  listMySkills(): Promise<SkillSummary[]>;
  getSkill(id: string): Promise<Skill>;
  /** 단계 하나 고치기 (보낸 칸만). 승인된 작업은 고칠 수 없다 */
  editStep(id: string, stepId: string, edit: StepEdit): Promise<Skill>;
  /** 여러 단계를 한 번에 고치기 (초안 검토의 빈 단계 채우기) */
  editSteps(id: string, edits: Record<string, StepEdit>): Promise<Skill>;
  deleteStep(id: string, stepId: string): Promise<Skill>;
  /** 작업 이름 수정 (승인 전만) */
  renameSkill(id: string, title: string): Promise<void>;
  approveSkill(id: string): Promise<void>;
  /** 분석 실패한 작업 다시 분석 */
  reanalyzeSkill(id: string): Promise<SkillSummary>;

  // 수행자: 승인된 Skill · 레슨
  listApprovedSkills(equipmentId: string): Promise<SkillSummary[]>;
  /** 레슨용: 모든 단계의 내용(시연 구간·참고 사진 포함)을 한 번에 받는다 */
  getLesson(skillId: string): Promise<Skill>;
  openLesson(skill: Skill): LessonApi;

  // 도움 요청
  listMyHelpRequests(): Promise<HelpRequest[]>;
  listReceivedHelpRequests(): Promise<HelpRequest[]>;
  /** 답변 등록 · 수정 (같은 경로로 덮어쓴다) */
  answerHelpRequest(request: HelpRequest, answer: string): Promise<HelpRequest>;
  /** 내 목록에서만 숨긴다 (이 휴대폰에서). 상대방 목록과 서버의 요청은 그대로 */
  hideHelpRequest(role: Role, id: string): Promise<void>;

  // 푸시 알림 (백엔드)
  /** 이 기기의 Expo 푸시 토큰을 로그인한 계정에 등록한다. 같은 토큰을 다시 보내면 지금 계정으로 옮겨진다 */
  registerPushToken(token: string): Promise<void>;
}
