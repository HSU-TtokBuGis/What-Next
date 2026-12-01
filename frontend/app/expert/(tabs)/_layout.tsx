import { Tabs } from 'expo-router';
import { TabBar } from '../../../src/components/TabBar';
import { useHelpBadge } from '../../../src/hooks/useHelpBadge';
import { useUploadQueue } from '../../../src/store/uploadQueue';
import { colors } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

/** 전수자 하단 탭: 내 작업(홈) · 새 작업 · 도움 요청 */
export default function ExpertTabs() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  // 아직 답하지 않은 도움 요청 수
  const unanswered = useHelpBadge('EXPERT');
  // 전송 대기 영상: 연결되면 자동으로 올린다 (오프라인에서 등록한 영상 · 업로드 중 끊긴 영상)
  useUploadQueue();
  return (
    <Tabs
      screenOptions={{ headerShown: false, sceneStyle: { backgroundColor: colors.background } }}
      tabBar={(props: any) => <TabBar {...props} />}
    >
      <Tabs.Screen name="index" options={{ title: '내 작업' }} />
      <Tabs.Screen name="new" options={{ title: '새 작업' }} />
      <Tabs.Screen name="help" options={{ title: '도움 요청', tabBarBadge: unanswered || undefined }} />
    </Tabs>
  );
}
