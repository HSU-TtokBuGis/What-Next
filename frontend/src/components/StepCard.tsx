import { Pressable, StyleSheet, View } from 'react-native';
import type { Step } from '../api/types';
import { criteriaWarnings } from '../lib/criteria';
import { colors, radius, space, themedStyles } from '../theme/tokens';
import { IconLabel } from './Icon';
import { Txt } from './Txt';

/** 단계 번호 원 32 (graphite · 형광 라임 Caption) — 초안 검토의 두 카드가 함께 쓴다 */
export function StepNumber({ order }: { order: number }) {
  return (
    <View style={styles.num}>
      <Txt variant="caption" color={colors.lime} center>
        {String(order).padStart(2, '0')}
      </Txt>
    </View>
  );
}

/**
 * 초안 검토 단계 카드 — 표준 카드(흰 바탕 · line 1px · 모서리 12 · 안쪽 16 · 간격 12)
 * ① 번호 원 + 제목 Body-Strong
 * ② 경고가 있으면: '완료 기준' Caption → 기준 Body-S → 경고 상자(경고 아이콘 20 · bg/app · 모서리 12 · 안쪽 12)
 *    없으면: '주의 · …' / 'TIP · …' Caption lime800
 * 카드를 누르면 단계 수정으로 이동
 */
type StepCardProps = {
  step: Step;
  onPress?: () => void;
  /** 기기에 임시 저장된 수정 내용이 있음 */
  hasDraft?: boolean;
};

export function StepCard({ step, onPress, hasDraft }: StepCardProps) {
  const missing = !step.instruction.trim();
  const warnings = step.visualCheck.enabled ? criteriaWarnings(step.visualCheck.expectedState) : [];
  const notes: string[] = [];
  if (step.visualTarget) notes.push(`대상 · ${step.visualTarget}`);
  if (step.warning) notes.push(`주의 · ${step.warning}`);
  if (step.expertTip) notes.push(`TIP · ${step.expertTip}`);

  return (
    <Pressable
      onPress={onPress}
      disabled={!onPress}
      accessibilityRole={onPress ? 'button' : undefined}
      accessibilityLabel={onPress ? `${step.order}단계 수정` : undefined}
      style={({ pressed }) => [styles.card, missing && styles.cardError, pressed && { backgroundColor: colors.lime50 }]}
    >
      <View style={styles.head}>
        <StepNumber order={step.order} />
        <Txt variant="bodyStrong" style={styles.title} color={missing ? colors.error : colors.graphite}>
          {missing ? '단계 설명을 입력해 주세요' : step.instruction}
        </Txt>
      </View>

      <View style={styles.body}>
        {warnings.length ? (
          <>
            <Txt variant="caption" color={colors.textSecondary}>
              완료 기준
            </Txt>
            <Txt variant="bodyS">{step.visualCheck.expectedState}</Txt>
            {warnings.map((w) => (
              <IconLabel
                key={w.kind}
                icon="alert-circle"
                label={w.short}
                variant="bodyS"
                color={colors.error}
                flex
                style={styles.warnBox}
              />
            ))}
          </>
        ) : (
          notes.map((n) => (
            <Txt key={n} variant="caption" color={colors.lime800}>
              {n}
            </Txt>
          ))
        )}
        {step.reviewNotes.map((n) => (
          <Txt key={n} variant="caption" color={colors.error}>
            {n}
          </Txt>
        ))}
        {hasDraft ? (
          <Txt variant="caption" color={colors.textSecondary}>
            임시 저장된 수정 있음
          </Txt>
        ) : null}
      </View>
    </Pressable>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    card: {
      backgroundColor: colors.surface,
      borderRadius: radius.card,
      borderWidth: 1,
      borderColor: colors.line,
      padding: space.md,
      gap: space.sm,
    },
    cardError: { borderColor: colors.error },
    head: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
    num: { width: 32, height: 32, borderRadius: 16, backgroundColor: colors.ink, justifyContent: 'center' },
    title: { flex: 1 },
    body: { gap: space.xs, paddingLeft: 32 + space.sm },
    warnBox: {
      backgroundColor: colors.background,
      borderRadius: radius.card,
      padding: space.sm,
    },
  }),
);
