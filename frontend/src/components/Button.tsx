import { ActivityIndicator, Pressable, StyleSheet, View, ViewStyle } from 'react-native';
import { colors, iconSize, radius, size, space } from '../theme/tokens';
import { Icon, IconName } from './Icon';
import { Txt } from './Txt';

export type ButtonType = 'primary' | 'secondary' | 'ghost' | 'lime';

type Props = {
  label: string;
  onPress?: () => void;
  type?: ButtonType;
  disabled?: boolean;
  loading?: boolean;
  /** 로딩 중에 보여 줄 문구 (예: "업로드 중 · 65%") */
  loadingLabel?: string;
  icon?: IconName;
  style?: ViewStyle;
  accessibilityLabel?: string;
};

/** 버튼 H56 · 알약형 · 라벨 Body-Strong 16/24 · 좌우 20 · 그림자 없음. Primary / Secondary / Ghost × 기본·눌림·비활성·로딩 */
export function Button({ label, onPress, type = 'primary', disabled, loading, loadingLabel, icon, style, accessibilityLabel }: Props) {
  const inactive = disabled || loading;
  const palette = buttonPalette()[type];

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? label}
      accessibilityState={{ disabled: !!inactive, busy: !!loading }}
      disabled={inactive}
      onPress={onPress}
      style={({ pressed }) => [
        styles.base,
        { backgroundColor: palette.bg, borderColor: palette.border },
        pressed && { backgroundColor: palette.pressedBg },
        disabled && !loading && { backgroundColor: palette.disabledBg, borderColor: palette.disabledBorder },
        style,
      ]}
    >
      <View style={styles.row}>
        {loading ? (
          <ActivityIndicator size="small" color={palette.fg} />
        ) : icon ? (
          <Icon name={icon} size={iconSize.sm} color={disabled ? palette.disabledFg : palette.fg} />
        ) : null}
        <Txt variant="bodyStrong" color={disabled && !loading ? palette.disabledFg : palette.fg} numberOfLines={1}>
          {loading && loadingLabel ? loadingLabel : label}
        </Txt>
      </View>
    </Pressable>
  );
}

/** 버튼 색 (테마에 따라 바뀌므로 그릴 때마다 읽는다). 다크의 Primary는 형광 라임 바탕 + 어두운 글자 */
const buttonPalette = (): Record<
  ButtonType,
  { bg: string; fg: string; border: string; pressedBg: string; disabledBg: string; disabledFg: string; disabledBorder: string }
> => ({
  primary: {
    bg: colors.primaryBg,
    fg: colors.primaryFg,
    border: colors.primaryBg,
    pressedBg: colors.primaryPressed,
    disabledBg: colors.lime50,
    disabledFg: colors.gray400,
    disabledBorder: colors.lime50,
  },
  secondary: {
    bg: colors.surface,
    fg: colors.graphite,
    border: colors.graphite,
    pressedBg: colors.lime100,
    disabledBg: colors.surface,
    disabledFg: colors.gray400,
    disabledBorder: colors.gray200,
  },
  ghost: {
    bg: 'transparent',
    fg: colors.graphite,
    border: 'transparent',
    pressedBg: colors.lime100,
    disabledBg: 'transparent',
    disabledFg: colors.gray400,
    disabledBorder: 'transparent',
  },
  lime: {
    bg: colors.lime,
    fg: colors.graphite,
    border: colors.lime,
    pressedBg: colors.limePressed,
    // 형광 라임 버튼은 카메라(어두운 바탕) 위에서만 쓰므로 비활성도 고정 어두운 색
    disabledBg: colors.inkSoft,
    disabledFg: colors.inkMuted,
    disabledBorder: colors.inkSoft,
  },
});

const styles = StyleSheet.create({
  base: {
    minHeight: size.button,
    borderRadius: radius.pill,
    borderWidth: 1,
    paddingHorizontal: space.screen,
    alignItems: 'center',
    justifyContent: 'center',
  },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
});
