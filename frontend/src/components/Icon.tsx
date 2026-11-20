import { StyleSheet, View, ViewStyle } from 'react-native';
import { Feather } from '@expo/vector-icons';
import { colors, iconSize, space, type } from '../theme/tokens';
import { Txt, TxtVariant } from './Txt';

export type IconName = keyof typeof Feather.glyphMap;

/** 재생 삼각형은 무게중심이 왼쪽에 있어 원 안에서 치우쳐 보인다 → 오른쪽으로 살짝 옮긴다 (광학 보정) */
const OPTICAL_X: Partial<Record<IconName, number>> = { play: 0.08 };

/** 아웃라인 아이콘 (Feather). 크기는 iconSize 토큰만 쓴다 */
export function Icon({ name, size = iconSize.md, color = colors.graphite }: { name: IconName; size?: number; color?: string }) {
  const dx = OPTICAL_X[name];
  return <Feather name={name} size={size} color={color} style={dx ? { transform: [{ translateX: size * dx }] } : undefined} />;
}

/** 글자 스타일에 맞는 아이콘 크기와 간격 */
function metrics(variant: TxtVariant) {
  if (variant === 'caption') return { size: iconSize.inline, gap: space.xxs };
  if (variant === 'bodyS' || variant === 'bodySMedium') return { size: iconSize.inline, gap: space.xxs };
  return { size: iconSize.sm, gap: space.xs };
}

/**
 * 아이콘 + 글자 한 줄.
 * 아이콘을 글자 첫 줄의 줄 높이 상자 안에 가운데로 두기 때문에, 글자가 여러 줄이 되어도 첫 줄과 정확히 맞는다.
 */
export function IconLabel({
  icon,
  label,
  variant = 'caption',
  color = colors.graphite,
  iconColor,
  iconEnd,
  numberOfLines,
  flex,
  style,
}: {
  icon: IconName;
  label: string;
  variant?: TxtVariant;
  color?: string;
  iconColor?: string;
  /** 아이콘을 글자 뒤에 (링크 화살표) */
  iconEnd?: boolean;
  numberOfLines?: number;
  /** 글자가 남은 폭을 채우고 줄바꿈 */
  flex?: boolean;
  style?: ViewStyle;
}) {
  const m = metrics(variant);
  const box = (
    <View style={[styles.iconBox, { height: type[variant].lineHeight, width: m.size }]}>
      <Icon name={icon} size={m.size} color={iconColor ?? color} />
    </View>
  );
  return (
    <View style={[styles.row, { gap: m.gap }, style]}>
      {iconEnd ? null : box}
      <Txt variant={variant} color={color} numberOfLines={numberOfLines} style={flex ? styles.flex : undefined}>
        {label}
      </Txt>
      {iconEnd ? box : null}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'flex-start' },
  iconBox: { alignItems: 'center', justifyContent: 'center' },
  flex: { flex: 1 },
});
