import { Stack } from 'expo-router';
import { colors } from '../../src/theme/tokens';
import { useTheme } from '../../src/theme/theme';

/** 업무 전수자 트리: 하단 탭(tabs) + 탭 바를 숨긴 스택 화면들 */
export default function ExpertLayout() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  return (
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background }, animation: 'slide_from_right' }}>
      <Stack.Screen name="(tabs)" />
      <Stack.Screen name="record" options={{ animation: 'fade', gestureEnabled: false }} />
      {/* 촬영 확인·등록: 스와이프로 나가면 '삭제하고 나가기'·'업로드 멈추기' 확인을 건너뛰므로 막는다 (앱 바 ← · 안드로이드 뒤로가기는 확인 창) */}
      <Stack.Screen name="confirm" options={{ gestureEnabled: false }} />
    </Stack>
  );
}
