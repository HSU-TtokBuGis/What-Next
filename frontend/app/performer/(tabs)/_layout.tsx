import { Tabs } from 'expo-router';
import { TabBar } from '../../../src/components/TabBar';
import { useHelpBadge } from '../../../src/hooks/useHelpBadge';
import { colors } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

/** 수행자 하단 탭: 장비 선택(홈) · 보관함 · 보낸 도움 요청 */
export default function PerformerTabs() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  // 도착했지만 아직 보지 않은 전수자 답변 수
  const newAnswers = useHelpBadge('PERFORMER');
  return (
    <Tabs
      screenOptions={{ headerShown: false, sceneStyle: { backgroundColor: colors.background } }}
      tabBar={(props: any) => <TabBar {...props} />}
    >
      <Tabs.Screen name="index" options={{ title: '장비 선택' }} />
      <Tabs.Screen name="saved" options={{ title: '보관함' }} />
      <Tabs.Screen name="requests" options={{ title: '보낸 도움 요청', tabBarBadge: newAnswers || undefined }} />
    </Tabs>
  );
}
