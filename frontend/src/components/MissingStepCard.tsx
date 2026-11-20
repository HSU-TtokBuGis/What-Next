import { StyleSheet, View } from 'react-native';
import type { Step, StepEdit } from '../api/types';
import { colors, radius, space, themedStyles } from '../theme/tokens';
import { IconLabel } from './Icon';
import { StepNumber } from './StepCard';
import { TextField } from './TextField';
import { Txt } from './Txt';

/** 단계 편집 화면(S-15)과 같은 임시 저장 형식 — 두 화면이 같은 초안을 이어서 쓴다 */
export type StepForm = {
  instruction: string;
  /** 봐야 할 대상 · 있는 곳 */
  target: string;
  where: string;
  /** 주의사항 · 완료 기준: 한 줄에 하나 */
  warning: string;
  tip: string;
  expected: string;
};

export const formFromStep = (st: Step): StepForm => ({
  instruction: st.instruction,
  target: st.visualTarget ?? '',
  where: st.where ?? '',
  warning: st.warning ?? '',
  tip: st.expertTip ?? '',
  expected: st.visualCheck.expectedState ?? '',
});

const lines = (text: string) =>
  text
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean);

/** 입력값 중 원래 단계와 달라진 칸만 AI 서버 고치기로 보낸다 */
export function editFromForm(st: Step, f: StepForm): StepEdit {
  const before = formFromStep(st);
  const edit: StepEdit = {};
  if (f.instruction.trim() !== before.instruction.trim()) edit.instruction = f.instruction.trim();
  if (f.target.trim() !== before.target.trim()) edit.target = f.target.trim();
  if (f.where.trim() !== before.where.trim()) edit.where = f.where.trim();
  if (f.tip.trim() !== before.tip.trim()) edit.tip = f.tip.trim();
  if (lines(f.warning).join('\n') !== lines(before.warning).join('\n')) edit.warnings = lines(f.warning);
  if (lines(f.expected).join('\n') !== lines(before.expected).join('\n')) edit.complete = lines(f.expected);
  return edit;
}

/**
 * 단계 설명이 비어 있는 단계를 초안 검토 화면 안에서 바로 채우는 카드
 * (Figma 오류 4.2-03 · S-14 빈 단계 설명 / 2.5-05 뒤로가기 확인)
 * 표준 카드(흰 바탕 · line 1px · 모서리 12 · 안쪽 16 · 간격 16) · 번호 원 + 제목 Body-Strong
 * 단계 설명(필수, 비면 빨강 테두리 + ! 안내) · 주의사항(lime600 라벨) · TIP
 */
export function MissingStepCard({ step, form, onChange }: { step: Step; form: StepForm; onChange: (patch: Partial<StepForm>) => void }) {
  const empty = !form.instruction.trim();
  return (
    <View style={[styles.card, !empty && { borderColor: colors.line }]}>
      <View style={styles.head}>
        <StepNumber order={step.order} />
        <Txt variant="bodyStrong" style={{ flex: 1 }} numberOfLines={1}>
          {form.instruction.trim() || `${String(step.order).padStart(2, '0')}단계`}
        </Txt>
      </View>

      <View style={styles.field}>
        <TextField
          label="단계 설명"
          placeholder="이 단계에서 할 일을 적어 주세요"
          value={form.instruction}
          onChangeText={(t) => onChange({ instruction: t })}
          status={empty ? 'error' : 'default'}
        />
        {empty ? <IconLabel icon="alert-circle" label="단계 설명을 입력해 주세요" color={colors.error} /> : null}
      </View>

      <View style={styles.field}>
        <Txt variant="caption" color={colors.success}>
          주의사항
        </Txt>
        <TextField value={form.warning} onChangeText={(t) => onChange({ warning: t })} placeholder="없음 · 직접 작성" />
      </View>

      <View style={styles.field}>
        <Txt variant="caption">TIP</Txt>
        <TextField value={form.tip} onChangeText={(t) => onChange({ tip: t })} placeholder="없음 · 직접 작성" />
      </View>
    </View>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    card: {
      backgroundColor: colors.surface,
      borderRadius: radius.card,
      borderWidth: 1,
      borderColor: colors.error,
      padding: space.md,
      gap: space.md,
    },
    head: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
    field: { gap: space.xs },
  }),
);
