import { useCallback, useState } from 'react';
import { BackHandler, Platform, Pressable, StyleSheet, View } from 'react-native';
import { router, useFocusEffect } from 'expo-router';
import { ROLE_LABEL } from '../lib/labels';
import { roleHome, useAuth } from '../store/auth';
import { colors, radius, size, space, themedStyles } from '../theme/tokens';
import { ThemeMode, useTheme } from '../theme/theme';
import { BrandLockup } from './Brand';
import { Button } from './Button';
import { Chip } from './Chip';
import { Drawer } from './Drawer';
import { AppBar, IconButton } from './Layout';
import { IconLabel, IconName } from './Icon';
import { Txt } from './Txt';

/** 화면 모드 선택지: 휴대폰 설정 · 라이트 · 다크 */
const MODES: { mode: ThemeMode; label: string; icon: IconName }[] = [
  { mode: 'system', label: '휴대폰 설정', icon: 'smartphone' },
  { mode: 'light', label: '라이트', icon: 'sun' },
  { mode: 'dark', label: '다크', icon: 'moon' },
];

/**
 * 탭 루트 상단: 햄버거(왼쪽 위, 누르면 왼쪽에서 계정 정보 서랍) + 화면 제목 + 우상단 브랜드(누르면 홈 탭).
 * 탭 루트에서는 뒤로 갈 화면이 없다: 안드로이드 뒤로가기는 홈이 아닌 탭이면 홈 탭으로, 홈 탭이면 앱을 닫는다
 * (로그인 화면으로 돌아가지 않게).
 */
export function HomeHeader({ title, isHome }: { title: string; isHome?: boolean }) {
  const { user, signOut } = useAuth();
  const { mode, setMode } = useTheme();
  const [open, setOpen] = useState(false);
  const goHome = useCallback(() => {
    if (user) router.navigate(roleHome(user.role));
  }, [user]);

  // 안드로이드 뒤로가기 (이 탭이 보일 때만). 서랍이 열려 있으면 서랍(Modal)이 먼저 받아 닫는다
  useFocusEffect(
    useCallback(() => {
      if (Platform.OS !== 'android') return;
      const sub = BackHandler.addEventListener('hardwareBackPress', () => {
        if (isHome) BackHandler.exitApp();
        else goHome();
        return true;
      });
      return () => sub.remove();
    }, [isHome, goHome]),
  );

  return (
    <>
      <AppBar
        title={title}
        left={<IconButton icon="menu" label="메뉴 열기 (계정 정보)" onPress={() => setOpen(true)} />}
        right={
          <Pressable onPress={goHome} accessibilityRole="button" accessibilityLabel="홈으로" hitSlop={8}>
            <BrandLockup />
          </Pressable>
        }
      />
      <Drawer visible={open} onClose={() => setOpen(false)} title="계정 정보">
        <View style={styles.info}>
          <Txt variant="bodyMedium">{user?.name}</Txt>
          <Txt variant="bodyS" color={colors.gray700}>
            {user?.email}
          </Txt>
          <View style={styles.chips}>
            <Chip label={user?.role === 'EXPERT' ? ROLE_LABEL.EXPERT : ROLE_LABEL.PERFORMER} tone="soft" />
            <Chip label={user?.organization.name ?? ''} tone="neutral" />
          </View>
        </View>
        {/* 화면 모드 (다크 모드): 기본은 휴대폰 설정을 따른다 */}
        <View style={styles.modeGroup}>
          <Txt variant="caption" color={colors.textSecondary}>
            화면 모드
          </Txt>
          <View style={styles.modeRow} accessibilityRole="radiogroup">
            {MODES.map((m) => {
              const on = mode === m.mode;
              return (
                <Pressable
                  key={m.mode}
                  onPress={() => setMode(m.mode)}
                  accessibilityRole="radio"
                  accessibilityState={{ selected: on }}
                  accessibilityLabel={`화면 모드 ${m.label}`}
                  style={({ pressed }) => [styles.mode, on && styles.modeOn, pressed && !on && { backgroundColor: colors.lime50 }]}
                >
                  <IconLabel icon={m.icon} label={m.label} variant="bodyS" color={on ? colors.graphite : colors.textSecondary} flex />
                </Pressable>
              );
            })}
          </View>
        </View>
        <Button
          label="로그아웃"
          type="secondary"
          onPress={async () => {
            setOpen(false);
            await signOut();
            router.replace('/login');
          }}
        />
      </Drawer>
    </>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    info: { gap: space.xxs, paddingVertical: space.sm },
    chips: { flexDirection: 'row', gap: space.xs, marginTop: space.xs },
    modeGroup: { gap: space.xs, paddingBottom: space.xs },
    // 서랍 안에서는 한 줄에 하나씩 (좁은 폭에서 글자가 줄바꿈되지 않게)
    modeRow: { gap: space.xs },
    // 선택 카드와 같은 규칙: 기본 1px line · 선택 graphite 테두리 2 + lime100 바탕 (색 + 테두리 두께로 구분)
    mode: {
      minHeight: size.touch,
      flexDirection: 'row',
      alignItems: 'center',
      gap: space.xs,
      borderRadius: radius.card,
      borderWidth: 1,
      borderColor: colors.line,
      backgroundColor: colors.surface,
      paddingHorizontal: space.md,
    },
    modeOn: { borderColor: colors.graphite, borderWidth: 2, backgroundColor: colors.lime100, paddingHorizontal: space.md - 1 },
  }),
);
