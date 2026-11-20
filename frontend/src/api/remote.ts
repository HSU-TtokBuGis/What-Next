import { TIMEOUT } from './config';
import type { LessonFrameInput, WhatNextApi } from './contract';
import { fileField, request, uploadWithProgress } from './http';
import type { SkillSummary } from './types';

function frameForm(input: LessonFrameInput) {
  const form = new FormData();
  form.append('skillId', input.skillId);
  form.append('stepOrder', String(input.stepOrder));
  if (input.imageUri) form.append('image', fileField(input.imageUri, 'frame.jpg', 'image/jpeg'));
  return form;
}

/** 실제 서버 구현. 경로와 JSON 모양은 docs/API.md 참고 */
export const remoteApi: WhatNextApi = {
  verifyOrganization: (code) => request('POST', '/api/auth/organizations/verify', { body: { code } }),
  login: (input) => request('POST', '/api/auth/login', { body: input }),
  signup: (input) => request('POST', '/api/auth/signup', { body: input }),
  me: () => request('GET', '/api/me'),

  listEquipments: () => request('GET', '/api/equipments'),
  identifyEquipment: (imageUri) => {
    const form = new FormData();
    form.append('image', fileField(imageUri, 'frame.jpg', 'image/jpeg'));
    return request('POST', '/api/equipments/identify', { form, timeout: TIMEOUT.ai });
  },

  createSkill: (input, onProgress, signal) => {
    const form = new FormData();
    form.append('title', input.title);
    form.append('equipmentId', input.equipmentId);
    form.append('video', fileField(input.videoUri, 'work.mp4', 'video/mp4'));
    return uploadWithProgress<SkillSummary>('/api/skills', form, onProgress, signal);
  },
  listMySkills: () => request('GET', '/api/skills/mine'),
  getSkill: (id) => request('GET', `/api/skills/${id}`),
  // 삭제·추가 뒤에도 단계 번호가 1부터 빈칸 없이 이어지게 다시 매겨 보낸다 (레슨·북마크·도움 요청이 번호로 단계를 찾음)
  updateSteps: (id, steps) =>
    request('PUT', `/api/skills/${id}/steps`, { body: { steps: steps.map((st, i) => ({ ...st, order: i + 1 })) } }),
  renameSkill: (id, title) => request('PATCH', `/api/skills/${id}`, { body: { title } }),
  deleteSkill: (id) => request('DELETE', `/api/skills/${id}`),
  approveSkill: (id) => request('POST', `/api/skills/${id}/approve`),
  reanalyzeSkill: (id) => request('POST', `/api/skills/${id}/reanalyze`),

  listApprovedSkills: (equipmentId) => request('GET', `/api/equipments/${equipmentId}/skills`),
  checkLesson: (input) => request('POST', '/api/lessons/check', { form: frameForm(input), timeout: TIMEOUT.ai }),
  verifyLesson: (input, signal) => request('POST', '/api/lessons/verify', { form: frameForm(input), timeout: TIMEOUT.ai, signal }),
  ask: (input, signal) => {
    const form = new FormData();
    form.append('skillId', input.skillId);
    form.append('stepOrder', String(input.stepOrder));
    form.append('question', input.question);
    if (input.imageUri) form.append('image', fileField(input.imageUri, 'frame.jpg', 'image/jpeg'));
    return request('POST', '/api/qa', { form, timeout: TIMEOUT.ai, signal });
  },

  createHelpRequest: (input) => request('POST', '/api/help-requests', { body: input }),
  listMyHelpRequests: () => request('GET', '/api/help-requests/mine'),
  listReceivedHelpRequests: () => request('GET', '/api/help-requests/received'),
  answerHelpRequest: (id, answer) => request('POST', `/api/help-requests/${id}/answer`, { body: { answer } }),
  updateHelpRequest: (id, question) => request('PATCH', `/api/help-requests/${id}`, { body: { question } }),
  deleteHelpRequest: (id) => request('DELETE', `/api/help-requests/${id}`),
};
