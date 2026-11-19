// Figma 컴포넌트 (Button · Header · Chip · Card · 하단 탭 · 빈 화면 · 바텀시트 · 모달 · 토스트)
import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { ActivityIndicator, Animated, Modal, Pressable, ScrollView, StyleProp, StyleSheet, Text, TextStyle, View, ViewStyle } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Path } from "react-native-svg";
import { C, F, R, T } from "./theme";

export function Txt({ style, children, ...p }: React.ComponentProps<typeof Text>) {
  return <Text {...p} style={[T.body, style]}>{children}</Text>;
}

export function Screen({ children, dark, style }: { children: React.ReactNode; dark?: boolean; style?: StyleProp<ViewStyle> }) {
  const ins = useSafeAreaInsets();
  return <View style={[{ flex: 1, backgroundColor: dark ? C.dark : C.bg, paddingTop: ins.top }, style]}>{children}</View>;
}

/** ← 제목 (또는 ✕ 제목) + 오른쪽 */
export function Header({ title, onBack, close, right, dark }: { title: string; onBack?: () => void; close?: boolean; right?: React.ReactNode; dark?: boolean }) {
  const col = dark ? "#fff" : C.ink;
  return (
    <View style={s.header}>
      {onBack ? (
        <Pressable accessibilityRole="button" accessibilityLabel={close ? "닫기" : "뒤로"} onPress={onBack} hitSlop={12} style={s.headerBtn} testID="header-back">
          <Text style={{ fontSize: close ? 22 : 24, color: col, fontFamily: F.regular }}>{close ? "✕" : "←"}</Text>
        </Pressable>
      ) : null}
      <Text style={[T.h2, { color: col, flex: 1 }]} numberOfLines={1}>{title}</Text>
      {right}
    </View>
  );
}

export function Logo({ size = 28, word = true }: { size?: number; word?: boolean }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
      <Svg width={size * 1.3} height={size} viewBox="0 0 26 20">
        <Path d="M3 2 L8 18" stroke={C.olive} strokeWidth={4.2} strokeLinecap="round" />
        <Path d="M9 18 L13 4 L18 18 L23 2" stroke={C.lime} strokeWidth={4.2} strokeLinecap="round" strokeLinejoin="round" fill="none" />
      </Svg>
      {word ? <Text style={{ fontFamily: F.bold, fontSize: 12, color: C.ink }}>왓넥스트</Text> : null}
    </View>
  );
}

type BtnKind = "dark" | "outline" | "ghost" | "soft";
export function Btn({ title, onPress, kind = "dark", disabled, loading, style, testID, small }:
  { title: string; onPress?: () => void; kind?: BtnKind; disabled?: boolean; loading?: boolean; style?: StyleProp<ViewStyle>; testID?: string; small?: boolean }) {
  const off = disabled || loading;
  const bg = off ? C.disabled : kind === "dark" ? C.charcoal : kind === "soft" ? C.limeSoft : kind === "outline" ? C.card : "transparent";
  const fg = off ? C.disabledText : kind === "dark" ? C.limeText : C.ink;
  return (
    <Pressable accessibilityRole="button" testID={testID} disabled={off} onPress={onPress}
      style={({ pressed }) => [s.btn, small && { minHeight: 40, paddingHorizontal: 14 }, { backgroundColor: bg, borderColor: kind === "outline" && !off ? C.ink : "transparent", transform: [{ scale: pressed ? 0.98 : 1 }] }, style]}>
      {loading ? <ActivityIndicator color={C.olive} style={{ marginRight: 8 }} /> : null}
      <Text style={{ fontFamily: F.medium, fontSize: small ? 14 : 16, color: fg }}>{title}</Text>
    </Pressable>
  );
}

export function Chip({ label, tone = "soft", style, textStyle }: { label: string; tone?: "soft" | "lime" | "olive" | "danger" | "wait" | "brand"; style?: StyleProp<ViewStyle>; textStyle?: StyleProp<TextStyle> }) {
  const bg = { soft: C.limeSoft, lime: C.limeMid, olive: C.olive, danger: C.danger, wait: C.waitChip, brand: C.lime }[tone];
  const fg = tone === "olive" || tone === "danger" ? "#fff" : tone === "wait" ? "#3A3F46" : C.oliveText;
  return <View style={[s.chip, { backgroundColor: bg }, style]}><Text style={[{ fontFamily: F.medium, fontSize: 12, color: fg }, textStyle]}>{label}</Text></View>;
}

/** 상단 '장비 · Step n/N' 연라임 띠 */
export function StepBanner({ text, style }: { text: string; style?: StyleProp<ViewStyle> }) {
  return <View style={[s.banner, style]}><Text style={{ fontFamily: F.medium, fontSize: 13, color: C.oliveText }} numberOfLines={1}>{text}</Text></View>;
}

export function Card({ children, style, onPress, testID }: { children: React.ReactNode; style?: StyleProp<ViewStyle>; onPress?: () => void; testID?: string }) {
  if (onPress) return <Pressable testID={testID} onPress={onPress} style={({ pressed }) => [s.card, pressed && { opacity: 0.85 }, style]}>{children}</Pressable>;
  return <View testID={testID} style={[s.card, style]}>{children}</View>;
}

export function Tabs<K extends string>({ tabs, active, onChange }: { tabs: { key: K; label: string }[]; active: K; onChange: (k: K) => void }) {
  const ins = useSafeAreaInsets();
  return (
    <View style={[s.tabs, { paddingBottom: Math.max(ins.bottom, 10) }]}>
      {tabs.map(t => (
        <Pressable key={t.key} testID={`tab-${t.key}`} accessibilityRole="tab" accessibilityState={{ selected: active === t.key }} onPress={() => onChange(t.key)} style={s.tab}>
          <Text style={{ fontFamily: active === t.key ? F.bold : F.regular, fontSize: 12, color: active === t.key ? C.ink : C.muted }}>{t.label}</Text>
          <View style={[s.tabBar, { backgroundColor: active === t.key ? C.limeLine : "transparent" }]} />
        </Pressable>
      ))}
    </View>
  );
}

/** 위쪽 탭 (보관함: 북마크 | 질문·답변) */
export function TopTabs<K extends string>({ tabs, active, onChange }: { tabs: { key: K; label: string }[]; active: K; onChange: (k: K) => void }) {
  return (
    <View style={{ flexDirection: "row", borderBottomWidth: 1, borderColor: C.line }}>
      {tabs.map(t => (
        <Pressable key={t.key} testID={`toptab-${t.key}`} onPress={() => onChange(t.key)} style={{ flex: 1, alignItems: "center", paddingTop: 10 }}>
          <Text style={{ fontFamily: active === t.key ? F.bold : F.regular, fontSize: 15, color: active === t.key ? C.ink : C.muted, marginBottom: 10 }}>{t.label}</Text>
          <View style={{ height: 3, alignSelf: "stretch", backgroundColor: active === t.key ? C.limeLine : "transparent" }} />
        </Pressable>
      ))}
    </View>
  );
}

export function Empty({ title, body, action }: { title: string; body: string; action?: React.ReactNode }) {
  return (
    <View style={{ flex: 1, justifyContent: "center", alignItems: "center", paddingHorizontal: 24 }} testID="empty">
      <Text style={[T.title, { marginBottom: 10, textAlign: "center" }]}>{title}</Text>
      <Text style={[T.small, { textAlign: "center" }]}>{body}</Text>
      {action ? <View style={{ alignSelf: "stretch", marginTop: 40 }}>{action}</View> : null}
    </View>
  );
}

/** 빨강 ! 안내 줄 (오류·경고) */
export function Warn({ text, style }: { text: string; style?: StyleProp<ViewStyle> }) {
  return (
    <View style={[{ flexDirection: "row", gap: 8, alignItems: "flex-start" }, style]}>
      <View style={s.warnIcon}><Text style={{ color: C.danger, fontFamily: F.bold, fontSize: 11, lineHeight: 14 }}>!</Text></View>
      <Text style={[T.small, { color: C.danger, flex: 1 }]}>{text}</Text>
    </View>
  );
}

export function Spinner({ color = C.olive, size = "small" as "small" | "large" }) { return <ActivityIndicator color={color} size={size} />; }

/** 바텀시트 (손잡이 + 흰 판) */
export function Sheet({ visible, onClose, children, testID, dismissable = true }: { visible: boolean; onClose?: () => void; children: React.ReactNode; testID?: string; dismissable?: boolean }) {
  const ins = useSafeAreaInsets();
  const [y] = useState(() => new Animated.Value(400));
  useEffect(() => { if (visible) { y.setValue(400); Animated.timing(y, { toValue: 0, duration: 220, useNativeDriver: true }).start(); } }, [visible, y]);
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={() => { if (dismissable && onClose) onClose(); }} statusBarTranslucent>
      <Pressable style={s.dim} onPress={() => dismissable && onClose && onClose()} />
      <Animated.View testID={testID} style={[s.sheet, { paddingBottom: Math.max(ins.bottom, 16), transform: [{ translateY: y }] }]}>
        <View style={s.grip} />
        {children}
      </Animated.View>
    </Modal>
  );
}

/** 가운데 모달 (기존 '작업을 종료할까요?' 형식: 왼쪽 outline, 오른쪽 dark) */
export function Dialog({ visible, title, body, cancel, confirm, onCancel, onConfirm }:
  { visible: boolean; title: string; body?: string; cancel: string; confirm: string; onCancel: () => void; onConfirm: () => void }) {
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onCancel} statusBarTranslucent>
      <View style={[s.dim, { justifyContent: "center", padding: 24 }]}>
        <View style={s.dialog} testID="dialog">
          <Text style={[T.h2, { marginBottom: 14 }]}>{title}</Text>
          {body ? <Text style={[T.body, { color: C.muted, marginBottom: 36 }]}>{body}</Text> : null}
          <View style={{ flexDirection: "row", gap: 12 }}>
            <Btn kind="outline" title={cancel} onPress={onCancel} style={{ flex: 1 }} testID="dialog-cancel" />
            <Btn title={confirm} onPress={onConfirm} style={{ flex: 1 }} testID="dialog-confirm" />
          </View>
        </View>
      </View>
    </Modal>
  );
}

/** 토스트 (Figma '✓ 수정 내용을 임시 저장했어요.' 형식: 아래쪽 차콜 알약) */
const ToastCtx = createContext<(msg: string, ms?: number) => void>(() => {});
export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [msg, setMsg] = useState<string | null>(null);
  const [op] = useState(() => new Animated.Value(0));
  const t = useRef<any>(null);
  const ins = useSafeAreaInsets();
  const show = useCallback((m: string, ms = 2600) => {
    setMsg(m); clearTimeout(t.current);
    Animated.timing(op, { toValue: 1, duration: 160, useNativeDriver: true }).start();
    t.current = setTimeout(() => Animated.timing(op, { toValue: 0, duration: 200, useNativeDriver: true }).start(() => setMsg(null)), ms);
  }, [op]);
  return (
    <ToastCtx.Provider value={show}>
      {children}
      {msg ? (
        <Animated.View pointerEvents="none" style={[s.toast, { opacity: op, bottom: Math.max(ins.bottom, 16) + 90 }]} testID="toast">
          <Text style={{ color: C.limeText, fontFamily: F.medium, fontSize: 14, textAlign: "center" }}>{msg}</Text>
        </Animated.View>
      ) : null}
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);

export function Body({ children, style, pad = true }: { children: React.ReactNode; style?: StyleProp<ViewStyle>; pad?: boolean }) {
  return <ScrollView style={{ flex: 1 }} contentContainerStyle={[pad && { paddingHorizontal: 20, paddingBottom: 24 }, style]} keyboardShouldPersistTaps="handled">{children}</ScrollView>;
}

export function Foot({ children, style }: { children: React.ReactNode; style?: StyleProp<ViewStyle> }) {
  const ins = useSafeAreaInsets();
  return <View style={[{ paddingHorizontal: 20, paddingTop: 10, paddingBottom: Math.max(ins.bottom, 14), gap: 10 }, style]}>{children}</View>;
}

/** 단계 번호 원 (01) */
export function StepNo({ n }: { n: number }) {
  return <View style={s.stepNo}><Text style={{ color: C.limeText, fontFamily: F.bold, fontSize: 12 }}>{String(n).padStart(2, "0")}</Text></View>;
}

/** 진행 막대 (얇은 올리브 막대) */
export function Bar({ value, track = C.limeSoft, fill = C.olive, height = 4 }: { value: number; track?: string; fill?: string; height?: number }) {
  return <View style={{ height, borderRadius: height, backgroundColor: track, overflow: "hidden" }}><View style={{ height, width: `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%`, backgroundColor: fill }} /></View>;
}

export const s = StyleSheet.create({
  header: { flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 20, height: 56 },
  headerBtn: { width: 28, alignItems: "flex-start" },
  btn: { minHeight: 54, borderRadius: R.button, alignItems: "center", justifyContent: "center", flexDirection: "row", paddingHorizontal: 18, borderWidth: 1.2 },
  chip: { borderRadius: R.chip, paddingHorizontal: 12, paddingVertical: 5, alignSelf: "flex-start", alignItems: "center" },
  banner: { backgroundColor: C.limeSoft, borderRadius: 16, paddingVertical: 6, alignItems: "center", marginHorizontal: 20 },
  card: { backgroundColor: C.card, borderRadius: R.card, borderWidth: 1, borderColor: C.line, padding: 16 },
  tabs: { flexDirection: "row", borderTopWidth: 1, borderColor: C.line, backgroundColor: C.bg, paddingTop: 14 },
  tab: { flex: 1, alignItems: "center" },
  tabBar: { height: 3, width: 72, marginTop: 10, borderRadius: 2 },
  dim: { position: "absolute", left: 0, right: 0, top: 0, bottom: 0, backgroundColor: C.overlay },
  sheet: { position: "absolute", left: 0, right: 0, bottom: 0, backgroundColor: C.card, borderTopLeftRadius: R.sheet, borderTopRightRadius: R.sheet, paddingHorizontal: 20, paddingTop: 10, maxHeight: "92%" },
  grip: { width: 40, height: 4, borderRadius: 2, backgroundColor: C.waitChip, alignSelf: "center", marginBottom: 14 },
  dialog: { backgroundColor: C.card, borderRadius: 18, padding: 20 },
  toast: { position: "absolute", left: 20, right: 20, backgroundColor: C.charcoal, borderRadius: 26, paddingVertical: 14, paddingHorizontal: 16 },
  warnIcon: { width: 16, height: 16, borderRadius: 8, borderWidth: 1.4, borderColor: C.danger, alignItems: "center", justifyContent: "center", marginTop: 2 },
  stepNo: { width: 28, height: 28, borderRadius: 14, backgroundColor: C.charcoal, alignItems: "center", justifyContent: "center" },
});
