import { Pressable, StyleSheet } from 'react-native';
import { colors, space } from '../theme/tokens';
import { IconLabel, IconName } from './Icon';
import { TxtVariant } from './Txt';

/**
 * 글자 링크: Caption(또는 지정한 글꼴) + 글자 뒤 화살표 아이콘 (Caption 옆 16 · 간격 4).
 * 카드 안 보조 동작('작업 보기', '다시 분석')처럼 버튼보다 가벼운 이동에 쓴다.
 * onPress가 없으면 카드 전체를 누르는 경우의 표시용 라벨로만 그린다.
 */
export function TextLink({
  label,
  onPress,
  color = colors.graphite,
  variant = 'caption',
  icon = 'chevron-right',
}: {
  label: string;
  onPress?: () => void;
  color?: string;
  variant?: TxtVariant;
  icon?: IconName;
}) {
  const body = <IconLabel icon={icon} label={label} variant={variant} color={color} iconEnd />;
  if (!onPress) return body;
  return (
    <Pressable
      onPress={onPress}
      hitSlop={space.sm}
      accessibilityRole="button"
      accessibilityLabel={label}
      style={({ pressed }) => [styles.touch, pressed && { opacity: 0.6 }]}
    >
      {body}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  touch: { minHeight: 24, justifyContent: 'center' },
});
