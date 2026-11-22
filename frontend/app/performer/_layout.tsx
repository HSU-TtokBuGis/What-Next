import { Redirect, Stack } from 'expo-router';
import { roleHome, useAuth } from '../../src/store/auth';
import { colors } from '../../src/theme/tokens';
import { useTheme } from '../../src/theme/theme';

/** 업무 수행자 트리: 하단 탭(tabs) + 레슨 등 탭 바를 숨긴 스택 화면들 */
export default function PerformerLayout() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  // 로그인한 수행자만 들어온다. 딥 링크 · 알림으로 로그아웃 상태나 다른 역할이 들어오면 로그인 화면 · 내 역할 홈으로 보낸다
  // (서버도 역할을 검사하지만, 쓸 수 없는 화면이 열려 오류만 보이지 않게)
  const { ready, user } = useAuth();
  if (!ready) return null;
  if (!user) return <Redirect href="/login" />;
  if (user.role !== 'PERFORMER') return <Redirect href={roleHome(user.role)} />;
  return (
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background }, animation: 'slide_from_right' }}>
      <Stack.Screen name="(tabs)" />
      <Stack.Screen name="lesson/[skillId]" options={{ gestureEnabled: false }} />
      <Stack.Screen name="complete" options={{ gestureEnabled: false, animation: 'fade' }} />
    </Stack>
  );
}
