import { Redirect, Stack } from 'expo-router';
import { roleHome, useAuth } from '../../src/store/auth';
import { colors } from '../../src/theme/tokens';
import { useTheme } from '../../src/theme/theme';

/** 업무 전수자 트리: 하단 탭(tabs) + 탭 바를 숨긴 스택 화면들 */
export default function ExpertLayout() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  // 로그인한 전수자만 들어온다. 딥 링크 · 알림으로 로그아웃 상태나 다른 역할이 들어오면 로그인 화면 · 내 역할 홈으로 보낸다
  // (서버도 역할을 검사하지만, 쓸 수 없는 화면이 열려 오류만 보이지 않게)
  const { ready, user } = useAuth();
  if (!ready) return null;
  if (!user) return <Redirect href="/login" />;
  if (user.role !== 'EXPERT') return <Redirect href={roleHome(user.role)} />;
  return (
    // ← 버튼 화면은 스와이프로도 이전 화면으로 간다 (기본). 탭(홈)은 스택의 첫 화면이라 스와이프로 갈 곳이 없다.
    // × 버튼 화면(촬영)과 나가기 전 확인이 있는 화면(촬영 확인·등록)은 스와이프로 나가지 않는다 — 확인 창을 건너뛰지 않게
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background }, animation: 'slide_from_right' }}>
      <Stack.Screen name="(tabs)" options={{ gestureEnabled: false }} />
      <Stack.Screen name="record" options={{ animation: 'fade', gestureEnabled: false }} />
      <Stack.Screen name="confirm" options={{ gestureEnabled: false }} />
    </Stack>
  );
}
