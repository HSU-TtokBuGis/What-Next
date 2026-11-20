import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Keyboard, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, TextInput, View, ViewStyle } from 'react-native';
import type { ScrollViewInstance } from 'react-native';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import { router } from 'expo-router';
import { colors, iconSize, radius, size, space, themedStyles } from '../theme/tokens';
import { Icon, IconName } from './Icon';
import { Txt } from './Txt';

type ScreenProps = {
  children: ReactNode;
  /** 하단 고정 행동 영역 (본문 스크롤과 분리) */
  footer?: ReactNode;
  header?: ReactNode;
  scroll?: boolean;
  dark?: boolean;
  padded?: boolean;
  contentStyle?: ViewStyle;
  /** 하단 탭이 있는 화면이면 아래쪽 안전 영역은 탭바가 처리한다 */
  withTabBar?: boolean;
  /** Figma "화면 섹션 · 간격 32" */
  gap?: number;
  /** 로그인처럼 하단 고정 영역 모양이 다른 화면 */
  footerStyle?: ViewStyle;
};

/**
 * 키보드가 올라왔을 때 입력창이 가려지지 않게 하는 연결 고리.
 * TextField가 포커스를 받으면 자기를 감싼 Screen에 알리고, Screen은 그 입력창이 키보드·하단 버튼 위에 보이도록 스크롤한다.
 * 바텀시트(Sheet) 안의 입력창은 시트가 따로 처리하므로 null로 끊는다.
 */
type KeyboardScope = { focus: () => void; blur: () => void };
export const KeyboardScopeContext = createContext<KeyboardScope | null>(null);
export const useKeyboardScope = () => useContext(KeyboardScopeContext);

/**
 * Figma 화면 골격(360×800 기준)
 * 상태 표시줄 → 화면 헤더 H56 → 본문 시작(헤더 아래 32) · 좌우 20 · 섹션 간격 32
 * 하단 버튼: 버튼 사이 8 · 화면 아래 24 이상(홈 인디케이터 + 8)
 *
 * 키보드: iOS는 화면 전체를 키보드 높이만큼 올리고(padding), Android는 시스템이 화면 크기를 줄인다(Expo 권장 방식).
 * 그 위에서 포커스된 입력창이 하단 버튼 위로 보이도록 스크롤하고, 키보드가 떠 있는 동안 하단 여백(홈 인디케이터)은 줄인다.
 */
export function Screen({
  children,
  footer,
  header,
  scroll = true,
  dark,
  padded = true,
  contentStyle,
  withTabBar,
  gap = space.xl,
  footerStyle,
}: ScreenProps) {
  const insets = useSafeAreaInsets();
  const bg = dark ? colors.camera : colors.background;
  const [keyboard, setKeyboard] = useState(false);
  const scrollRef = useRef<ScrollViewInstance>(null);
  const offsetY = useRef(0);
  const footerH = useRef(0);
  const focused = useRef(false);

  // 포커스된 입력창의 아래 끝이 '키보드 위 · 하단 버튼 위 16' 보다 아래면 그만큼 스크롤
  const reveal = useCallback(() => {
    const input = TextInput.State.currentlyFocusedInput();
    const kb = Keyboard.metrics();
    if (!focused.current || !input || !kb || !scrollRef.current) return;
    input.measureInWindow((_x, y, _w, h) => {
      const visibleBottom = kb.screenY - footerH.current - space.md;
      const delta = y + h - visibleBottom;
      if (delta > 0) scrollRef.current?.scrollTo({ y: offsetY.current + delta, animated: true });
    });
  }, []);

  useEffect(() => {
    const show = Keyboard.addListener(Platform.OS === 'ios' ? 'keyboardWillShow' : 'keyboardDidShow', () => setKeyboard(true));
    const hide = Keyboard.addListener(Platform.OS === 'ios' ? 'keyboardWillHide' : 'keyboardDidHide', () => setKeyboard(false));
    // 화면이 키보드만큼 줄어든 뒤(레이아웃 반영 후)에 위치를 잰다
    const shown = Keyboard.addListener('keyboardDidShow', () => setTimeout(reveal, 60));
    return () => {
      show.remove();
      hide.remove();
      shown.remove();
    };
  }, [reveal]);

  const scope = useMemo<KeyboardScope>(
    () => ({
      focus: () => {
        focused.current = true;
        // 키보드가 이미 떠 있는 상태에서 다른 칸으로 옮긴 경우
        if (Keyboard.isVisible()) setTimeout(reveal, 60);
      },
      blur: () => {
        focused.current = false;
      },
    }),
    [reveal],
  );

  const bottomSafe = keyboard ? space.md : withTabBar ? space.md : Math.max(insets.bottom + space.xs, space.lg);
  const content = [styles.grow, padded && styles.padded, { gap }, !footer && padded && { paddingBottom: bottomSafe }, contentStyle];
  return (
    <KeyboardScopeContext.Provider value={scope}>
      <SafeAreaView style={[styles.flex, { backgroundColor: bg }]} edges={['top']}>
        <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
          {header}
          {scroll ? (
            <ScrollView
              ref={scrollRef}
              style={styles.flex}
              contentContainerStyle={content}
              keyboardShouldPersistTaps="handled"
              keyboardDismissMode={Platform.OS === 'ios' ? 'interactive' : 'on-drag'}
              scrollEventThrottle={16}
              onScroll={(e) => {
                offsetY.current = e.nativeEvent.contentOffset.y;
              }}
            >
              {children}
            </ScrollView>
          ) : (
            <View style={[styles.flex, ...content]}>{children}</View>
          )}
          {footer ? (
            <View
              style={[styles.footer, { paddingBottom: bottomSafe }, footerStyle]}
              onLayout={(e) => {
                footerH.current = e.nativeEvent.layout.height;
              }}
            >
              {footer}
            </View>
          ) : null}
        </KeyboardAvoidingView>
      </SafeAreaView>
    </KeyboardScopeContext.Provider>
  );
}

type AppBarProps = {
  title?: string;
  onBack?: (() => void) | false;
  right?: ReactNode;
  dark?: boolean;
  /** 전체 화면에서는 ← 대신 × */
  close?: boolean;
};

/** 화면 헤더 H56: ← 아이콘 버튼(터치 48 · 아이콘 24) · 제목 Heading 18/26 · 우측 요소 (오른쪽 20) */
export function AppBar({ title, onBack, right, dark, close }: AppBarProps) {
  const fg = dark ? colors.white : colors.graphite;
  const handleBack = onBack === false ? undefined : (onBack ?? (() => (router.canGoBack() ? router.back() : undefined)));
  return (
    <View style={styles.appBar}>
      {handleBack ? (
        <IconButton icon={close ? 'x' : 'arrow-left'} color={fg} onPress={handleBack} label={close ? '닫기' : '뒤로 가기'} />
      ) : (
        <View style={styles.sidePad} />
      )}
      <Txt variant="heading" color={fg} style={styles.title} numberOfLines={1}>
        {title}
      </Txt>
      <View style={styles.right}>{right}</View>
    </View>
  );
}

export type IconButtonProps = {
  icon: IconName;
  onPress?: () => void;
  label: string;
  color?: string;
  filled?: boolean;
  /** Design System Icon Button 원형 56 (기본은 앱 바용 48) */
  large?: boolean;
  size?: number;
  disabled?: boolean;
};

/**
 * 아이콘 전용 버튼 (Design System): 정사각형 터치 영역 + 원형 · 아이콘 24 · 접근성 이름 필수.
 * 앱 바·입력칸 안에서는 48, 화면 위에 단독으로 놓일 때는 large(56).
 */
export function IconButton({
  icon,
  onPress,
  label,
  color = colors.graphite,
  filled,
  large,
  size: glyph = iconSize.md,
  disabled,
}: IconButtonProps) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      hitSlop={space.xxs}
      style={({ pressed }) => [
        styles.iconBtn,
        large && styles.iconBtnLarge,
        filled && { backgroundColor: colors.gray800 },
        pressed && { backgroundColor: filled ? colors.inkSoft : colors.pressedOverlay },
      ]}
    >
      <Icon name={icon} size={glyph} color={disabled ? colors.gray400 : color} />
    </Pressable>
  );
}

export function Card({ children, style, onPress }: { children: ReactNode; style?: ViewStyle; onPress?: () => void }) {
  if (onPress) {
    return (
      <Pressable onPress={onPress} style={({ pressed }) => [styles.card, pressed && { backgroundColor: colors.lime50 }, style]}>
        {children}
      </Pressable>
    );
  }
  return <View style={[styles.card, style]}>{children}</View>;
}

/**
 * 선택 카드 (역할 · 장비 고르기): 표준 카드 + 오른쪽 라디오 24.
 * 선택되면 테두리 graphite · 바탕 lime100 · 체크 — 색만이 아니라 체크 표시로도 상태를 보여 준다.
 */
export function SelectCard({
  title,
  description,
  selected,
  onPress,
}: {
  title: string;
  description?: string;
  selected: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      accessibilityRole="radio"
      accessibilityState={{ selected }}
      accessibilityLabel={title}
      onPress={onPress}
      style={[styles.select, selected && styles.selectOn]}
    >
      <View style={styles.selectText}>
        <Txt variant="bodyStrong">{title}</Txt>
        {description ? (
          <Txt variant="bodyS" color={colors.textSecondary}>
            {description}
          </Txt>
        ) : null}
      </View>
      <View style={[styles.radio, selected && styles.radioOn]}>
        {selected ? <Icon name="check" size={iconSize.inline} color={colors.onGraphite} /> : null}
      </View>
    </Pressable>
  );
}

export function ProgressBar({ value, dark, height = 6 }: { value: number; dark?: boolean; height?: number }) {
  const pct = Math.max(0, Math.min(100, value));
  return (
    <View
      accessibilityRole="progressbar"
      accessibilityValue={{ min: 0, max: 100, now: Math.round(pct) }}
      style={[styles.track, { height, backgroundColor: dark ? colors.inkSoft : colors.lime100 }]}
    >
      <View style={[styles.fill, { width: `${pct}%`, backgroundColor: dark ? colors.lime : colors.lime600 }]} />
    </View>
  );
}

/** 같은 종류를 나눠 보는 상단 탭 (보관함: 북마크 / 질문·답변) — Figma H48 · Body-Strong · 선택 밑줄 lime200 4 */
export function SegmentedTabs<T extends string>({
  items,
  value,
  onChange,
}: {
  items: { key: T; label: string }[];
  value: T;
  onChange: (key: T) => void;
}) {
  return (
    <View style={styles.segment}>
      <View style={styles.segmentLine} />
      {items.map((it) => {
        const active = it.key === value;
        return (
          <Pressable
            key={it.key}
            accessibilityRole="tab"
            accessibilityState={{ selected: active }}
            onPress={() => onChange(it.key)}
            style={styles.segmentItem}
          >
            <Txt variant="bodyStrong" color={active ? colors.graphite : colors.textSecondary} center>
              {it.label}
            </Txt>
            <View style={[styles.segmentBar, active && styles.segmentActive]} />
          </Pressable>
        );
      })}
    </View>
  );
}

export function Divider() {
  return <View style={styles.divider} />;
}

const styles = themedStyles(() =>
  StyleSheet.create({
    flex: { flex: 1 },
    grow: { flexGrow: 1 },
    padded: { paddingHorizontal: space.screen, paddingTop: space.xl },
    footer: { paddingHorizontal: space.screen, paddingTop: space.md, gap: space.xs },
    appBar: { height: size.appBar, flexDirection: 'row', alignItems: 'center', paddingLeft: space.xs },
    sidePad: { width: 4 },
    title: { flex: 1, marginLeft: space.xs },
    right: { flexDirection: 'row', alignItems: 'center', paddingRight: space.screen, paddingLeft: space.xs },
    iconBtn: {
      width: size.touch,
      height: size.touch,
      borderRadius: size.touch / 2,
      alignItems: 'center',
      justifyContent: 'center',
    },
    iconBtnLarge: { width: size.iconButton, height: size.iconButton, borderRadius: size.iconButton / 2 },
    card: {
      backgroundColor: colors.surface,
      borderRadius: radius.card,
      borderWidth: 1,
      borderColor: colors.line,
      padding: space.md,
      gap: space.xs,
    },
    select: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: space.sm,
      padding: space.md,
      borderRadius: radius.card,
      borderWidth: 1,
      borderColor: colors.line,
      backgroundColor: colors.surface,
    },
    selectOn: { borderColor: colors.graphite, backgroundColor: colors.lime100 },
    selectText: { flex: 1, gap: space.xxs },
    radio: {
      width: 24,
      height: 24,
      borderRadius: 12,
      borderWidth: 1,
      borderColor: colors.line,
      backgroundColor: colors.surface,
      alignItems: 'center',
      justifyContent: 'center',
    },
    radioOn: { borderColor: colors.graphite, backgroundColor: colors.graphite },
    track: { width: '100%', borderRadius: radius.pill, overflow: 'hidden' },
    fill: { height: '100%', borderRadius: radius.pill },
    segment: { flexDirection: 'row', height: 48, marginHorizontal: space.screen },
    segmentLine: { position: 'absolute', left: 0, right: 0, top: 46, height: 1, backgroundColor: colors.line },
    segmentItem: { flex: 1, paddingTop: space.xs, alignItems: 'stretch' },
    segmentBar: { position: 'absolute', left: 0, right: 0, top: 44, height: 4, backgroundColor: 'transparent' },
    segmentActive: { backgroundColor: colors.lime200 },
    divider: { height: 1, backgroundColor: colors.line },
  }),
);
