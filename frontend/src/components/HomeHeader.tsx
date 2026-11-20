import { useState } from 'react';
import { BackHandler, Platform, Pressable, StyleSheet, View } from 'react-native';
import { router } from 'expo-router';
import { roleHome, useAuth } from '../store/auth';
import { colors, radius, size, space, themedStyles } from '../theme/tokens';
import { ThemeMode, useTheme } from '../theme/theme';
import { BrandLockup } from './Brand';
import { Button } from './Button';
import { Chip } from './Chip';
import { Sheet } from './Feedback';
import { AppBar } from './Layout';
import { IconLabel, IconName } from './Icon';
import { Txt } from './Txt';

/** 화면 모드 선택지: 휴대폰 설정 · 라이트 · 다크 */
const MODES: { mode: ThemeMode; label: string; icon: IconName }[] = [
  { mode: 'system', label: '휴대폰 설정', icon: 'smartphone' },
  { mode: 'light', label: '라이트', icon: 'sun' },
  { mode: 'dark', label: '다크', icon: 'moon' },
];

/**
 * 탭 루트 상단: ← + 화면 제목 + 우상단 브랜드(누르면 S-05 계정 정보 시트).
 * ←: 홈이 아닌 탭은 홈 탭으로, 홈 탭은 앱 종료(안드로이드만. iOS는 앱을 스스로 닫을 수 없어 표시하지 않음) — UI 설계 2.3
 */
export function HomeHeader({ title, isHome }: { title: string; isHome?: boolean }) {
  const { user, signOut } = useAuth();
  const { mode, setMode } = useTheme();
  const [open, setOpen] = useState(false);
  const back =
    isHome && Platform.OS === 'ios'
      ? false
      : () => {
          if (isHome) BackHandler.exitApp();
          else if (user) router.navigate(roleHome(user.role));
        };
  return (
    <>
      <AppBar
        title={title}
        onBack={back}
        right={
          <Pressable onPress={() => setOpen(true)} accessibilityRole="button" accessibilityLabel="계정 정보" hitSlop={8}>
            <BrandLockup />
          </Pressable>
        }
      />
      <Sheet visible={open} onClose={() => setOpen(false)}>
        <Txt variant="heading">계정 정보</Txt>
        <View style={styles.info}>
          <Txt variant="bodyMedium">{user?.name}</Txt>
          <Txt variant="bodyS" color={colors.gray700}>
            {user?.email}
          </Txt>
          <View style={styles.chips}>
            <Chip label={user?.role === 'EXPERT' ? '업무 전수자' : '업무 수행자'} tone="soft" />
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
                  <IconLabel icon={m.icon} label={m.label} variant="caption" color={on ? colors.graphite : colors.textSecondary} />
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
        <Button label="닫기" type="ghost" onPress={() => setOpen(false)} />
      </Sheet>
    </>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    info: { gap: space.xxs, paddingVertical: space.sm },
    chips: { flexDirection: 'row', gap: space.xs, marginTop: space.xs },
    modeGroup: { gap: space.xs, paddingBottom: space.xs },
    modeRow: { flexDirection: 'row', gap: space.xs },
    // 선택 카드와 같은 규칙: 기본 1px line · 선택 graphite 테두리 + lime100 바탕 (색 + 테두리 두께로 구분)
    mode: {
      flex: 1,
      minHeight: size.touch,
      borderRadius: radius.card,
      borderWidth: 1,
      borderColor: colors.line,
      backgroundColor: colors.surface,
      alignItems: 'center',
      justifyContent: 'center',
      paddingHorizontal: space.xxs,
    },
    modeOn: { borderColor: colors.graphite, borderWidth: 2, backgroundColor: colors.lime100 },
  }),
);
