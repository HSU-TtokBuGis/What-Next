import { StyleSheet, View, ViewStyle } from 'react-native';
import { Feather } from '@expo/vector-icons';
import Svg, { Path } from 'react-native-svg';
import { colors, iconSize, space, type } from '../theme/tokens';
import { Txt, TxtVariant } from './Txt';

export type IconName = keyof typeof Feather.glyphMap;

/** 재생 삼각형은 무게중심이 왼쪽에 있어 원 안에서 치우쳐 보인다 → 오른쪽으로 살짝 옮긴다 (광학 보정) */
const OPTICAL_X: Partial<Record<IconName, number>> = { play: 0.08 };

/** 속을 채운 모양이 있는 아이콘: Feather와 같은 24 격자 · 같은 외곽선(굵기 2)에 속만 채운다 */
const FILLED_PATH: Partial<Record<IconName, string>> = { bookmark: 'M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z' };

/** 아웃라인 아이콘 (Feather). 크기는 iconSize 토큰만 쓴다. filled면 속을 같은 색으로 채운다 (채운 모양이 있는 아이콘만) */
export function Icon({
  name,
  size = iconSize.md,
  color = colors.graphite,
  filled,
}: {
  name: IconName;
  size?: number;
  color?: string;
  filled?: boolean;
}) {
  const path = filled ? FILLED_PATH[name] : undefined;
  if (path) {
    return (
      <Svg width={size} height={size} viewBox="0 0 24 24">
        <Path d={path} fill={color} stroke={color} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
      </Svg>
    );
  }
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
  iconFilled,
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
  /** 아이콘 속을 채운다 (선택됨 상태 등) */
  iconFilled?: boolean;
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
      <Icon name={icon} size={m.size} color={iconColor ?? color} filled={iconFilled} />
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
