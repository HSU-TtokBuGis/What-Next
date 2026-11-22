// 실제 서버 구현.
// - 로그인·회원가입·조직: 백엔드 자체 API (docs/API.md)
// - 그 밖의 /api/*: 팀 AI 서버 경로 (ai/AI_API_GUIDE.md). 백엔드가 그대로 중계한다.
// AI 서버는 사람을 모른다. 내가 올린 영상(/api/expert/works)과 내가 보낸 도움 요청(/api/performer/requests)은 백엔드가 기록한다.

import {
  equipmentOf,
  groupEquipments,
  helpFromRequest,
  skillFromReview,
  stepFromLesson,
  summaryFromJob,
  summaryFromList,
  summaryFromWork,
  type AiJob,
  type AiLessonStep,
  type AiRecognize,
  type AiRequest,
  type AiReview,
  type AiSkillListItem,
  type AiWork,
  type SkillInfo,
} from './ai';
import { TIMEOUT } from './config';
import type { WhatNextApi } from './contract';
import { ApiError } from './errors';
import { request, seg } from './http';
import { uploadVideo } from './upload';
import { createLesson } from './lesson';
import type { Equipment, Skill, SkillSummary, StepEdit } from './types';
import { hiddenRequests } from '../store/local';

/**
 * 승인된 작업 목록. 같은 순간에 여러 화면이 부르면(장비 목록 + 작업 목록 등) 요청 하나를 같이 쓴다.
 * 응답이 오면 바로 잊는다 → 새로 부르면 항상 최신 목록 (전수자가 막 승인한 작업도 보인다)
 */
let approvedInFlight: Promise<AiSkillListItem[]> | null = null;
function listApproved() {
  if (!approvedInFlight) {
    approvedInFlight = request<AiSkillListItem[]>('GET', '/api/skills').finally(() => {
      approvedInFlight = null;
    });
  }
  return approvedInFlight;
}

/**
 * 도움 요청 카드에 붙일 작업 제목·장비 이름·단계 번호.
 * 탭 배지(30초마다)와 요청 목록이 자주 부르므로 30초 동안은 앞서 받은 목록을 다시 쓴다
 * (제목·장비 이름은 거의 바뀌지 않고, 요청의 상태·답변은 매번 새로 받는다)
 */
const SKILL_INFO_TTL = 30_000;
let skillInfoCache: { at: number; value: Promise<Map<string, SkillInfo>> } | null = null;
function skillInfos() {
  if (skillInfoCache && Date.now() - skillInfoCache.at < SKILL_INFO_TTL) return skillInfoCache.value;
  const value = listApproved().then((list) => {
    const map = new Map<string, SkillInfo>();
    for (const s of list) map.set(s.skill_id, { title: s.title, equipmentName: s.equipment ?? '', steps: s.steps ?? [] });
    return map;
  });
  const entry = { at: Date.now(), value };
  skillInfoCache = entry;
  // 실패한 결과는 다시 쓰지 않는다
  value.catch(() => {
    if (skillInfoCache === entry) skillInfoCache = null;
  });
  return value;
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

/** 내가 올린 영상(분석 작업) 목록: 백엔드가 최신순으로, AI 서버의 분석 상태·작업 정보와 함께 준다 */
const listWorks = () => request<AiWork[]>('GET', '/api/expert/works');

async function review(id: string): Promise<Skill> {
  const r = await request<AiReview>('GET', `/api/expert/skills/${seg(id)}/review`);
  return skillFromReview(r, null);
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
  const r = await request<AiReview>('POST', `/api/expert/skills/${seg(id)}/edits`, { body });
  return skillFromReview(r, null);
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
    // 400 MB가 넘으면 나눠 올린다 (src/api/upload.ts). 백엔드가 업로드 성공 시 job과 올린 사람을 기록한다 (내 작업 목록)
    const job = await uploadVideo(
      { skillId, title: input.title, equipmentName: input.equipmentName, uri: input.videoUri, contentType: videoType(input.videoUri) },
      onProgress,
      signal,
    );
    return summaryFromJob(job, { skillId, title: input.title, equipmentName: input.equipmentName, createdAt: new Date().toISOString() });
  },

  listMySkills: async () => {
    // 내가 올린 영상만 (같은 작업을 다시 분석했으면 가장 최근 것 하나)
    const list = (await listWorks()).map(summaryFromWork).filter((s): s is SkillSummary => !!s);
    // 분석 중·실패 → 검토 대기 → 승인됨 (같은 상태 안에서는 최신순 그대로)
    const rank = { ANALYZING: 0, FAILED: 0, UPLOADING: 0, REVIEW_PENDING: 1, APPROVED: 2 } as const;
    return list
      .map((s, i) => ({ s, i }))
      .sort((a, b) => rank[a.s.status] - rank[b.s.status] || a.i - b.i)
      .map(({ s }) => s);
  },

  getSkill: async (id) => {
    try {
      return await review(id);
    } catch (e) {
      // 아직 분석 중이거나 분석에 실패해 초안이 없다(AI 서버 404) → 내 작업 목록의 분석 상태를 보여 준다
      if (!(e instanceof ApiError && e.code === 'NOT_FOUND')) throw e;
      const work = (await listWorks()).find((w) => w.skillId === id);
      const summary = work ? summaryFromWork(work) : null;
      if (!summary) throw e;
      return { ...summary, steps: [], validationErrors: [] };
    }
  },

  editStep: (id, stepId, edit) => postEdits(id, { steps: { [stepId]: toAiEdit(edit) } }),
  editSteps: (id, edits) => postEdits(id, { steps: Object.fromEntries(Object.entries(edits).map(([stepId, e]) => [stepId, toAiEdit(e)])) }),
  deleteStep: (id, stepId) => postEdits(id, { steps: { [stepId]: { delete: true } } }),
  renameSkill: async (id, title) => {
    await postEdits(id, { title });
  },
  approveSkill: async (id) => {
    // 승인 전에 서버가 자체 검사를 돈다(약 5초). 전수자가 승인 확인에서 완료 기준을 확인했다는 뜻으로 criteria_confirmed를 보낸다
    await request('POST', `/api/expert/skills/${seg(id)}/approve`, { body: { criteria_confirmed: true }, timeout: TIMEOUT.approve });
  },
  reanalyzeSkill: async (id) => {
    const work = (await listWorks()).find((w) => w.skillId === id);
    if (!work) throw new ApiError('NOT_FOUND', '다시 분석할 영상을 찾지 못했어요.', 404);
    // 백엔드가 새 job을 내 작업으로 기록한다
    const next = await request<AiJob>('POST', `/api/expert/jobs/${seg(work.jobId)}/retry`);
    return summaryFromJob(next, {
      skillId: id,
      title: work.title ?? '',
      equipmentName: work.equipment ?? '',
      createdAt: new Date().toISOString(),
    });
  },

  // ── 수행자 ──
  listApprovedSkills: async (equipmentId) => (await listApproved()).filter((s) => (s.equipment ?? '') === equipmentId).map(summaryFromList),

  getLesson: async (skillId) => {
    const s = await request<AiSkillListItem>('GET', `/api/skills/${seg(skillId)}`);
    // 레슨을 시작할 때 모든 단계를 한 번에 받아 둔다 → 다음 단계는 바로 표시 (NFR-P04)
    const steps = await Promise.all(
      (s.steps ?? []).map((st) => request<AiLessonStep>('GET', `/api/skills/${seg(skillId)}/steps/${seg(st.step_id)}`)),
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
    // 백엔드가 내가 보낸 요청만 최신순으로 준다 (응답 모양은 AI 서버 요청 객체 그대로, 상태·답은 AI 서버 최신 값)
    const [mine, hidden] = await Promise.all([request<AiRequest[]>('GET', '/api/performer/requests'), hiddenRequests.list('PERFORMER')]);
    const visible = mine.filter((r) => !hidden.includes(r.request_id));
    if (!visible.length) return [];
    // 작업 제목·장비 이름·단계 번호는 승인된 작업 목록에서 찾는다
    const infos = await skillInfos();
    return visible.map((r) => helpFromRequest(r, infos.get(r.skill_id), '나'));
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
    const res = await request<{ request: AiRequest }>('POST', `/api/expert/requests/${seg(h.id)}/answer`, {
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

  registerPushToken: (token) => request<void>('PUT', '/api/notifications/push-token', { body: { token } }),
};
