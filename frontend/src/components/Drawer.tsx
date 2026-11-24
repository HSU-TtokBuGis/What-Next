import { ReactNode, useEffect, useRef, useState } from 'react';
import { Animated, Easing, Modal, Pressable, StyleSheet, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { colors, radius, size, space, themedStyles } from '../theme/tokens';
import { IconButton } from './Layout';
import { Txt } from './Txt';

/** 서랍 폭: 화면의 85%, 최대 320 (오른쪽에 뒤 화면이 조금 보여 눌러서 닫을 수 있게) */
const MAX_WIDTH = 320;

/**
 * 왼쪽 서랍 (햄버거 메뉴): 딤은 페이드, 서랍은 왼쪽에서 오른쪽으로 슬라이드.
 * 머리: 닫기 × (왼쪽 위) + 제목. 딤을 누르거나 안드로이드 뒤로가기로도 닫힌다.
 */
export function Drawer({
  visible,
  onClose,
  title,
  children,
}: {
  visible: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
}) {
  const insets = useSafeAreaInsets();
  const { width: screenWidth } = useWindowDimensions();
  const width = Math.min(MAX_WIDTH, Math.round(screenWidth * 0.85));

  // 바텀 시트와 같은 방식: Modal 자체 애니메이션은 끄고, 닫힘 애니메이션이 끝난 뒤에 Modal을 내린다
  const [mounted, setMounted] = useState(visible);
  const dim = useRef(new Animated.Value(0)).current; // 0 투명 → 1 딤
  const slide = useRef(new Animated.Value(1)).current; // 1 화면 왼쪽 밖 → 0 제자리

  useEffect(() => {
    if (visible) {
      setMounted(true);
      Animated.parallel([
        Animated.timing(dim, { toValue: 1, duration: 240, easing: Easing.out(Easing.quad), useNativeDriver: true }),
        Animated.timing(slide, { toValue: 0, duration: 260, easing: Easing.out(Easing.cubic), useNativeDriver: true }),
      ]).start();
    } else {
      Animated.parallel([
        Animated.timing(dim, { toValue: 0, duration: 200, easing: Easing.in(Easing.quad), useNativeDriver: true }),
        Animated.timing(slide, { toValue: 1, duration: 220, easing: Easing.in(Easing.cubic), useNativeDriver: true }),
      ]).start(({ finished }) => {
        if (finished) setMounted(false);
      });
    }
  }, [visible, dim, slide]);

  const translateX = slide.interpolate({ inputRange: [0, 1], outputRange: [0, -width] });

  return (
    <Modal visible={mounted} transparent animationType="none" onRequestClose={onClose} statusBarTranslucent>
      <View style={styles.root}>
        <Animated.View style={[styles.scrim, { opacity: dim }]}>
          <Pressable style={styles.fill} onPress={onClose} accessibilityLabel="메뉴 닫기" />
        </Animated.View>
        <Animated.View
          accessibilityViewIsModal
          style={[
            styles.panel,
            { width, paddingTop: insets.top, paddingBottom: Math.max(insets.bottom, space.lg), transform: [{ translateX }] },
          ]}
        >
          {/* 머리 H56: 닫기 × (왼쪽 위, 앱 바와 같은 자리) + 제목 */}
          <View style={styles.header}>
            <IconButton icon="x" label="메뉴 닫기" onPress={onClose} />
            <Txt variant="heading" style={styles.title} numberOfLines={1}>
              {title}
            </Txt>
          </View>
          <View style={styles.body}>{children}</View>
        </Animated.View>
      </View>
    </Modal>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    root: { flex: 1 },
    scrim: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, backgroundColor: colors.overlay },
    fill: { flex: 1 },
    // 서랍: 바탕 surface · 오른쪽 모서리만 둥글게 · 1px 구분선 (그림자 없음)
    panel: {
      position: 'absolute',
      top: 0,
      bottom: 0,
      left: 0,
      backgroundColor: colors.surface,
      borderTopRightRadius: radius.sheet,
      borderBottomRightRadius: radius.sheet,
      borderRightWidth: 1,
      borderRightColor: colors.line,
    },
    header: { height: size.appBar, flexDirection: 'row', alignItems: 'center', paddingHorizontal: space.xs },
    title: { flex: 1, marginLeft: space.xs },
    body: { flex: 1, paddingHorizontal: space.screen, paddingTop: space.sm, gap: space.md },
  }),
);
