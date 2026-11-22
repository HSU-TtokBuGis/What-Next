// 팀 AI 서버 응답(ai/AI_API_GUIDE.md)의 모양과, 그것을 화면 데이터(types.ts)로 바꾸는 함수.
// 응답에 키가 더해지는 것은 호환되는 변경이라 여기서는 쓰는 키만 적는다 (모르는 키는 무시).

import { mediaUrl } from './config';
import type {
  AnswerSource,
  AskResult,
  Capability,
  Clip,
  CriteriaLint,
  Equipment,
  HelpRequest,
  LessonCheckResult,
  LessonVerifyResult,
  Skill,
  SkillStatus,
  SkillSummary,
  Step,
} from './types';

// ── 응답 모양 ──

export type AiClip = { start: number; end: number; url: string } | null;

export type AiSkillListItem = {
  skill_id: string;
  title: string;
  status: string;
  n_steps: number;
  equipment?: string | null;
  steps?: { step_id: string; order: number; title: string; capability?: Capability }[];
};

/** 레슨 view.step 과 GET /api/skills/{id}/steps/{step} 의 모양 */
export type AiLessonStep = {
  step_id: string;
  order: number;
  title?: string;
  instruction?: string;
  completion_criteria?: string[];
  cautions?: { text: string; correction?: string | null; origin?: string }[];
  expert_tip?: string | null;
  expert_speech?: string | null;
  visual_target?: { name?: string | null; where?: string | null } | null;
  visual_check?: { available?: boolean } | null;
  capability?: Capability;
  manual_allowed?: boolean;
  target?: { label?: string | null; locatable?: boolean } | null;
  reference_image_url?: string | null;
  reference_before_url?: string | null;
  lesson_clip?: AiClip;
};

export type AiView = {
  session_id: string;
  skill_id: string;
  step_index: number;
  n_steps: number;
  step: AiLessonStep;
};

export type AiReviewStep = {
  step_id: string;
  order: number;
  instruction: string;
  target?: string | null;
  where?: string | null;
  complete?: string[];
  mistakes?: { description: string; correction?: string }[];
  capability?: Capability;
  source_speech?: string | null;
  tip?: string | null;
  lint?: { code: string; criterion?: string; message: string }[];
  reference_image_url?: string | null;
};

export type AiReview = {
  skill_id: string;
  title: string;
  status: string;
  equipment?: string | null;
  steps: AiReviewStep[];
  validation?: { errors?: string[]; warnings?: string[] } | null;
};

export type AiJob = {
  job_id: string;
  status: 'queued' | 'running' | 'done' | 'failed';
  stage?: string | null;
  progress?: { t?: number; stage: string; message: string }[] | null;
  payload?: { skill_id?: string; title?: string; equipment?: string };
  created_at?: number;
  result?: { skill_id?: string } | null;
  error?: string | null;
};

/** 백엔드 GET /api/expert/works 한 줄: 내가 올린 영상의 분석 작업 + AI 서버의 분석 상태 · 작업(Skill) 정보 */
export type AiWork = {
  jobId: string;
  skillId: string;
  title: string | null;
  equipment: string | null;
  /** 백엔드 시각 (시간대 없는 ISO, 예: 2026-11-21T19:30:00) */
  createdAt: string | null;
  /** AI 서버에 분석 작업이 없으면(다시 켜짐 등) null */
  analysis: {
    status: AiJob['status'];
    stage?: string | null;
    progress?: { stage: string; message: string }[] | null;
    error?: string | null;
  } | null;
  /** 분석이 끝나 작업이 생겼을 때만 */
  skill: { skill_id: string; title: string; status: string; n_steps: number | null; legacy?: boolean } | null;
};

export type AiCheck = {
  status: 'COMPLETE' | 'INCOMPLETE' | 'UNKNOWN' | 'MANUAL' | 'CHECK_ERROR' | string;
  confirmed?: boolean;
  evidence?: { rule?: string; choice?: string; selfcal?: { rule?: string } | null } | null;
  hint?: { code: string; message: string } | null;
  assist?: { similar: boolean; message?: string | null } | null;
  ui?: { state?: string } | null;
};

export type AiLocate = {
  status?: string;
  guidance?: {
    target_region?: { x: number; y: number; width: number; height: number; basis?: { method?: string } } | null;
  } | null;
  match?: { method?: string } | null;
};

export type AiAnswer = {
  status: 'ANSWERED' | 'NEEDS_EXPERT';
  answer?: string | null;
  source?: 'fast_path' | 'expert_video' | 'expert_qna' | 'escalated' | string;
  step_id?: string;
  request_id?: string | null;
  safety?: boolean;
  clip?: AiClip;
  sources?: { kind?: string }[];
  related?: { text?: string } | null;
};

export type AiRequest = {
  request_id: string;
  skill_id: string;
  step_id: string;
  question: string;
  status: 'open' | 'answered';
  created_at: number;
  answer: string | null;
  answered_at: number | null;
};

export type AiRecognize = {
  recognized: boolean;
  ambiguous?: boolean;
  skill_id?: string | null;
  candidates?: { skill_id: string; similarity?: number; detector_score?: number }[];
};

// ── 바꾸는 함수 ──

export const isoFromSec = (sec: number | null | undefined) => (sec ? new Date(sec * 1000).toISOString() : '');

export function skillStatus(status: string): SkillStatus {
  return status === 'draft' ? 'REVIEW_PENDING' : 'APPROVED';
}

/** 분석 단계 → 진행률 % (AI_API_GUIDE §9) */
const STAGE_PCT: Record<string, number> = {
  queued: 2,
  stt: 5,
  activity: 15,
  observe: 20,
  structure: 60,
  validate: 72,
  references: 76,
  recognition: 80,
  refine: 85,
  capability: 90,
  targets: 95,
  done: 100,
};

export const equipmentOf = (name: string | null | undefined, skillCount = 0): Equipment => ({
  id: name ?? '',
  name: name ?? '',
  skillCount,
});

/** 승인된 작업을 장비 이름으로 묶는다 */
export function groupEquipments(skills: AiSkillListItem[]): Equipment[] {
  const counts = new Map<string, number>();
  for (const s of skills) {
    if (!s.equipment) continue;
    counts.set(s.equipment, (counts.get(s.equipment) ?? 0) + 1);
  }
  return [...counts.entries()].map(([name, n]) => equipmentOf(name, n)).sort((a, b) => a.name.localeCompare(b.name));
}

export function summaryFromList(s: AiSkillListItem): SkillSummary {
  return {
    id: s.skill_id,
    title: s.title,
    equipment: equipmentOf(s.equipment),
    status: skillStatus(s.status),
    progress: null,
    stepCount: s.n_steps,
    failureReason: null,
    updatedAt: '',
  };
}

export function summaryFromJob(job: AiJob, fallback: { skillId: string; title: string; equipmentName: string; createdAt: string }) {
  const failed = job.status === 'failed';
  const last = job.progress?.length ? job.progress[job.progress.length - 1] : null;
  const stage = job.stage ?? last?.stage ?? 'queued';
  const summary: SkillSummary = {
    id: job.payload?.skill_id ?? fallback.skillId,
    title: job.payload?.title ?? fallback.title,
    equipment: equipmentOf(job.payload?.equipment ?? fallback.equipmentName),
    status: failed ? 'FAILED' : 'ANALYZING',
    progress: failed ? null : (STAGE_PCT[stage] ?? 2),
    progressMessage: failed ? null : stage === 'queued' ? '분석 차례를 기다리는 중' : (last?.message ?? null),
    stepCount: 0,
    failureReason: failed ? 'UNKNOWN' : null,
    updatedAt: isoFromSec(job.created_at) || fallback.createdAt,
  };
  return summary;
}

function isoFromLocal(text: string | null | undefined) {
  if (!text) return '';
  const d = new Date(text);
  return Number.isNaN(d.getTime()) ? '' : d.toISOString();
}

/** 내 작업 한 줄 → 카드. 분석 중·실패면 분석 상태로, 끝났으면 작업(초안·승인) 상태로. 보여 줄 게 없으면 null */
export function summaryFromWork(w: AiWork): SkillSummary | null {
  const createdAt = isoFromLocal(w.createdAt);
  const a = w.analysis;
  if (a && a.status !== 'done') {
    return summaryFromJob(
      {
        job_id: w.jobId,
        status: a.status,
        stage: a.stage,
        progress: a.progress ?? [],
        error: a.error,
        payload: { skill_id: w.skillId, title: w.title ?? undefined, equipment: w.equipment ?? undefined },
      },
      { skillId: w.skillId, title: w.title ?? '', equipmentName: w.equipment ?? '', createdAt },
    );
  }
  // 분석은 끝났는데 작업이 없다 (AI 서버가 다시 켜짐 등) → 보여 주지 않는다
  if (!w.skill || w.skill.legacy) return null;
  return {
    id: w.skillId,
    title: w.skill.title || w.title || '',
    equipment: equipmentOf(w.equipment),
    status: skillStatus(w.skill.status),
    progress: null,
    stepCount: w.skill.n_steps ?? 0,
    failureReason: null,
    updatedAt: createdAt,
  };
}

const toClip = (c: AiClip | undefined): Clip | null => (c ? { startSec: c.start, endSec: c.end, url: mediaUrl(c.url) } : null);

const joinLines = (list: (string | null | undefined)[] | undefined) => {
  const text = (list ?? [])
    .map((x) => (x ?? '').trim())
    .filter(Boolean)
    .join('\n');
  return text || null;
};

const AI_CHECKED: Capability[] = ['AUTO_VERIFY', 'AI_ASSIST'];

export function stepFromLesson(st: AiLessonStep): Step {
  return {
    stepId: st.step_id,
    order: st.order,
    instruction: st.instruction ?? st.title ?? '',
    description: st.expert_speech?.trim() || null,
    warning: joinLines(st.cautions?.map((c) => (c.correction ? `${c.text} → ${c.correction}` : c.text))),
    expertTip: st.expert_tip?.trim() || null,
    visualTarget: st.visual_target?.name ?? st.target?.label ?? null,
    where: st.visual_target?.where ?? null,
    visualCheck: { enabled: !!st.visual_check?.available, expectedState: joinLines(st.completion_criteria) },
    capability: st.capability ?? null,
    manualAllowed: st.manual_allowed ?? true,
    locatable: !!st.target?.locatable,
    lint: [],
    clip: toClip(st.lesson_clip),
    beforeImageUrl: mediaUrl(st.reference_before_url),
    afterImageUrl: mediaUrl(st.reference_image_url),
  };
}

export function stepFromReview(skillId: string, st: AiReviewStep, draft: boolean): Step {
  // 초안(승인 전)의 참고 장면은 전수자용 경로로 받는다 (AI_API_GUIDE §5-9)
  const ref = draft
    ? `/api/expert/skills/${encodeURIComponent(skillId)}/steps/${encodeURIComponent(st.step_id)}/reference.jpg`
    : st.reference_image_url;
  const lint: CriteriaLint[] = (st.lint ?? []).map((l) => ({ code: l.code, criterion: l.criterion ?? '', message: l.message }));
  return {
    stepId: st.step_id,
    order: st.order,
    instruction: st.instruction ?? '',
    description: st.source_speech?.trim() || null,
    warning: joinLines(st.mistakes?.map((m) => m.description)),
    expertTip: st.tip?.trim() || null,
    visualTarget: st.target?.trim() || null,
    where: st.where?.trim() || null,
    visualCheck: { enabled: !!st.capability && AI_CHECKED.includes(st.capability), expectedState: joinLines(st.complete) },
    capability: st.capability ?? null,
    manualAllowed: true,
    locatable: false,
    lint,
    clip: null,
    beforeImageUrl: null,
    afterImageUrl: mediaUrl(ref),
  };
}

export function skillFromReview(r: AiReview, equipmentName: string | null): Skill {
  const draft = r.status === 'draft';
  return {
    id: r.skill_id,
    title: r.title,
    equipment: equipmentOf(r.equipment ?? equipmentName),
    status: skillStatus(r.status),
    progress: null,
    stepCount: r.steps.length,
    failureReason: null,
    updatedAt: '',
    steps: r.steps.map((st) => stepFromReview(r.skill_id, st, draft)),
    validationErrors: r.validation?.errors ?? [],
  };
}

/**
 * 자동 확인 결과 → 상태 알약 · '완료까지' 막대 (AI_API_GUIDE §6-1, 위에서부터 처음 맞는 줄)
 * 판정 오류·GPU 바쁨이면 null → 화면은 이전 상태를 그대로 두고 다음 차례에 다시 보낸다.
 */
export function checkToResult(c: AiCheck): LessonCheckResult | null {
  if (c.status === 'CHECK_ERROR' || c.ui?.state === 'CHECK_BUSY' || c.ui?.state === 'CHECK_ERROR') return null;
  const rule = c.evidence?.rule ?? '';
  const noChange = c.evidence?.selfcal?.rule === 'selfcal_no_change';
  const confirmed = !!c.confirmed;
  const r = (state: LessonCheckResult['state'], progress: number, message: string): LessonCheckResult => ({
    state,
    progress,
    message,
    confirmed,
    rule: rule || null,
  });
  if (c.assist?.similar) return r('MANUAL', 85, 'AI가 보기에 완료 장면과 비슷해요');
  if (c.assist) return r('MANUAL', noChange ? 10 : 40, 'AI가 완료 장면과 비교하는 중');
  if (c.status === 'MANUAL') return r('MANUAL', 40, '직접 확인하는 단계예요 · 다 하면 [다 했어요]');
  if (rule === 'no_target' || rule === 'target_outside_zone') return r('OUT_OF_VIEW', 10, '대상이 화면 안에 보이게 해 주세요');
  if (c.status === 'COMPLETE') return r('HOLDING', 90, '거의 됐어요! 그대로 잠깐만요');
  if (rule.startsWith('complete_low')) return r('ALMOST', 70, '거의 됐어요');
  if (c.evidence?.choice === 'in_progress') return r('PROGRESSING', 45, '진행 중이에요');
  if (noChange) return r('NOT_STARTED', 12, '아직 시작 전이에요 · 시연대로 해 보세요');
  return r('OBSERVING', 25, 'AI가 지켜보고 있어요');
}

/** [다 했어요] 결과 → 결과 시트 (AI_API_GUIDE §6-2) */
export function claimToResult(c: AiCheck): LessonVerifyResult {
  if (c.confirmed) return { result: 'PASS', verifiedBy: 'AI', reason: null, rule: c.evidence?.rule ?? null };
  const hint = c.hint?.message ?? null;
  if (c.status === 'MANUAL') return { result: 'RETRY', verifiedBy: 'AI', reason: 'MANUAL', hint, aiSimilar: !!c.assist?.similar };
  if (c.status === 'CHECK_ERROR') return { result: 'RETRY', verifiedBy: 'AI', reason: 'ERROR' };
  if (hint) return { result: 'RETRY', verifiedBy: 'AI', reason: 'NOT_STARTED', hint };
  return { result: 'RETRY', verifiedBy: 'AI', reason: 'UNCONFIRMED' };
}

/** 질문 답 → 답 카드 (AI_API_GUIDE §7-1 출처 칩 규칙) */
export function answerToResult(a: AiAnswer, stepOrderOf: (stepId: string | undefined) => number | null): AskResult {
  const clip = toClip(a.clip);
  const stepOrder = stepOrderOf(a.step_id);
  let source: AnswerSource | null = null;
  if (a.status === 'ANSWERED') {
    const allManual = !!a.sources?.length && a.sources.every((s) => s.kind === 'manual');
    const type =
      a.source === 'fast_path' ? 'LESSON_GUIDE' : a.source === 'expert_qna' ? 'EXPERT_ANSWER' : allManual ? 'MANUAL' : 'EXPERT_VIDEO';
    source = { type, stepOrder, clip };
  }
  return {
    answerable: a.status === 'ANSWERED',
    answer: a.answer ?? null,
    source,
    requestId: a.request_id ?? null,
    safety: !!a.safety,
    related: a.related?.text ?? null,
  };
}

export type SkillInfo = { title: string; equipmentName: string; steps: { step_id: string; order: number }[] };

export function stepOrderIn(info: SkillInfo | undefined, stepId: string) {
  const found = info?.steps.find((s) => s.step_id === stepId)?.order;
  if (found) return found;
  const n = Number(stepId.replace(/\D/g, ''));
  return Number.isFinite(n) && n > 0 ? n : 1;
}

export function helpFromRequest(r: AiRequest, info: SkillInfo | undefined, requesterName = '업무 수행자'): HelpRequest {
  return {
    id: r.request_id,
    skillId: r.skill_id,
    skillTitle: info?.title ?? r.skill_id,
    equipmentName: info?.equipmentName ?? '',
    stepOrder: stepOrderIn(info, r.step_id),
    question: r.question,
    requesterName,
    status: r.status === 'answered' ? 'ANSWERED' : 'UNANSWERED',
    answer: r.answer,
    createdAt: isoFromSec(r.created_at),
    answeredAt: r.answered_at ? isoFromSec(r.answered_at) : null,
  };
}
