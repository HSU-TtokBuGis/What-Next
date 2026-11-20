import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { colors, fonts, space, themedStyles } from '../theme/tokens';
import { Txt } from './Txt';

/**
 * expo-router(SDK 58) Tabs의 tabBar props.
 * 이전 버전의 `navigation` 대신 `emitter`와 `navigateToTab`을 넘겨준다.
 */
type TabBarProps = {
  state: { index: number; routes: { key: string; name: string; params?: object }[] };
  descriptors: Record<string, { options: { title?: string; href?: unknown; tabBarLabel?: unknown; tabBarBadge?: number | string } }>;
  emitter: { emit: (e: { type: string; target?: string; canPreventDefault?: boolean }) => { defaultPrevented?: boolean } };
  navigateToTab: (routeKey: string) => void;
  insets?: { bottom: number };
};

/** 하단 탭: 구분선 1 · 라벨 Caption 12/16 (위 16) · 선택 밑줄 형광 라임 72×4 (라벨 아래 8) */
export function TabBar({ state, descriptors, emitter, navigateToTab }: TabBarProps) {
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.bar, { paddingBottom: Math.max(insets.bottom + space.xs, space.lg) }]}>
      {state.routes.map((route, index) => {
        const options = descriptors[route.key]?.options ?? {};
        if (options.href === null) return null;
        const label = typeof options.title === 'string' ? options.title : route.name;
        const focused = state.index === index;
        const badge = options.tabBarBadge;
        const badgeText = typeof badge === 'number' ? (badge > 99 ? '99+' : String(badge)) : badge;
        const badgeLabel = typeof badge === 'number' ? `, 새 항목 ${badge}개` : '';
        return (
          <Pressable
            key={route.key}
            accessibilityRole="tab"
            accessibilityState={{ selected: focused }}
            accessibilityLabel={`${label}${badgeLabel}`}
            style={styles.item}
            onPress={() => {
              const event = emitter.emit({ type: 'tabPress', target: route.key, canPreventDefault: true });
              if (!focused && !event?.defaultPrevented) navigateToTab(route.key);
            }}
          >
            {/* 선택 상태는 색만이 아니라 굵은 글씨 + 밑줄로 (UI 설계 6 접근성) */}
            <View style={styles.labelRow}>
              <Txt variant="caption" color={focused ? colors.graphite : colors.textSecondary} style={focused ? styles.labelOn : undefined}>
                {label}
              </Txt>
              {/* 숫자 배지: 새 요청·답변 수 (색만이 아니라 숫자로) */}
              {badgeText ? (
                <View style={styles.badge}>
                  <Txt variant="caption" color={colors.onError} style={styles.badgeText}>
                    {badgeText}
                  </Txt>
                </View>
              ) : null}
            </View>
            <View style={[styles.indicator, focused && styles.indicatorOn]} />
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    bar: {
      flexDirection: 'row',
      backgroundColor: colors.background,
      borderTopWidth: 1,
      borderTopColor: colors.line,
      paddingTop: space.md,
    },
    item: { flex: 1, alignItems: 'center', gap: space.xs },
    indicator: { width: 72, height: 4, borderRadius: 999, backgroundColor: 'transparent' },
    indicatorOn: { backgroundColor: colors.lime },
    labelOn: { fontFamily: fonts.bold },
    labelRow: { flexDirection: 'row', alignItems: 'center', gap: space.xxs },
    badge: {
      minWidth: 18,
      height: 18,
      paddingHorizontal: 5,
      borderRadius: 9,
      backgroundColor: colors.error,
      alignItems: 'center',
      justifyContent: 'center',
    },
    badgeText: { fontSize: 11, lineHeight: 14, fontFamily: fonts.bold },
  }),
);
