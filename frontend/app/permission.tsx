import { useEffect, useState } from 'react';
import { AppState, Linking, StyleSheet, View } from 'react-native';
import { router } from 'expo-router';
import { useCameraPermissions } from 'expo-camera';
import { Button } from '../src/components/Button';
import { FullBlockError } from '../src/components/Feedback';
import { Screen } from '../src/components/Layout';
import { Icon, IconLabel } from '../src/components/Icon';
import { Txt } from '../src/components/Txt';
import { roleHome, useAuth } from '../src/store/auth';
import { colors, radius, size, space, themedStyles } from '../src/theme/tokens';
import { useTheme } from '../src/theme/theme';

/** S-02 권한 사용 목적 안내 → 거부 시 S-07 카메라 권한 필요(전체 차단) */
export default function PermissionScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const { user, signOut } = useAuth();
  const [permission, requestPermission, getPermission] = useCameraPermissions();
  const [denied, setDenied] = useState(false);

  const goHome = () => router.replace(user ? roleHome(user.role) : '/login');

  useEffect(() => {
    if (permission?.granted) goHome();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [permission?.granted]);

  // 설정에서 권한을 허용하고 돌아오면 원래 화면으로
  useEffect(() => {
    const sub = AppState.addEventListener('change', async (s) => {
      // 권한 창을 다시 띄우지 않고 현재 상태만 다시 읽는다
      if (s === 'active') await getPermission().catch(() => undefined);
    });
    return () => sub.remove();
  }, [getPermission]);

  const ask = async () => {
    const res = await requestPermission();
    if (!res.granted) setDenied(true);
  };

  if (denied || (permission && !permission.granted && !permission.canAskAgain)) {
    return (
      <Screen scroll={false}>
        <FullBlockError
          icon="camera-off"
          title="카메라 권한이 필요해요"
          description={'What-Next는 카메라로 작업을 기록하고\n단계별로 안내해요. 설정에서 카메라를 허용해 주세요.'}
          primary={{ label: '설정에서 허용하기', onPress: () => Linking.openSettings() }}
          secondary={{
            label: '로그아웃',
            onPress: async () => {
              await signOut();
              router.replace('/login');
            },
          }}
        />
      </Screen>
    );
  }

  return (
    <Screen
      scroll={false}
      footer={
        <>
          <Button label="카메라 허용하기" onPress={ask} />
          <Button label="나중에" type="ghost" onPress={() => setDenied(true)} />
        </>
      }
    >
      <View style={styles.body}>
        <View style={styles.icon}>
          <Icon name="camera" color={colors.lime} />
        </View>
        <Txt variant="title" center>
          카메라를 사용해요
        </Txt>
        <Txt variant="body" color={colors.gray700} center>
          {user?.role === 'PERFORMER'
            ? '장비를 비추면 지금 해야 할 단계를 보여 주고,\n제대로 했는지 함께 확인해요.'
            : '작업하는 모습을 그대로 촬영하면\nAI가 단계별 작업 절차로 정리해요.'}
        </Txt>
        <IconLabel icon="lock" label="질문할 때 보낸 화면은 분석 후 저장하지 않아요." color={colors.gray600} style={styles.note} />
      </View>
    </Screen>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    body: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: space.md },
    // Design System 아이콘 버튼과 같은 56 원형 · 아이콘 24
    icon: {
      width: size.iconButton,
      height: size.iconButton,
      borderRadius: radius.pill,
      backgroundColor: colors.ink,
      alignItems: 'center',
      justifyContent: 'center',
      marginBottom: space.xs,
    },
    note: { marginTop: space.xs },
  }),
);
