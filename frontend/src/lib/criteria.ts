// 완료 기준(visualCheck.expectedState) 점검: Figma '초안 검토 · 완료 기준 경고'
// 레슨에서 AI가 카메라 한 장면으로 판단하므로, 기준은 "화면에 보이는 한 가지 상태"여야 한다.

/** short: 카드 안 경고(Figma 문구) · message: 편집 화면 안내 */
export type CriteriaWarning = { kind: 'CAMERA_DIRECTION' | 'MULTIPLE_CONDITIONS' | 'NOT_VISIBLE'; short: string; message: string };

const CAMERA_WORDS = ['촬영', '카메라', '찍', '각도', '방향에서', '정면에서', '위에서', '옆에서'];
const MULTI_WORDS = ['그리고', '하고 ', '및 ', '또는', '이후', '다음에', '동시에'];
const INVISIBLE_WORDS = ['소리', '느낌', '냄새', '딸깍', '감촉', '시간이 지나'];

export function criteriaWarnings(text: string | null | undefined): CriteriaWarning[] {
  const t = (text ?? '').trim();
  if (!t) return [];
  const out: CriteriaWarning[] = [];
  if (CAMERA_WORDS.some((w) => t.includes(w))) {
    out.push({ kind: 'CAMERA_DIRECTION', short: '완료 기준에 촬영 방향 표현이 있어요', message: '촬영 방향은 빼고, 완료됐을 때 보이는 상태만 적어 주세요.' });
  }
  const commas = (t.match(/[,·]/g) ?? []).length;
  if (commas >= 1 || MULTI_WORDS.some((w) => t.includes(w))) {
    out.push({ kind: 'MULTIPLE_CONDITIONS', short: '조건이 여러 개예요 — 변화 하나만 남기세요', message: '조건이 여러 개예요. 한 장면에서 확인할 한 가지 상태로 나눠 주세요.' });
  }
  if (INVISIBLE_WORDS.some((w) => t.includes(w))) {
    out.push({ kind: 'NOT_VISIBLE', short: '화면에 보이지 않는 기준이에요', message: '소리·느낌처럼 화면에 보이지 않는 기준은 AI가 확인할 수 없어요.' });
  }
  return out;
}
