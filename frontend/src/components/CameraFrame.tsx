import { StyleSheet, View, ViewStyle } from 'react-native';
import { colors } from '../theme/tokens';

type Inset = number | { top: number; right: number; bottom: number; left: number };

/**
 * 카메라 위 인식 프레임 (Design System Camera Overlay): 형광 라임 #C6F45E · 둥근 모서리 꺾쇠 · 선 두께 3.
 */
export function CameraFrame({
  color = colors.lime,
  inset = 24,
  size = 32,
  thickness = 3,
  rounded = 8,
}: {
  color?: string;
  inset?: Inset;
  size?: number;
  thickness?: number;
  rounded?: number;
}) {
  const m: ViewStyle =
    typeof inset === 'number'
      ? { margin: inset }
      : { marginTop: inset.top, marginRight: inset.right, marginBottom: inset.bottom, marginLeft: inset.left };
  const base: ViewStyle = { position: 'absolute', width: size, height: size, borderColor: color };
  const t = thickness;
  return (
    <View pointerEvents="none" style={[StyleSheet.absoluteFill, m]}>
      <View style={[base, { top: 0, left: 0, borderTopWidth: t, borderLeftWidth: t, borderTopLeftRadius: rounded }]} />
      <View style={[base, { top: 0, right: 0, borderTopWidth: t, borderRightWidth: t, borderTopRightRadius: rounded }]} />
      <View style={[base, { bottom: 0, left: 0, borderBottomWidth: t, borderLeftWidth: t, borderBottomLeftRadius: rounded }]} />
      <View style={[base, { bottom: 0, right: 0, borderBottomWidth: t, borderRightWidth: t, borderBottomRightRadius: rounded }]} />
    </View>
  );
}
