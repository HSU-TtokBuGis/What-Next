// 실제 서버 구현.
// - 로그인·회원가입·조직: 백엔드 자체 API (docs/API.md)
// - 그 밖의 /api/*: 팀 AI 서버 경로 (ai/AI_API_GUIDE.md). 백엔드가 그대로 중계한다.
// AI 서버는 사람을 모르기 때문에, 내가 올린 영상(job)과 내가 보낸 도움 요청은 백엔드가 기록하기 전까지 이 휴대폰에 기억한다.

import {
  equipmentOf,
  groupEquipments,
  helpFromRequest,
  skillFromReview,
  stepFromLesson,
  summaryFromJob,
  summaryFromList,
  type AiExpertSkill,
  type AiJob,
  type AiLessonStep,
  type AiRecognize,
  type AiRequest,
  type AiReview,
  type AiSkillListItem,
  type SkillInfo,
} from './ai';
import { TIMEOUT } from './config';
import type { WhatNextApi } from './contract';
import { ApiError } from './errors';
import { request, uploadFile } from './http';
import { createLesson } from './lesson';
import type { Equipment, Skill, SkillSummary, StepEdit } from './types';
import { hiddenRequests, myJobs, myRequests, type MyJob } from '../store/local';

const enc = encodeURIComponent;

const listApproved = () => request<AiSkillListItem[]>('GET', '/api/skills');

async function skillInfos() {
  const map = new Map<string, SkillInfo>();
  for (const s of await listApproved()) {
    map.set(s.skill_id, { title: s.title, equipmentName: s.equipment ?? '', steps: s.steps ?? [] });
  }
  return map;
}

/** AI 서버 skill_id 규칙: 영문 소문자·숫자·_ 2~41자 */
function newSkillId() {
  const rand = Math.random().toString(36).slice(2, 6);
  return `job_${Date.now().toString(36)}${rand}`.toLowerCase();
}

function videoType(uri: string) {
  const ext = uri.split('?')[0].split('.').pop()?.toLowerCase();
  if (ext === 'mov' || ext === 'qt') return 'video/quicktime';
  if (ext === 'webm') return 'video/webm';
  return 'video/mp4';
}

/** 내 job의 지금 상태: 분석 중·실패면 그 모양으로, 끝났으면 null (Skill 목록에 나온다) */
async function jobSummary(job: MyJob): Promise<SkillSummary | null> {
  try {
    const res = await request<AiJob>('GET', `/api/expert/jobs/${job.jobId}`);
    if (res.status === 'done') return null;
    return summaryFromJob(res, job);
  } catch (e) {
    // AI 서버에서 job이 사라졌으면(다시 켜짐 등) 목록에서 뺀다
    if (e instanceof ApiError && e.status === 404 && e.code !== 'NO_ENDPOINT') return null;
    throw e;
  }
}

async function review(id: string): Promise<Skill> {
  const r = await request<AiReview>('GET', `/api/expert/skills/${id}/review`);
  const job = await myJobs.bySkill(id);
  return skillFromReview(r, job?.equipmentName ?? null);
}

/** 화면의 고치기 → AI 서버 edits (보낸 키만 바뀐다) */
function toAiEdit(e: StepEdit) {
  const out: Record<string, unknown> = {};
  if (e.instruction !== undefined) out.instruction = e.instruction;
  if (e.complete !== undefined) out.complete = e.complete;
  if (e.target !== undefined) out.target = e.target;
  if (e.where !== undefined) out.where = e.where;
  if (e.tip !== undefined) out.tip = e.tip;
  if (e.warnings !== undefined) out.mistakes = e.warnings.map((d) => ({ description: d, correction: '' }));
  return out;
}

async function postEdits(id: string, body: Record<string, unknown>): Promise<Skill> {
  const r = await request<AiReview>('POST', `/api/expert/skills/${id}/edits`, { body });
  const job = await myJobs.bySkill(id);
  return skillFromReview(r, job?.equipmentName ?? null);
}

export const remoteApi: WhatNextApi = {
  // ── 인증 (백엔드) ──
  verifyOrganization: (code) => request('POST', '/api/auth/organizations/verify', { body: { code } }),
  login: (input) => request('POST', '/api/auth/login', { body: input }),
  signup: (input) => request('POST', '/api/auth/signup', { body: input }),
  me: () => request('GET', '/api/me'),

  // ── 장비 ──
  listEquipments: async () => groupEquipments(await listApproved()),

  identifyEquipment: async (frame) => {
    const image = frame.base64.startsWith('data:') ? frame.base64 : `data:image/jpeg;base64,${frame.base64}`;
    const [res, skills] = await Promise.all([
      request<AiRecognize>('POST', '/api/recognize', { body: { image_base64: image }, timeout: TIMEOUT.recognize }),
      listApproved(),
    ]);
    const equipments = groupEquipments(skills);
    const eqOfSkill = (skillId: string | null | undefined): Equipment | null => {
      const name = skills.find((s) => s.skill_id === skillId)?.equipment;
      return equipments.find((e) => e.name === name) ?? null;
    };
    if (res.recognized && !res.ambiguous) return { equipment: eqOfSkill(res.skill_id), candidates: [] };
    if (res.ambiguous) {
      // 비슷한 후보가 여럿 → 위 2~3개를 보여 주고 고르게 한다 (같은 장비면 하나로)
      const picked: Equipment[] = [];
      for (const c of res.candidates ?? []) {
        if (!(c.similarity || c.detector_score)) continue;
        const eq = eqOfSkill(c.skill_id);
        if (eq && !picked.some((p) => p.id === eq.id)) picked.push(eq);
        if (picked.length === 3) break;
      }
      if (picked.length === 1) return { equipment: picked[0], candidates: [] };
      return { equipment: null, candidates: picked };
    }
    return { equipment: null, candidates: [] };
  },

  // ── 전수자 ──
  createSkill: async (input, onProgress, signal) => {
    const skillId = newSkillId();
    const path = `/api/expert/videos?skill_id=${skillId}&title=${enc(input.title)}&equipment=${enc(input.equipmentName)}`;
    const job = await uploadFile<AiJob>(path, input.videoUri, videoType(input.videoUri), onProgress, signal);
    const record: MyJob = {
      jobId: job.job_id,
      skillId,
      title: input.title,
      equipmentName: input.equipmentName,
      createdAt: new Date().toISOString(),
    };
    await myJobs.save(record);
    return summaryFromJob(job, record);
  },

  listMySkills: async () => {
    // AI 서버에는 '누가 올렸는지'가 없어 전체 작업(초안 포함)을 보여 주고, 분석 중인 작업은 이 휴대폰이 기억한 job으로 채운다
    const [all, approved, jobs] = await Promise.all([request<AiExpertSkill[]>('GET', '/api/expert/skills'), listApproved(), myJobs.list()]);
    const known = new Set(all.map((s) => s.skill_id));
    const pending = (await Promise.all(jobs.filter((j) => !known.has(j.skillId)).map((j) => jobSummary(j).catch(() => null)))).filter(
      (s): s is SkillSummary => !!s,
    );
    const equipmentOfSkill = (id: string) =>
      approved.find((s) => s.skill_id === id)?.equipment ?? jobs.find((j) => j.skillId === id)?.equipmentName ?? '';
    const skills: SkillSummary[] = all
      // 예전 방식 Skill은 검토할 수 없어 숨긴다
      .filter((s) => !s.legacy)
      .map((s) => ({ ...summaryFromList({ ...s, equipment: equipmentOfSkill(s.skill_id) }) }));
    // 분석 중·실패 → 검토 대기 → 승인됨
    const rank = { ANALYZING: 0, FAILED: 0, UPLOADING: 0, REVIEW_PENDING: 1, APPROVED: 2 } as const;
    return [...pending, ...skills].sort((a, b) => rank[a.status] - rank[b.status]);
  },

  getSkill: async (id) => {
    // 이 휴대폰에서 올린 영상이 아직 분석 중·실패면 job 상태를 보여 준다
    const job = await myJobs.bySkill(id);
    if (job) {
      const summary = await jobSummary(job);
      if (summary) return { ...summary, steps: [], validationErrors: [] };
    }
    return review(id);
  },

  editStep: (id, stepId, edit) => postEdits(id, { steps: { [stepId]: toAiEdit(edit) } }),
  editSteps: (id, edits) => postEdits(id, { steps: Object.fromEntries(Object.entries(edits).map(([stepId, e]) => [stepId, toAiEdit(e)])) }),
  deleteStep: (id, stepId) => postEdits(id, { steps: { [stepId]: { delete: true } } }),
  renameSkill: async (id, title) => {
    await postEdits(id, { title });
  },
  approveSkill: async (id) => {
    // 승인 전에 서버가 자체 검사를 돈다(약 5초). 전수자가 승인 확인에서 완료 기준을 확인했다는 뜻으로 criteria_confirmed를 보낸다
    await request('POST', `/api/expert/skills/${id}/approve`, { body: { criteria_confirmed: true }, timeout: TIMEOUT.approve });
  },
  reanalyzeSkill: async (id) => {
    const job = await myJobs.bySkill(id);
    if (!job) throw new ApiError('NOT_FOUND', '이 휴대폰에서 올린 영상만 다시 분석할 수 있어요.', 404);
    const next = await request<AiJob>('POST', `/api/expert/jobs/${job.jobId}/retry`);
    const record = { ...job, jobId: next.job_id };
    await myJobs.save(record);
    return summaryFromJob(next, record);
  },

  // ── 수행자 ──
  listApprovedSkills: async (equipmentId) => (await listApproved()).filter((s) => (s.equipment ?? '') === equipmentId).map(summaryFromList),

  getLesson: async (skillId) => {
    const s = await request<AiSkillListItem>('GET', `/api/skills/${skillId}`);
    // 레슨을 시작할 때 모든 단계를 한 번에 받아 둔다 → 다음 단계는 바로 표시 (NFR-P04)
    const steps = await Promise.all(
      (s.steps ?? []).map((st) => request<AiLessonStep>('GET', `/api/skills/${skillId}/steps/${st.step_id}`)),
    );
    return {
      ...summaryFromList(s),
      equipment: equipmentOf(s.equipment),
      steps: steps.map(stepFromLesson).sort((a, b) => a.order - b.order),
      validationErrors: [],
    };
  },
  openLesson: (skill) => createLesson(skill),

  // ── 도움 요청 ──
  listMyHelpRequests: async () => {
    const [mine, hidden] = await Promise.all([myRequests.list(), hiddenRequests.list('PERFORMER')]);
    const visible = mine.filter((r) => !hidden.includes(r.requestId));
    if (!visible.length) return [];
    const all = await request<AiRequest[]>('GET', '/api/expert/requests/all');
    return visible.map((m) => {
      const r = all.find((x) => x.request_id === m.requestId);
      return {
        id: m.requestId,
        skillId: m.skillId,
        skillTitle: m.skillTitle,
        equipmentName: m.equipmentName,
        stepOrder: m.stepOrder,
        question: r?.question ?? m.question,
        requesterName: '나',
        status: r?.status === 'answered' ? 'ANSWERED' : 'UNANSWERED',
        answer: r?.answer ?? null,
        createdAt: m.createdAt,
        answeredAt: r?.answered_at ? new Date(r.answered_at * 1000).toISOString() : null,
      };
    });
  },

  listReceivedHelpRequests: async () => {
    const [all, infos, hidden] = await Promise.all([
      request<AiRequest[]>('GET', '/api/expert/requests/all'),
      skillInfos(),
      hiddenRequests.list('EXPERT'),
    ]);
    return all
      .filter((r) => !hidden.includes(r.request_id))
      .map((r) => helpFromRequest(r, infos.get(r.skill_id)))
      .sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  },

  answerHelpRequest: async (h, answer) => {
    const res = await request<{ request: AiRequest }>('POST', `/api/expert/requests/${h.id}/answer`, {
      body: { skill_id: h.skillId, answer },
    });
    return {
      ...h,
      status: 'ANSWERED',
      answer: res.request.answer,
      answeredAt: res.request.answered_at ? new Date(res.request.answered_at * 1000).toISOString() : new Date().toISOString(),
    };
  },

  hideHelpRequest: (role, id) => hiddenRequests.add(role, id),
};
