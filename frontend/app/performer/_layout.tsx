import { Stack } from 'expo-router';
import { colors } from '../../src/theme/tokens';
import { useTheme } from '../../src/theme/theme';

/** 업무 수행자 트리: 하단 탭(tabs) + 레슨 등 탭 바를 숨긴 스택 화면들 */
export default function PerformerLayout() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  return (
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background }, animation: 'slide_from_right' }}>
      <Stack.Screen name="(tabs)" />
      <Stack.Screen name="lesson/[skillId]" options={{ gestureEnabled: false }} />
      <Stack.Screen name="complete" options={{ gestureEnabled: false, animation: 'fade' }} />
    </Stack>
  );
}
