import { ReactNode, useEffect, useRef, useState } from 'react';
import {
  AccessibilityInfo,
  ActivityIndicator,
  Animated,
  Easing,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  StyleSheet,
  useWindowDimensions,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { isNetworkError } from '../api/errors';
import { colors, iconSize, radius, space, themedStyles, type } from '../theme/tokens';
import { Icon, IconName } from './Icon';
import { Button } from './Button';
import { KeyboardScopeContext } from './Layout';
import { Txt } from './Txt';

/** 웹에는 네이티브 애니메이션 드라이버가 없다 (경고 방지) */
const NATIVE_DRIVER = Platform.OS !== 'web';

/**
 * 빈 화면 (Figma S-10/S-17/S-22/S-27/S-29 Empty): 제목 Heading · 설명 Body-S graphite600 · 간격 12.
 * 안내 묶음은 목록 영역 위에서 offset 만큼 내려오고, 대표 행동 버튼은 영역 맨 아래에 붙는다.
 */
export function EmptyState({
  title,
  description,
  action,
  offset = 208,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  offset?: number;
}) {
  return (
    <View style={[styles.empty, { paddingTop: offset }]}>
      <View style={styles.emptyText}>
        <Txt variant="heading" center>
          {title}
        </Txt>
        {description ? (
          <Txt variant="bodyS" color={colors.gray700} center>
            {description}
          </Txt>
        ) : null}
      </View>
      {action ? <View style={styles.emptyAction}>{action}</View> : null}
    </View>
  );
}

export function Loading({ label, dark }: { label?: string; dark?: boolean }) {
  return (
    <View style={styles.loading}>
      <ActivityIndicator color={dark ? colors.lime : colors.graphite} />
      {label ? (
        <Txt variant="bodyS" color={dark ? colors.gray300 : colors.gray700} center>
          {label}
        </Txt>
      ) : null}
    </View>
  );
}

/** 앱 시작 화면의 점 세 개 로딩 */
/**
 * 로딩 점 3개 (Figma 앱 시작 · 준비 중): 점이 왼쪽부터 차례로 커지고 진해졌다 돌아오는 물결 (한 바퀴 약 1.2초).
 * 휴대폰의 '동작 줄이기'가 켜져 있으면 움직이지 않고 Figma 그대로 진하기만 다른 점 3개를 보여 준다.
 */
export function LoadingDots() {
  const dots = useRef([0, 1, 2].map(() => new Animated.Value(0))).current;
  const [reduceMotion, setReduceMotion] = useState(false);

  useEffect(() => {
    let alive = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((on) => {
        if (alive) setReduceMotion(on);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (reduceMotion) return;
    const step = (v: Animated.Value) =>
      Animated.sequence([
        Animated.timing(v, { toValue: 1, duration: 300, easing: Easing.out(Easing.quad), useNativeDriver: NATIVE_DRIVER }),
        Animated.timing(v, { toValue: 0, duration: 300, easing: Easing.in(Easing.quad), useNativeDriver: NATIVE_DRIVER }),
      ]);
    // 0.16초 간격으로 차례로 → 마지막 점이 끝나면 잠깐 쉬었다가 다시
    const loop = Animated.loop(Animated.sequence([Animated.stagger(160, dots.map(step)), Animated.delay(280)]));
    loop.start();
    return () => loop.stop();
  }, [dots, reduceMotion]);

  if (reduceMotion) {
    return (
      <View style={styles.dots} accessibilityLabel="불러오는 중">
        {[colors.lime200, colors.lime100, colors.lime50].map((c) => (
          <View key={c} style={[styles.dot, { backgroundColor: c }]} />
        ))}
      </View>
    );
  }

  return (
    <View style={styles.dots} accessibilityLabel="불러오는 중" accessibilityRole="progressbar">
      {dots.map((v, i) => (
        <Animated.View
          key={i}
          style={[
            styles.dot,
            {
              backgroundColor: colors.brandV,
              opacity: v.interpolate({ inputRange: [0, 1], outputRange: [0.3, 1] }),
              transform: [
                { translateY: v.interpolate({ inputRange: [0, 1], outputRange: [0, -4] }) },
                { scale: v.interpolate({ inputRange: [0, 1], outputRange: [1, 1.25] }) },
              ],
            },
          ]}
        />
      ))}
    </View>
  );
}

type ErrorProps = {
  title: string;
  description?: string;
  primary?: { label: string; onPress: () => void };
  secondary?: { label: string; onPress: () => void };
  icon?: IconName;
  dark?: boolean;
};

/**
 * 오류 패턴 A · 전체 차단 (Figma 업로드 실패): 경고 48 · Title 22/30 · 설명 Body-S text/secondary · 간격 16
 * 하단 고정 동작: 버튼 사이 8
 */
export function FullBlockError({ title, description, primary, secondary, icon = 'alert-circle', dark }: ErrorProps) {
  return (
    <View style={styles.block}>
      <View style={styles.blockBody}>
        <Icon name={icon} size={iconSize.hero} color={colors.error} />
        <Txt variant="title" color={dark ? colors.white : colors.graphite} center>
          {title}
        </Txt>
        {description ? (
          <Txt variant="bodyS" color={dark ? colors.gray300 : colors.textSecondary} center>
            {description}
          </Txt>
        ) : null}
      </View>
      <View style={styles.blockActions}>
        {primary ? <Button label={primary.label} onPress={primary.onPress} type={dark ? 'lime' : 'primary'} /> : null}
        {secondary ? <Button label={secondary.label} onPress={secondary.onPress} type="secondary" /> : null}
      </View>
    </View>
  );
}

/**
 * 화면 데이터를 불러오지 못했을 때 (오류 패턴 A): 네트워크 문제면 연결 안내, 그 밖에는 '…을 불러오지 못했어요' + [다시 시도]
 */
export function LoadFailed({
  error,
  title,
  description = '연결을 확인하고 다시 시도해 주세요.',
  onRetry,
  secondary,
}: {
  error: unknown;
  title: string;
  description?: string;
  onRetry: () => void;
  secondary?: ErrorProps['secondary'];
}) {
  const offline = isNetworkError(error);
  return (
    <FullBlockError
      icon={offline ? 'wifi-off' : 'alert-circle'}
      title={offline ? '네트워크 연결이 필요합니다' : title}
      description={description}
      primary={{ label: '다시 시도', onPress: onRetry }}
      secondary={secondary}
    />
  );
}

/**
 * 오류 패턴 B · 인라인 카드 (Figma 갤러리 접근 제한 안내):
 * 표준 카드(흰 바탕 · line 1px · 모서리 12 · 안쪽 16 · 간격 8) + 경고 20 · 제목 + 설명 Caption
 */
export function InlineBanner({
  title,
  description,
  tone = 'error',
  icon,
  action,
}: {
  title: string;
  description?: string;
  tone?: 'error' | 'info' | 'offline';
  icon?: IconName;
  action?: ReactNode;
}) {
  const iconName = icon ?? (tone === 'offline' ? 'wifi-off' : tone === 'info' ? 'info' : 'alert-circle');
  const iconColor = tone === 'info' ? colors.success : colors.error;
  const titleVariant = tone === 'error' ? 'heading' : 'bodyStrong';
  return (
    <View style={[styles.banner, tone === 'info' && { backgroundColor: colors.lime50 }]}>
      {/* 아이콘 20을 제목 첫 줄 높이 안에 가운데로 → 제목이 두 줄이어도 첫 줄에 맞는다 */}
      <View style={styles.bannerRow}>
        <View style={[styles.bannerIcon, { height: type[titleVariant].lineHeight }]}>
          <Icon name={iconName} size={iconSize.sm} color={iconColor} />
        </View>
        <Txt variant={titleVariant} style={{ flex: 1 }}>
          {title}
        </Txt>
      </View>
      {description ? <Txt variant="caption">{description}</Txt> : null}
      {action ? <View style={styles.bannerAction}>{action}</View> : null}
    </View>
  );
}

/** 바텀 시트 (오류 패턴 C · 카메라 위 시트, 질문 시트, 결과 시트 공용) — 딤은 페이드, 시트는 아래에서 슬라이드 */
export function Sheet({
  visible,
  onClose,
  children,
  dismissable = true,
  scrim = colors.overlay,
  handleWidth = 32,
  topPadding = space.md,
  bottomPadding = space.xl,
  gap = space.sm,
  topBanner,
}: {
  visible: boolean;
  onClose?: () => void;
  children: ReactNode;
  dismissable?: boolean;
  /** 레슨 위 질문 시트는 45% 딤 */
  scrim?: string;
  handleWidth?: number;
  topPadding?: number;
  /** 아래 여백(홈 인디케이터 포함) */
  bottomPadding?: number;
  gap?: number;
  /** Figma 질문 시트: 딤 위 상단 알림 카드 (lime100 · H52 · Caption lime800) */
  topBanner?: string;
}) {
  const insets = useSafeAreaInsets();
  const { height } = useWindowDimensions();

  // 딤은 제자리에서 서서히 어두워지고(페이드), 시트만 아래에서 올라온다.
  // Modal 자체 애니메이션은 끄고(none), 닫힘 애니메이션이 끝난 뒤에 Modal을 내린다.
  const [mounted, setMounted] = useState(visible);
  const dim = useRef(new Animated.Value(0)).current; // 0 투명 → 1 딤
  const slide = useRef(new Animated.Value(1)).current; // 1 화면 아래 → 0 제자리

  useEffect(() => {
    if (visible) {
      setMounted(true);
      Animated.parallel([
        Animated.timing(dim, { toValue: 1, duration: 240, easing: Easing.out(Easing.quad), useNativeDriver: true }),
        Animated.timing(slide, { toValue: 0, duration: 280, easing: Easing.out(Easing.cubic), useNativeDriver: true }),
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

  const translateY = slide.interpolate({ inputRange: [0, 1], outputRange: [0, height] });

  return (
    <Modal visible={mounted} transparent animationType="none" onRequestClose={dismissable ? onClose : undefined} statusBarTranslucent>
      <KeyboardAvoidingView style={styles.sheetRoot} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <Animated.View style={[styles.scrim, { backgroundColor: scrim, opacity: dim }]}>
          <Pressable style={styles.fill} onPress={dismissable ? onClose : undefined} accessibilityLabel="시트 닫기" />
        </Animated.View>
        {topBanner ? (
          <Animated.View style={[styles.topBanner, { top: insets.top + space.md, opacity: dim }]} pointerEvents="none">
            <Txt variant="caption" color={colors.lime800} numberOfLines={1}>
              {topBanner}
            </Txt>
          </Animated.View>
        ) : null}
        <Animated.View
          style={[
            styles.sheet,
            { paddingTop: topPadding, paddingBottom: Math.max(insets.bottom + space.xs, bottomPadding), gap, transform: [{ translateY }] },
          ]}
        >
          <View style={[styles.handle, { width: handleWidth }]} />
          {/* 시트 안의 입력창은 시트(KeyboardAvoidingView)가 키보드 위로 올린다 → 뒤 화면은 스크롤하지 않음 */}
          <KeyboardScopeContext.Provider value={null}>{children}</KeyboardScopeContext.Provider>
        </Animated.View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

/** 확인 다이얼로그: 다이얼로그만 닫히고 뒤 화면은 그대로 */
export function ConfirmDialog({
  visible,
  title,
  description,
  confirmLabel,
  cancelLabel = '취소',
  onConfirm,
  onCancel,
  destructive,
}: {
  visible: boolean;
  title: string;
  description?: string;
  confirmLabel: string;
  cancelLabel?: string;
  onConfirm: () => void;
  onCancel: () => void;
  /** 되돌릴 수 없는 동작이면 안전한 [취소]를 채운 버튼으로, 위험한 동작을 외곽선으로 */
  destructive?: boolean;
}) {
  const stacked = Math.max(confirmLabel.replace(/\s/g, '').length, cancelLabel.replace(/\s/g, '').length) > 5;
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onCancel} statusBarTranslucent>
      <View style={styles.dialogRoot}>
        <View style={styles.dialog}>
          <Txt variant="heading">{title}</Txt>
          {description ? (
            <Txt variant="bodyS" color={colors.gray700}>
              {description}
            </Txt>
          ) : null}
          {/* 버튼 글자가 반 폭에 다 들어가지 않으면(공백 빼고 5자 넘음) 한 줄씩 세로로 쌓는다 — 글자가 깨지지 않게.
              되돌릴 수 없는 동작이면 안전한 [취소]를 채운 버튼, 위험한 동작을 외곽선 버튼으로 (UI 설계 5) */}
          <View style={[styles.dialogActions, stacked && styles.dialogActionsStacked]}>
            {destructive ? (
              <>
                {stacked ? null : <Button label={confirmLabel} type="secondary" onPress={onConfirm} style={styles.flex} />}
                <Button label={cancelLabel} type="primary" onPress={onCancel} style={stacked ? undefined : styles.flex} />
                {stacked ? <Button label={confirmLabel} type="secondary" onPress={onConfirm} /> : null}
              </>
            ) : stacked ? (
              <>
                <Button label={confirmLabel} type="primary" onPress={onConfirm} />
                <Button label={cancelLabel} type="secondary" onPress={onCancel} />
              </>
            ) : (
              <>
                <Button label={cancelLabel} type="secondary" onPress={onCancel} style={styles.flex} />
                <Button label={confirmLabel} type="primary" onPress={onConfirm} style={styles.flex} />
              </>
            )}
          </View>
        </View>
      </View>
    </Modal>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    flex: { flex: 1 },
    empty: { flex: 1 },
    emptyText: { gap: space.sm },
    emptyAction: { marginTop: 'auto', paddingTop: space.xl },
    loading: { flex: 1, minHeight: 200, alignItems: 'center', justifyContent: 'center', gap: space.sm },
    block: { flex: 1, justifyContent: 'space-between', paddingVertical: space.lg, gap: space.md },
    blockBody: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: space.md },
    blockActions: { gap: space.xs },
    banner: {
      backgroundColor: colors.surface,
      borderRadius: radius.card,
      borderWidth: 1,
      borderColor: colors.line,
      padding: space.md,
      gap: space.xs,
    },
    bannerRow: { flexDirection: 'row', alignItems: 'flex-start', gap: space.xs },
    bannerIcon: { width: iconSize.sm, justifyContent: 'center' },
    bannerAction: { marginTop: space.xs },
    sheetRoot: { flex: 1, justifyContent: 'flex-end' },
    scrim: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0 },
    fill: { flex: 1 },
    // 공통 바텀시트: 흰 바탕 · 위 모서리 24 · 위 16 / 좌우 20 / 아래 32 · 간격 12 · 손잡이 32×4
    sheet: {
      backgroundColor: colors.surface,
      borderTopLeftRadius: radius.sheet,
      borderTopRightRadius: radius.sheet,
      paddingHorizontal: space.screen,
      paddingTop: space.md,
      gap: space.sm,
      maxHeight: '88%',
    },
    topBanner: {
      position: 'absolute',
      left: space.screen,
      right: space.screen,
      height: 52,
      justifyContent: 'center',
      paddingHorizontal: space.sm,
      borderRadius: radius.card,
      backgroundColor: colors.lime100,
    },
    handle: { alignSelf: 'center', width: 32, height: 4, borderRadius: 999, backgroundColor: colors.gray300 },
    // 확인 다이얼로그: 흰 바탕 · 모서리 16 · 안쪽 24 · 간격 16 · 좌우 20 · 딤 graphite 55%
    dialogRoot: { flex: 1, backgroundColor: colors.overlay, justifyContent: 'center', paddingHorizontal: space.screen },
    dialog: { backgroundColor: colors.surface, borderRadius: radius.dialog, padding: space.lg, gap: space.md },
    dialogActions: { flexDirection: 'row', gap: space.xs, marginTop: space.xs },
    dialogActionsStacked: { flexDirection: 'column' },
    dots: { flexDirection: 'row', gap: space.xs },
    dot: { width: 8, height: 8, borderRadius: 4 },
  }),
);
