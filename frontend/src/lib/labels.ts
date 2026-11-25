import type { ChipTone } from '../components/Chip';
import type { AnswerSourceType, FailureReason, Role, SkillStatus } from '../api/types';

export const ROLE_LABEL: Record<Role, string> = { EXPERT: '업무 전수자', PERFORMER: '업무 수행자' };

export const STATUS_CHIP: Record<SkillStatus, { label: string; tone: ChipTone }> = {
  UPLOADING: { label: '업로드 중', tone: 'neutral' },
  ANALYZING: { label: 'AI 분석 중', tone: 'soft' },
  REVIEW_PENDING: { label: '검토 대기', tone: 'lime' },
  APPROVED: { label: '승인됨', tone: 'success' },
  FAILED: { label: '분석 실패', tone: 'error' },
};

/** Figma FR02-E1: 제목은 같고 원인 문구만 다르다 */
export const FAILURE: Record<FailureReason, { title: string; guide: string }> = {
  SPEECH_UNCLEAR: { title: '작업 단계를 만들지 못했어요', guide: '설명 음성이 잘 들리지 않았어요.\n조용한 곳에서 다시 촬영해 주세요.' },
  EQUIPMENT_NOT_VISIBLE: { title: '작업 단계를 만들지 못했어요', guide: '영상에서 장비가 잘 보이지 않았어요.' },
  EQUIPMENT_NOT_IDENTIFIED: { title: '작업 단계를 만들지 못했어요', guide: '장비를 알아보지 못했어요.' },
  FRAME_EXTRACTION_FAILED: {
    title: '작업 단계를 만들지 못했어요',
    guide: '영상에서 분석할 장면을 찾지 못했어요.\n흔들리지 않게 다시 촬영해 주세요.',
  },
  UPLOAD_FAILED: { title: '영상을 올리지 못했어요', guide: '인터넷 연결을 확인하고 다시 등록해 주세요.' },
  UNKNOWN: { title: '작업 단계를 만들지 못했어요', guide: '다시 분석하거나 영상을 다시 촬영해 주세요.' },
};
export const FAILURE_KEEP = '촬영한 영상과 입력한 내용은 그대로예요.';

export function formatDuration(sec: number) {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export function formatDate(iso: string) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return `${d.getMonth() + 1}.${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

/** 답변 출처 칩 (AI_API_GUIDE §7-1) */
export const SOURCE_LABEL: Record<AnswerSourceType, string> = {
  LESSON_GUIDE: '레슨 안내',
  EXPERT_VIDEO: '전수자 영상',
  EXPERT_ANSWER: '전수자 답변',
  MANUAL: '설명서',
};
