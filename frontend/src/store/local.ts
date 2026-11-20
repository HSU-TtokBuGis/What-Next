// 단말 저장: 북마크(FR-05), 질문·답변 기록(FR-08). 네트워크 없이도 조회된다.
// 질문 시점의 카메라 이미지는 저장하지 않는다 (FR-12).
import AsyncStorage from '@react-native-async-storage/async-storage';
import type { AnswerSource } from '../api/types';

const BASE_KEYS = {
  uploads: 'wn.pending-uploads.v1',
  bookmarks: 'wn.bookmarks.v1',
  qa: 'wn.qa.v1',
  drafts: 'wn.drafts.v1',
  lesson: 'wn.lesson-progress.v2',
  seen: 'wn.seen-answers.v1',
  jobs: 'wn.my-jobs.v1',
  requests: 'wn.my-requests.v1',
  hidden: 'wn.hidden-requests.v1',
};
type StoreName = keyof typeof BASE_KEYS;

// 계정별 저장: 같은 휴대폰에서 다른 계정으로 로그인해도 서로의 북마크·질문·임시 저장·전송 대기 영상이 섞이지 않는다 (FR-09).
// 로그아웃해도 지우지 않고, 같은 계정으로 다시 로그인하면 그대로 돌아온다. AuthProvider가 로그인·복원·로그아웃 때 바꾼다.
let scope = 'guest';
export function setStorageUser(userId: string | null) {
  scope = userId ? `u:${userId}` : 'guest';
}
const keyOf = (name: StoreName) => `${BASE_KEYS[name]}:${scope}`;

async function readJson<T>(name: StoreName, fallback: T): Promise<T> {
  try {
    const raw = await AsyncStorage.getItem(keyOf(name));
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

async function writeJson(name: StoreName, value: unknown) {
  await AsyncStorage.setItem(keyOf(name), JSON.stringify(value));
}

// ── 북마크 ──
export type Bookmark = {
  skillId: string;
  skillTitle: string;
  equipmentName: string;
  stepOrder: number;
  stepTitle: string;
  /** 수행자가 직접 남긴 메모 (없으면 null) */
  memo?: string | null;
  createdAt: string;
};

const bmKey = (b: { skillId: string; stepOrder: number }) => `${b.skillId}:${b.stepOrder}`;

export const bookmarks = {
  list: () => readJson<Bookmark[]>('bookmarks', []),
  async isBookmarked(skillId: string, stepOrder: number) {
    const all = await bookmarks.list();
    return all.some((b) => bmKey(b) === `${skillId}:${stepOrder}`);
  },
  /** 등록되어 있으면 해제, 없으면 등록. 결과 상태를 돌려준다 */
  async toggle(b: Omit<Bookmark, 'createdAt'>) {
    const all = await bookmarks.list();
    const exists = all.some((x) => bmKey(x) === bmKey(b));
    const next = exists ? all.filter((x) => bmKey(x) !== bmKey(b)) : [{ ...b, createdAt: new Date().toISOString() }, ...all];
    await writeJson('bookmarks', next);
    return !exists;
  },
  async setMemo(skillId: string, stepOrder: number, memo: string) {
    const all = await bookmarks.list();
    await writeJson(
      'bookmarks',
      all.map((b) => (bmKey(b) === `${skillId}:${stepOrder}` ? { ...b, memo: memo.trim() || null } : b)),
    );
  },
  async remove(skillId: string, stepOrder: number) {
    const all = await bookmarks.list();
    await writeJson(
      'bookmarks',
      all.filter((b) => bmKey(b) !== `${skillId}:${stepOrder}`),
    );
  },
};

// ── 질문 · 답변 기록 ──
export type QaRecord = {
  id: string;
  skillId: string;
  skillTitle: string;
  equipmentName: string;
  stepOrder: number;
  question: string;
  answer: string;
  source: AnswerSource | null;
  /** 수행자가 직접 남긴 메모 (없으면 null) */
  memo?: string | null;
  createdAt: string;
};

export const qaRecords = {
  list: () => readJson<QaRecord[]>('qa', []),
  async get(id: string) {
    const all = await qaRecords.list();
    return all.find((r) => r.id === id) ?? null;
  },
  async add(r: Omit<QaRecord, 'id' | 'createdAt'>) {
    const all = await qaRecords.list();
    const rec: QaRecord = { ...r, id: `qa-${Date.now()}`, createdAt: new Date().toISOString() };
    await writeJson('qa', [rec, ...all]);
    return rec;
  },
  async setMemo(id: string, memo: string) {
    const all = await qaRecords.list();
    await writeJson(
      'qa',
      all.map((r) => (r.id === id ? { ...r, memo: memo.trim() || null } : r)),
    );
  },
  async remove(id: string) {
    const all = await qaRecords.list();
    await writeJson(
      'qa',
      all.filter((r) => r.id !== id),
    );
  },
};

// ── 전송 대기 영상 (UI 설계 2.2: 업로드 중 앱이 꺼졌거나 [나중에 하기]를 누른 영상 → 내 작업에서 다시 올리기) ──
export type PendingUpload = {
  id: string;
  title: string;
  equipmentId: string;
  equipmentName: string;
  videoUri: string;
  durationSec: string;
  /** 앱에서 촬영한 영상 / 갤러리에서 고른 영상 (예전 기록에는 없음 → 촬영으로 본다) */
  source?: 'camera' | 'gallery';
  createdAt: string;
};

export const pendingUploads = {
  list: () => readJson<PendingUpload[]>('uploads', []),
  /** 같은 영상이면 덮어쓴다 */
  async save(u: Omit<PendingUpload, 'id' | 'createdAt'>) {
    const all = await pendingUploads.list();
    const prev = all.find((x) => x.videoUri === u.videoUri);
    const rec: PendingUpload = { ...u, id: prev?.id ?? `up-${Date.now()}`, createdAt: prev?.createdAt ?? new Date().toISOString() };
    await writeJson('uploads', [rec, ...all.filter((x) => x.videoUri !== u.videoUri)]);
    return rec;
  },
  async remove(videoUri: string) {
    const all = await pendingUploads.list();
    await writeJson(
      'uploads',
      all.filter((x) => x.videoUri !== videoUri),
    );
  },
};

// ── 작성 중인 내용 임시 저장 (뒤로가기 시 잃지 않도록) ──
export const DRAFT_KEYS = {
  newSkillTitle: 'new-skill-title',
  editStep: (skillId: string, order: string) => `edit-step:${skillId}:${order}`,
  question: (skillId: string, stepOrder: number) => `question:${skillId}:${stepOrder}`,
  helpAnswer: (requestId: string) => `help-answer:${requestId}`,
};

export const drafts = {
  async get(key: string) {
    const all = await readJson<Record<string, string>>('drafts', {});
    return all[key] ?? null;
  },
  async set(key: string, value: string) {
    const all = await readJson<Record<string, string>>('drafts', {});
    all[key] = value;
    await writeJson('drafts', all);
  },
  async clear(key: string) {
    const all = await readJson<Record<string, string>>('drafts', {});
    delete all[key];
    await writeJson('drafts', all);
  },
};

// ── 레슨 이어 하기: 작업마다 마지막으로 본 단계를 기억한다 (UI 설계 2.2 앱 전환 후 복귀) ──
// 앱이 갑자기 꺼져도 남고, [그만두기]로 직접 끝내거나 마지막 단계까지 마치면 지운다.
export type LessonProgressRecord = {
  skillId: string;
  skillTitle: string;
  equipmentName: string;
  stepOrder: number;
  /** 단계 순서가 바뀌었는지 확인하는 데 쓴다 (북마크와 같은 방식) */
  stepTitle: string;
  totalSteps: number;
  updatedAt: string;
};

export const lessonProgress = {
  all: () => readJson<Record<string, LessonProgressRecord>>('lesson', {}),
  async get(skillId: string) {
    return (await lessonProgress.all())[skillId] ?? null;
  },
  /** 가장 최근에 하던 레슨 (수행자 홈의 '이어서 하기') */
  async latest() {
    const list = Object.values(await lessonProgress.all());
    list.sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
    return list[0] ?? null;
  },
  async save(r: Omit<LessonProgressRecord, 'updatedAt'>) {
    const all = await lessonProgress.all();
    all[r.skillId] = { ...r, updatedAt: new Date().toISOString() };
    await writeJson('lesson', all);
  },
  async clear(skillId: string) {
    const all = await lessonProgress.all();
    delete all[skillId];
    await writeJson('lesson', all);
  },
};

// ── 수행자가 이미 확인한 답변 (보낸 도움 요청 탭의 '새 답변' 배지) ──
export const seenAnswers = {
  list: () => readJson<string[]>('seen', []),
  async add(ids: string[]) {
    const all = await seenAnswers.list();
    const next = Array.from(new Set([...all, ...ids]));
    if (next.length !== all.length) await writeJson('seen', next);
  },
};

// ── 백엔드가 기록하기 전까지 이 휴대폰이 기억하는 '내 것' (ai/AI_API_GUIDE.md §9) ──
// AI 서버는 사람을 모른다. 그래서 내가 올린 영상의 분석 작업(job)과 내가 보낸 도움 요청 번호를 계정별로 기억해 두고,
// 상태·답변은 AI 서버에서 다시 읽는다. 백엔드가 이 기록을 맡게 되면 api/remote.ts에서 백엔드 API로 바꾼다.

export type MyJob = {
  jobId: string;
  skillId: string;
  title: string;
  equipmentName: string;
  createdAt: string;
};

export const myJobs = {
  list: () => readJson<MyJob[]>('jobs', []),
  async bySkill(skillId: string) {
    return (await myJobs.list()).find((j) => j.skillId === skillId) ?? null;
  },
  /** 같은 작업(skillId)이면 새 job으로 바꾼다 (다시 분석) */
  async save(j: MyJob) {
    const all = await myJobs.list();
    await writeJson('jobs', [j, ...all.filter((x) => x.skillId !== j.skillId)]);
  },
};

export type MyRequest = {
  requestId: string;
  skillId: string;
  skillTitle: string;
  equipmentName: string;
  stepOrder: number;
  question: string;
  createdAt: string;
};

export const myRequests = {
  list: () => readJson<MyRequest[]>('requests', []),
  /** 같은 요청 번호(비슷한 질문을 다시 해 서버가 묶은 경우)는 한 번만 */
  async add(r: MyRequest) {
    const all = await myRequests.list();
    if (all.some((x) => x.requestId === r.requestId)) return;
    await writeJson('requests', [r, ...all]);
  },
};

/** 내 목록에서 숨긴 도움 요청 (수행자 '보낸 요청' · 전수자 '받은 요청'을 따로) */
export const hiddenRequests = {
  list: async (role: 'EXPERT' | 'PERFORMER') => (await readJson<Record<string, string[]>>('hidden', {}))[role] ?? [],
  async add(role: 'EXPERT' | 'PERFORMER', id: string) {
    const all = await readJson<Record<string, string[]>>('hidden', {});
    all[role] = Array.from(new Set([...(all[role] ?? []), id]));
    await writeJson('hidden', all);
  },
};
