// 백엔드 없이 모든 화면을 돌려 볼 수 있는 목업. 시연 당일 서버가 불안하면 비상용으로도 쓴다.
// 테스트 계정: 조직 코드 HSU-LAB01 / expert@hsu.ac.kr · performer@hsu.ac.kr / 비밀번호 1234
import type { LessonFrameInput, WhatNextApi } from './contract';
import { DEMO_MEDIA } from './demo';
import { ApiError } from './errors';
import type {
  Equipment,
  HelpRequest,
  LessonCheckResult,
  LessonCheckState,
  Organization,
  Role,
  Skill,
  SkillSummary,
  Step,
  TargetBox,
  User,
} from './types';

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
/** 목업에서도 [취소]가 실제처럼 동작하도록 */
function throwIfCancelled(signal?: AbortSignal) {
  if (signal?.aborted) throw new ApiError('CANCELLED', '요청을 취소했어요.');
}
const now = () => new Date().toISOString();
let seq = 100;
const nextId = (p: string) => `${p}-${++seq}`;

const ORG: Organization = { id: 'org-hsu', name: '한성대 메이커랩' };
const ORG_CODES: Record<string, Organization> = { 'HSU-LAB01': ORG };

const ACCOUNTS: Record<string, { password: string; user: User }> = {
  'expert@hsu.ac.kr': {
    password: '1234',
    user: { id: 'u-expert', name: '김전수', email: 'expert@hsu.ac.kr', role: 'EXPERT', organization: ORG },
  },
  'performer@hsu.ac.kr': {
    password: '1234',
    user: { id: 'u-performer', name: '이수행', email: 'performer@hsu.ac.kr', role: 'PERFORMER', organization: ORG },
  },
};

const PRINTER: Equipment = { id: 'eq-3dp-01', name: 'Ender-3 3D 프린터', code: '3DP-01', type: 'PRINTER_3D', typeLabel: '3D 프린터' };
const RPI: Equipment = { id: 'eq-rpi-01', name: 'Raspberry Pi 4', code: 'RPI-01', type: 'RASPBERRY_PI', typeLabel: 'Raspberry Pi' };
const EQUIPMENTS = [PRINTER, RPI];

function step(order: number, instruction: string, extra: Partial<Step> = {}): Step {
  return {
    order,
    instruction,
    description: null,
    warning: null,
    expertTip: null,
    visualTarget: null,
    visualCheck: { enabled: false, expectedState: null },
    needsReview: false,
    reviewNotes: [],
    clip: { startSec: (order - 1) * 15, endSec: order * 15 },
    beforeImageUrl: null,
    afterImageUrl: null,
    ...extra,
  };
}

const FILAMENT_STEPS: Step[] = [
  step(1, '노즐을 200°C로 가열', {
    description: '조작 다이얼로 Prepare → Preheat PLA를 선택해 노즐을 가열해요.',
    warning: '가열된 노즐은 손으로 만지지 마세요.',
    visualTarget: '프린터 화면의 노즐 온도',
    visualCheck: { enabled: true, expectedState: '화면 온도가 200°C 이상으로 표시됨' },
  }),
  step(2, '레버를 천천히 눌러 주세요', {
    description: '익스트루더 레버를 끝까지 눌러 필라멘트를 풀어 줘요.',
    warning: '레버를 세게 누르면 스프링이 튈 수 있어요.',
    visualTarget: '익스트루더 레버',
    visualCheck: { enabled: true, expectedState: '레버가 끝까지 눌려 있음' },
  }),
  step(3, '기존 필라멘트 제거', {
    description: '레버를 누른 채 필라멘트를 천천히 위로 당겨 빼요.',
    warning: '작업 시 손을 조심하세요.',
    expertTip: '스크래퍼나 핀셋을 활용하면 쉽게 제거됩니다.',
    visualCheck: { enabled: true, expectedState: '구멍에 필라멘트가 남아 있지 않음' },
  }),
  step(4, '새 필라멘트 끝 자르기', {
    description: '새 필라멘트 끝을 45도 사선으로 잘라요.',
    expertTip: '사선으로 자르면 구멍에 훨씬 잘 들어가요.',
  }),
  step(5, '새 필라멘트 넣기', {
    description: '레버를 누른 채 새 필라멘트를 구멍 끝까지 밀어 넣어요.',
    visualTarget: '익스트루더 투입구',
    visualCheck: { enabled: true, expectedState: '필라멘트가 투입구에 들어가 있음' },
  }),
  step(6, '압출 확인', {
    description: 'Move Axis → Extruder로 10mm 압출해 노즐에서 새 필라멘트가 나오는지 봐요.',
    warning: '노즐 아래에 손을 두지 마세요.',
  }),
  step(7, '노즐 끝 정리', { description: '노즐 끝에 남은 필라멘트를 핀셋으로 떼어 내요.' }),
  step(8, '예열 끄기', { description: 'Prepare → Cooldown을 눌러 가열을 끝내요.' }),
];

// 시연용 사진·영상이 있으면 (src/api/demo.ts) 필라멘트 교체 단계에 덮어쓴다
FILAMENT_STEPS.forEach((st) => {
  const m = DEMO_MEDIA.filamentSteps[st.order];
  if (!m) return;
  if (m.before !== undefined) st.beforeImageUrl = m.before;
  if (m.after !== undefined) st.afterImageUrl = m.after;
  if (m.clip) st.clip = m.clip;
});

const RPI_STEPS: Step[] = [
  step(1, '전원 케이블 분리', { description: 'USB-C 전원 케이블을 먼저 뽑아요.', warning: '전원이 연결된 상태로 SD 카드를 빼지 마세요.' }),
  step(2, 'microSD 카드 교체', { description: '보드 아래쪽 슬롯에서 카드를 빼고 새 카드를 끝까지 밀어 넣어요.' }),
  step(3, '모니터·키보드 연결', {
    description: 'micro-HDMI 0번 포트에 모니터를 연결해요.',
    expertTip: '전원 쪽에 가까운 포트가 0번이에요.',
  }),
  step(4, '전원 연결 후 부팅 확인', {
    description: '전원을 다시 연결하고 초록 LED가 깜박이는지 확인해요.',
    visualCheck: { enabled: true, expectedState: '초록 LED가 깜박임' },
  }),
];

function summaryOf(s: Skill): SkillSummary {
  const { videoUrl: _v, steps, ...rest } = s;
  return { ...rest, stepCount: steps.length };
}

const skills: Skill[] = [
  {
    id: 'sk-filament',
    title: '필라멘트 교체',
    equipment: PRINTER,
    status: 'APPROVED',
    progress: null,
    stepCount: FILAMENT_STEPS.length,
    failureReason: null,
    updatedAt: now(),
    videoUrl: DEMO_MEDIA.filamentVideo,
    steps: FILAMENT_STEPS,
  },
  {
    id: 'sk-rpi-boot',
    title: 'microSD 교체 및 부팅',
    equipment: RPI,
    status: 'APPROVED',
    progress: null,
    stepCount: RPI_STEPS.length,
    failureReason: null,
    updatedAt: now(),
    videoUrl: null,
    steps: RPI_STEPS,
  },
  {
    id: 'sk-bed',
    title: '베드 수평 맞추기',
    equipment: PRINTER,
    status: 'REVIEW_PENDING',
    progress: null,
    stepCount: 3,
    failureReason: null,
    updatedAt: now(),
    videoUrl: null,
    steps: [
      step(1, '베드를 홈 위치로 이동', {
        description: 'Prepare → Auto Home을 선택해요.',
        needsReview: true,
        visualCheck: { enabled: true, expectedState: '위에서 촬영했을 때 노즐이 베드 왼쪽 앞에 있고, 화면에 Home 완료가 표시됨' },
      }),
      step(2, '모서리 나사 조정', {
        description: '종이 한 장이 살짝 걸릴 정도로 네 모서리 나사를 돌려요.',
        needsReview: true,
        reviewNotes: ['발화와 화면이 일부 다릅니다. 확인해 주세요.'],
      }),
      step(3, '', { description: null, needsReview: true, reviewNotes: ['근거가 부족해 설명을 만들지 못했어요.'] }),
    ],
  },
  {
    id: 'sk-safety',
    title: '장비 안전 점검',
    equipment: PRINTER,
    status: 'FAILED',
    progress: null,
    stepCount: 0,
    failureReason: 'SPEECH_UNCLEAR',
    updatedAt: now(),
    videoUrl: null,
    steps: [],
  },
];

/** 분석 중인 Skill의 진행을 시간으로 흉내 낸다 (약 20초 후 검토 대기) */
const analysisStartedAt: Record<string, number> = {};
function advanceAnalysis(s: Skill) {
  if (s.status !== 'ANALYZING') return;
  const started = analysisStartedAt[s.id] ?? Date.now();
  const pct = Math.min(100, Math.round(((Date.now() - started) / 20_000) * 100));
  s.progress = pct;
  if (pct >= 100) {
    s.status = 'REVIEW_PENDING';
    s.progress = null;
    s.steps = FILAMENT_STEPS.slice(0, 3).map((st) => ({
      ...st,
      needsReview: true,
      expertTip: st.order === 3 ? null : st.expertTip,
    }));
    s.stepCount = s.steps.length;
    s.updatedAt = now();
  }
}

/** 목록에서 숨긴 요청 (수행자 쪽 / 전수자 쪽 따로) */
const hiddenForRequester = new Set<string>();
const hiddenForExpert = new Set<string>();

const helpRequests: HelpRequest[] = [
  {
    id: 'hr-1',
    skillId: 'sk-filament',
    skillTitle: '필라멘트 교체',
    equipmentName: PRINTER.name,
    stepOrder: 3,
    question: '필라멘트가 중간에 끊겨서 안 빠져요. 어떻게 해요?',
    requesterName: '이수행',
    status: 'UNANSWERED',
    answer: null,
    createdAt: now(),
    answeredAt: null,
  },
];

let currentUser: User | null = null;

/** 레슨 해보기: 같은 Step에서 호출될 때마다 다음 상태로 진행 */
const lessonTicks: Record<string, number> = {};
/** 목업: 대상을 찾은 상태에서는 화면 가운데 조금 아래에 대상 위치를 돌려준다 (Visual Target 표시 확인용) */
const MOCK_TARGET = { x: 0.28, y: 0.42, width: 0.44, height: 0.22 };
/** 처음 찾았을 때는 오른쪽 → 화면 밖으로 나갔다가(OUT_OF_VIEW, 방향 화살표 시연) → 가운데로 */
const MOCK_TARGET_RIGHT = { x: 0.6, y: 0.4, width: 0.36, height: 0.2 };
const LESSON_SEQUENCE: { state: LessonCheckState; progress: number; message: string; target: TargetBox | null }[] = [
  { state: 'READY', progress: 0, message: '대상을 화면 가운데에 비춰 주세요', target: null },
  { state: 'OBSERVING', progress: 25, message: '대상을 찾았어요. 시작해 주세요', target: MOCK_TARGET_RIGHT },
  { state: 'OUT_OF_VIEW', progress: 25, message: '대상이 화면 밖으로 나갔어요. 화살표 쪽으로 카메라를 돌려 주세요', target: null },
  { state: 'CHECKING', progress: 25, message: 'AI가 확인하고 있어요', target: MOCK_TARGET },
  { state: 'PROGRESSING', progress: 45, message: '잘하고 있어요. 계속해 주세요', target: MOCK_TARGET },
  { state: 'ALMOST', progress: 70, message: '거의 다 됐어요', target: MOCK_TARGET },
  { state: 'HOLDING', progress: 90, message: '그대로 잠시 유지해 주세요', target: MOCK_TARGET },
];

function findSkill(id: string) {
  const s = skills.find((x) => x.id === id);
  if (!s) throw new ApiError('NOT_FOUND', '작업을 찾을 수 없어요.', 404);
  return s;
}

const KEYWORDS = ['레버', '온도', '필라멘트', '노즐', '어떻게', '완료', '다 했', '잘못', '눌러', '빼', '넣', '자르', 'LED', '카드', '전원'];

let identifyTick = 0;

export const mockApi: WhatNextApi = {
  async verifyOrganization(code) {
    await wait(500);
    const org = ORG_CODES[code.trim().toUpperCase()];
    if (!org) throw new ApiError('INVALID_ORG_CODE', '조직 코드를 다시 확인해 주세요.', 404);
    return org;
  },

  async login({ email, password, role, organizationId }) {
    await wait(700);
    const acc = ACCOUNTS[email.trim().toLowerCase()];
    if (!acc || acc.password !== password || acc.user.organization.id !== organizationId) {
      throw new ApiError('INVALID_CREDENTIALS', '이메일 또는 비밀번호가 맞지 않아요.', 401);
    }
    if (acc.user.role !== role) {
      const label: Record<Role, string> = { EXPERT: '업무 전수자', PERFORMER: '업무 수행자' };
      throw new ApiError('ROLE_MISMATCH', `이 계정은 ${label[acc.user.role]} 계정이에요.`, 403);
    }
    currentUser = acc.user;
    return { token: `mock-token-${acc.user.id}`, user: acc.user };
  },

  async signup({ name, email, password, role, organizationId }) {
    await wait(800);
    const key = email.trim().toLowerCase();
    if (ACCOUNTS[key]) throw new ApiError('EMAIL_TAKEN', '이미 가입된 이메일이에요.', 409);
    const org = Object.values(ORG_CODES).find((o) => o.id === organizationId);
    if (!org) throw new ApiError('INVALID_ORG_CODE', '조직 코드를 다시 확인해 주세요.', 404);
    const user: User = { id: nextId('u'), name: name.trim(), email: key, role, organization: org };
    ACCOUNTS[key] = { password, user };
    currentUser = user;
    return { token: `mock-token-${user.id}`, user };
  },

  async me() {
    await wait(200);
    if (!currentUser) throw new ApiError('UNAUTHORIZED', '다시 로그인해 주세요.', 401);
    return currentUser;
  },

  async listEquipments() {
    await wait(300);
    return EQUIPMENTS;
  },

  // 목업: 첫 시도는 못 알아봄(4.1-07 실패 시트 확인용), 다음부터 3D 프린터로 인식
  async identifyEquipment() {
    await wait(1200);
    identifyTick += 1;
    if (identifyTick % 2 === 1) return { equipment: null, confidence: null };
    return { equipment: PRINTER, confidence: 0.92 };
  },

  async createSkill(input, onProgress, signal) {
    for (let p = 0; p <= 100; p += 10) {
      throwIfCancelled(signal);
      onProgress?.(p);
      await wait(250);
    }
    throwIfCancelled(signal);
    const equipment = EQUIPMENTS.find((e) => e.id === input.equipmentId) ?? PRINTER;
    const s: Skill = {
      id: nextId('sk'),
      title: input.title,
      equipment,
      status: 'ANALYZING',
      progress: 0,
      stepCount: 0,
      failureReason: null,
      updatedAt: now(),
      videoUrl: input.videoUri,
      steps: [],
    };
    analysisStartedAt[s.id] = Date.now();
    skills.unshift(s);
    return summaryOf(s);
  },

  async listMySkills() {
    await wait(300);
    skills.forEach(advanceAnalysis);
    return skills.map(summaryOf);
  },

  async getSkill(id) {
    await wait(300);
    const s = findSkill(id);
    advanceAnalysis(s);
    return JSON.parse(JSON.stringify(s));
  },

  async updateSteps(id, steps) {
    await wait(400);
    const s = findSkill(id);
    s.steps = steps.map((st, i) => ({ ...st, order: i + 1 }));
    s.stepCount = s.steps.length;
    // 승인된 작업을 고치면 다시 검토 대기 → 재승인 전까지 수행자에게 보이지 않는다
    if (s.status === 'APPROVED') s.status = 'REVIEW_PENDING';
    s.updatedAt = now();
    return JSON.parse(JSON.stringify(s));
  },

  async renameSkill(id, title) {
    await wait(300);
    const s = findSkill(id);
    s.title = title.trim();
    s.updatedAt = now();
    helpRequests.filter((h) => h.skillId === id).forEach((h) => (h.skillTitle = s.title));
    return summaryOf(s);
  },

  async deleteSkill(id) {
    await wait(400);
    const i = skills.findIndex((x) => x.id === id);
    if (i < 0) throw new ApiError('NOT_FOUND', '작업을 찾을 수 없어요.', 404);
    skills.splice(i, 1);
  },

  async approveSkill(id) {
    await wait(600);
    const s = findSkill(id);
    s.status = 'APPROVED';
    s.steps = s.steps.map((st) => ({ ...st, needsReview: false, reviewNotes: [] }));
    s.updatedAt = now();
    return JSON.parse(JSON.stringify(s));
  },

  async reanalyzeSkill(id) {
    await wait(400);
    const s = findSkill(id);
    s.status = 'ANALYZING';
    s.progress = 0;
    s.failureReason = null;
    analysisStartedAt[s.id] = Date.now();
    return summaryOf(s);
  },

  async listApprovedSkills(equipmentId) {
    await wait(300);
    return skills.filter((s) => s.equipment.id === equipmentId && s.status === 'APPROVED').map(summaryOf);
  },

  async checkLesson({ skillId, stepOrder }: LessonFrameInput): Promise<LessonCheckResult> {
    await wait(400);
    const key = `${skillId}:${stepOrder}`;
    const tick = lessonTicks[key] ?? 0;
    lessonTicks[key] = tick + 1;
    const r = LESSON_SEQUENCE[Math.min(tick, LESSON_SEQUENCE.length - 1)];
    return { ...r };
  },

  async verifyLesson({ skillId, stepOrder }, signal) {
    await wait(1200);
    throwIfCancelled(signal);
    const key = `${skillId}:${stepOrder}`;
    const tick = lessonTicks[key] ?? 0;
    lessonTicks[key] = 0;
    if (tick >= 5) return { result: 'PASS', verifiedBy: 'AI', reason: null };
    if (tick <= 1) return { result: 'RETRY', verifiedBy: 'AI', reason: 'NOT_STARTED' };
    return { result: 'RETRY', verifiedBy: 'AI', reason: 'UNCONFIRMED' };
  },

  async ask({ skillId, stepOrder, question }, signal) {
    await wait(1500);
    throwIfCancelled(signal);
    const s = findSkill(skillId);
    const st = s.steps.find((x) => x.order === stepOrder);
    const q = question.replace(/\s/g, '');
    const matched = st && KEYWORDS.some((k) => q.includes(k.replace(/\s/g, '')));
    if (!st || !matched) return { answerable: false, answer: null, source: null, reason: 'NO_EVIDENCE' };
    const parts = [st.description ?? st.instruction];
    if (st.warning) parts.push(`주의: ${st.warning}`);
    if (st.visualCheck.expectedState) parts.push(`'${st.visualCheck.expectedState}' 상태가 되면 완료예요.`);
    return { answerable: true, answer: parts.join(' '), source: { type: 'EXPERT_VIDEO', stepOrder, clip: st.clip } };
  },

  async createHelpRequest({ skillId, stepOrder, question }) {
    await wait(500);
    const s = findSkill(skillId);
    const req: HelpRequest = {
      id: nextId('hr'),
      skillId,
      skillTitle: s.title,
      equipmentName: s.equipment.name,
      stepOrder,
      question,
      requesterName: currentUser?.name ?? '수행자',
      status: 'UNANSWERED',
      answer: null,
      createdAt: now(),
      answeredAt: null,
    };
    helpRequests.unshift(req);
    return req;
  },

  async listMyHelpRequests() {
    await wait(300);
    return helpRequests.filter((h) => h.requesterName === (currentUser?.name ?? h.requesterName) && !hiddenForRequester.has(h.id));
  },

  async listReceivedHelpRequests() {
    await wait(300);
    return helpRequests.filter((h) => !hiddenForExpert.has(h.id));
  },

  async answerHelpRequest(id, answer) {
    await wait(500);
    const h = helpRequests.find((x) => x.id === id);
    if (!h) throw new ApiError('NOT_FOUND', '요청을 찾을 수 없어요.', 404);
    h.answer = answer;
    h.status = 'ANSWERED';
    h.answeredAt = now();
    return { ...h };
  },

  async updateHelpRequest(id, question) {
    await wait(400);
    const h = helpRequests.find((x) => x.id === id);
    if (!h) throw new ApiError('NOT_FOUND', '요청을 찾을 수 없어요.', 404);
    if (h.status === 'ANSWERED') throw new ApiError('ALREADY_ANSWERED', '이미 답변이 도착해서 질문을 고칠 수 없어요.', 409);
    h.question = question.trim();
    return { ...h };
  },

  async deleteHelpRequest(id) {
    await wait(400);
    const i = helpRequests.findIndex((x) => x.id === id);
    if (i < 0) throw new ApiError('NOT_FOUND', '요청을 찾을 수 없어요.', 404);
    const h = helpRequests[i];
    if (currentUser?.role === 'EXPERT') {
      if (h.status !== 'ANSWERED') throw new ApiError('FORBIDDEN', '답변한 요청만 지울 수 있어요.', 403);
      hiddenForExpert.add(id);
    } else if (h.status === 'UNANSWERED') {
      helpRequests.splice(i, 1); // 답변 전: 요청 취소
    } else {
      hiddenForRequester.add(id); // 답변 후: 내 목록에서만 숨김
    }
  },
};

/** 앱을 다시 켰을 때 저장된 사용자로 목업 세션을 복원 */
export function restoreMockUser(user: User | null) {
  currentUser = user;
}
