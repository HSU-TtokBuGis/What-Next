import { useEffect, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { colors, iconSize, radius, space, themedStyles } from '../theme/tokens';
import { Icon } from './Icon';
import { Txt } from './Txt';

type Listener = (msg: string | null) => void;
let listener: Listener | null = null;
let timer: ReturnType<typeof setTimeout> | null = null;

/** 화면 아래 스낵바 (예: "수정 내용을 임시 저장했어요.") */
export const toast = {
  show(message: string, ms = 2500) {
    listener?.(message);
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => listener?.(null), ms);
  },
};

/**
 * 하단 고정 버튼이 2개인 화면(버튼 56 × 2 + 간격 8 + 위 16 + 아래 여백)도 가리지 않는 높이.
 * 아이폰(홈 인디케이터 34): 34 + 152 = 186 / 안드로이드: 최소 168
 */
const TOAST_OFFSET = 152;
const TOAST_MIN_BOTTOM = 168;

/** 루트 레이아웃에 한 번만 둔다 */
export function ToastHost() {
  const [message, setMessage] = useState<string | null>(null);
  const insets = useSafeAreaInsets();
  useEffect(() => {
    listener = setMessage;
    return () => {
      listener = null;
    };
  }, []);
  if (!message) return null;
  return (
    <View
      pointerEvents="none"
      style={[styles.wrap, { bottom: Math.max(insets.bottom + TOAST_OFFSET, TOAST_MIN_BOTTOM) }]}
      accessibilityLiveRegion="polite"
    >
      <View style={styles.toast}>
        <Icon name="check" size={iconSize.sm} color={colors.lime} />
        <Txt variant="bodyMedium" color={colors.lime}>
          {message}
        </Txt>
      </View>
    </View>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    wrap: { position: 'absolute', left: space.screen, right: space.screen, alignItems: 'center' },
    toast: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: space.xs,
      backgroundColor: colors.inverseSurface,
      borderRadius: radius.pill,
      paddingHorizontal: space.lg,
      minHeight: 52,
      alignSelf: 'stretch',
      justifyContent: 'center',
    },
  }),
);
