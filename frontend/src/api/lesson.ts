// 레슨 = AI 서버의 세션 (ai/AI_API_GUIDE.md §4·§5·§7)
// 지금 어느 단계인지는 AI 서버의 세션이 기억한다. 화면은 단계 번호(index)만 넘기고,
// 여기서 세션을 만들고 /next · /previous 로 그 단계에 맞춘 뒤 요청한다.

import {
  answerToResult,
  checkToResult,
  claimToResult,
  type AiAnswer,
  type AiCheck,
  type AiLocate,
  type AiRequest,
  type AiView,
} from './ai';
import { TIMEOUT } from './config';
import type { LessonApi } from './contract';
import { ApiError } from './errors';
import { request } from './http';
import type { AskResult, LessonFrame, Skill } from './types';
import { myRequests } from '../store/local';

const withPrefix = (b64: string) => (b64.startsWith('data:') ? b64 : `data:image/jpeg;base64,${b64}`);

/** AI 서버가 다시 켜져 세션이 없어졌다 (백엔드에 경로가 없는 404는 아니다) */
const isSessionGone = (e: unknown) => e instanceof ApiError && e.status === 404 && e.code !== 'NO_ENDPOINT';

export function createLesson(skill: Skill): LessonApi {
  let sid: string | null = null;
  let at = 0;
  // 세션 만들기·단계 옮기기는 한 번에 하나씩 (겹치면 단계가 어긋난다)
  let moving: Promise<unknown> = Promise.resolve();

  const stepAt = (index: number) => skill.steps[Math.max(0, Math.min(index, skill.steps.length - 1))];

  async function move(index: number) {
    if (!sid) {
      const view = await request<AiView>('POST', '/api/sessions', { body: { skill_id: skill.id } });
      sid = view.session_id;
      at = view.step_index;
    }
    // 북마크·이어 하기·‹ › 이동: AI 판정과 무관하게 사용자가 옮긴다
    while (at < index) {
      const view = await request<AiView>('POST', `/api/sessions/${sid}/next`);
      if (view.step_index === at) break;
      at = view.step_index;
    }
    while (at > index) {
      const view = await request<AiView>('POST', `/api/sessions/${sid}/previous`);
      if (view.step_index === at) break;
      at = view.step_index;
    }
    return sid;
  }

  function ensure(index: number): Promise<string> {
    const run = moving.then(
      () => move(index),
      () => move(index),
    );
    moving = run.catch(() => undefined);
    return run as Promise<string>;
  }

  /** 세션 경로 요청. AI 서버가 다시 켜져 세션이 없어졌으면(404) 새로 만들어 한 번 더 */
  async function call<T>(index: number, fn: (sid: string) => Promise<T>): Promise<T> {
    try {
      return await fn(await ensure(index));
    } catch (e) {
      if (!isSessionGone(e)) throw e;
      sid = null;
      at = 0;
      return fn(await ensure(index));
    }
  }

  const meta = (index: number, frame: LessonFrame | null, claim: boolean) => ({
    step_id: stepAt(index).stepId,
    trigger_reason: claim ? 'user_claim' : 'stream',
    check_mode: claim ? 'LESSON_CLAIM' : 'LESSON_AUTO',
    client_ts: Date.now(),
    ...(frame?.width && frame?.height ? { frame_w: frame.width, frame_h: frame.height } : null),
  });

  const stepOrderOf = (stepId: string | undefined) => skill.steps.find((s) => s.stepId === stepId)?.order ?? null;

  /** 전수자에게 전달된 질문은 '보낸 도움 요청'에 남긴다 (백엔드가 기록하기 전까지 이 휴대폰에) */
  async function remember(index: number, question: string, res: AskResult) {
    if (!res.requestId) return;
    await myRequests.add({
      requestId: res.requestId,
      skillId: skill.id,
      skillTitle: skill.title,
      equipmentName: skill.equipment.name,
      stepOrder: stepAt(index).order,
      question,
      createdAt: new Date().toISOString(),
    });
  }

  return {
    async baseline(index, frame) {
      await call(index, (s) =>
        request('POST', `/api/sessions/${s}/baseline`, { body: { image_base64: withPrefix(frame.base64) }, timeout: TIMEOUT.check }),
      );
    },

    async check(index, frame) {
      const res = await call(index, (s) =>
        request<AiCheck>('POST', `/api/sessions/${s}/check`, {
          body: { image_base64: withPrefix(frame.base64), meta: meta(index, frame, false) },
          timeout: TIMEOUT.check,
        }),
      );
      return checkToResult(res);
    },

    async verify(index, frame, signal) {
      if (!frame) return { result: 'RETRY', verifiedBy: 'AI', reason: 'ERROR' };
      const res = await call(index, (s) =>
        request<AiCheck>('POST', `/api/sessions/${s}/check`, {
          body: { image_base64: withPrefix(frame.base64), meta: meta(index, frame, true) },
          timeout: TIMEOUT.claim,
          signal,
        }),
      );
      return claimToResult(res);
    },

    async locate(index, frame) {
      const res = await call(index, (s) =>
        request<AiLocate>('POST', `/api/sessions/${s}/locate`, {
          body: { image_base64: withPrefix(frame.base64), meta: { step_id: stepAt(index).stepId } },
          timeout: TIMEOUT.check,
        }),
      );
      const box = res.guidance?.target_region;
      if (!box) return null;
      return {
        box: { x: box.x, y: box.y, width: box.width, height: box.height },
        method: res.match?.method ?? box.basis?.method ?? null,
      };
    },

    async manualConfirm(index) {
      await call(index, (s) => request('POST', `/api/sessions/${s}/manual_confirm`, { body: {} }));
    },

    async ask(index, question, signal) {
      const res = await call(index, (s) =>
        request<AiAnswer>('POST', `/api/sessions/${s}/ask`, { body: { question }, timeout: TIMEOUT.ask, signal }),
      );
      const result = answerToResult(res, stepOrderOf);
      await remember(index, question, result);
      return result;
    },

    async escalate(index, question) {
      const res = await call(index, (s) => request<AiAnswer>('POST', `/api/sessions/${s}/escalate`, { body: { question } }));
      const result = answerToResult(res, stepOrderOf);
      await remember(index, question, result);
      return result;
    },

    async answers() {
      if (!sid) return [];
      const res = await request<{ answers: AiRequest[] }>('GET', `/api/sessions/${sid}/answers`);
      return (res.answers ?? []).filter((a) => a.answer).map((a) => ({ requestId: a.request_id, answer: a.answer as string }));
    },
  };
}
