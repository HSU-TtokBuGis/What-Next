import { StyleSheet, View, ViewStyle } from 'react-native';
import { colors, iconSize, radius, size, space } from '../theme/tokens';
import { Icon, IconName } from './Icon';
import { Txt } from './Txt';

/**
 * Figma 표준 칩: H24 · 알약형 · 테두리 없음 · Caption 12/16 가운데 정렬.
 * - soft    AI 분석 중   lime100 / lime600
 * - lime    검토 대기    lime200 / lime600
 * - success 승인됨       lime600 / line
 * - error   분석 실패    red500  / line
 * - source  출처·추천 칩 H28 · lime100 / chip text(lime800)
 * - muted   출처 칩 H28 · graphite300 / chip text (전수자에게 전달됨)
 */
export type ChipTone = 'lime' | 'soft' | 'source' | 'muted' | 'success' | 'error' | 'neutral' | 'dark' | 'outline';

type Props = {
  label: string;
  tone?: ChipTone;
  icon?: IconName;
  style?: ViewStyle;
  /** 가로로 꽉 차고 가운데 정렬 (문맥 칩 · 출처 칩) */
  block?: boolean;
  /** 상태 칩: 고정 폭 105 가운데 정렬 (Figma 작업 카드) */
  fixed?: boolean;
};

/** 상태는 색만으로 구분하지 않고 항상 텍스트를 함께 표시한다. */
export function Chip({ label, tone = 'lime', icon, style, block, fixed }: Props) {
  const p = tones()[tone];
  return (
    <View
      style={[
        styles.chip,
        { backgroundColor: p.bg, borderColor: p.border, borderWidth: p.border === 'transparent' ? 0 : 1 },
        (tone === 'source' || tone === 'muted') && styles.tall,
        block && styles.block,
        fixed && styles.fixed,
        style,
      ]}
    >
      {icon ? <Icon name={icon} size={iconSize.inline} color={p.fg} /> : null}
      <Txt variant="caption" color={p.fg} numberOfLines={1}>
        {label}
      </Txt>
    </View>
  );
}

/** 칩 색 (테마에 따라 바뀌므로 그릴 때마다 읽는다) */
const tones = (): Record<ChipTone, { bg: string; fg: string; border: string }> => ({
  soft: { bg: colors.lime100, fg: colors.success, border: 'transparent' },
  lime: { bg: colors.lime200, fg: colors.success, border: 'transparent' },
  source: { bg: colors.lime100, fg: colors.chipText, border: 'transparent' },
  muted: { bg: colors.mutedChip, fg: colors.chipText, border: 'transparent' }, // '전수자에게 전달됨'
  success: { bg: colors.lime600, fg: colors.onSuccess, border: 'transparent' },
  error: { bg: colors.error, fg: colors.onErrorChip, border: 'transparent' },
  neutral: { bg: colors.lime50, fg: colors.gray700, border: colors.line },
  dark: { bg: 'rgba(28,31,35,0.72)', fg: colors.lime, border: 'transparent' },
  outline: { bg: colors.surface, fg: colors.graphite, border: colors.line },
});

const styles = StyleSheet.create({
  chip: {
    alignSelf: 'flex-start',
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.xxs,
    height: size.chip,
    paddingHorizontal: space.sm,
    borderRadius: radius.pill,
  },
  tall: { height: size.chipTall },
  block: { alignSelf: 'stretch' },
  fixed: { width: 105, paddingHorizontal: space.md },
});
