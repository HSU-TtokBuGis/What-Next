import { useCallback, useEffect, useState } from 'react';
import { FlatList, RefreshControl, StyleSheet, View } from 'react-native';
import { router, useFocusEffect } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api, HelpRequest, HelpRequestStatus } from '../../../src/api';
import { Button } from '../../../src/components/Button';
import { Chip } from '../../../src/components/Chip';
import { EmptyState, InlineBanner, Loading } from '../../../src/components/Feedback';
import { useHelpRequestMenu } from '../../../src/components/HelpRequestMenu';
import { HomeHeader } from '../../../src/components/HomeHeader';
import { Card, SegmentedTabs } from '../../../src/components/Layout';
import { CardHeader } from '../../../src/components/Menu';
import { Txt } from '../../../src/components/Txt';
import { useAsync, useRefocus } from '../../../src/hooks/useAsync';
import { formatDate } from '../../../src/lib/labels';
import { onHelpNotificationReceived } from '../../../src/lib/push';
import { colors, space, themedStyles } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

/** S-17 받은 도움 요청 (미답변 / 답변 완료) */
export default function ReceivedHelpScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const [tab, setTab] = useState<HelpRequestStatus>('UNANSWERED');
  const { data, error, loading, reload, setData } = useAsync(() => api.listReceivedHelpRequests(), []);

  // 다른 화면에서 돌아오면 다시 불러온다 (처음 열 때는 위 useAsync가 불러온다)
  const refocused = useRefocus();
  useFocusEffect(
    useCallback(() => {
      if (!refocused()) return;
      api
        .listReceivedHelpRequests()
        .then(setData)
        .catch(() => undefined);
    }, [setData, refocused]),
  );

  // 이 화면을 보고 있는 동안 새 도움 요청 알림이 오면 바로 다시 불러온다
  useEffect(
    () =>
      onHelpNotificationReceived(() => {
        api
          .listReceivedHelpRequests()
          .then(setData)
          .catch(() => undefined);
      }),
    [setData],
  );

  const items = (data ?? []).filter((h) => h.status === tab);
  // 답변한 요청: 답변 수정 · 목록에서 삭제
  const menu = useHelpRequestMenu({
    role: 'EXPERT',
    onChanged: (h) => setData((data ?? []).map((x) => (x.id === h.id ? h : x))),
    onDeleted: (id) => setData((data ?? []).filter((x) => x.id !== id)),
  });

  return (
    <SafeAreaView style={styles.flex} edges={['top']}>
      <HomeHeader title="받은 도움 요청" />
      <View style={styles.tabs}>
        <SegmentedTabs
          items={[
            { key: 'UNANSWERED', label: `미답변 ${(data ?? []).filter((h) => h.status === 'UNANSWERED').length}` },
            { key: 'ANSWERED', label: '답변 완료' },
          ]}
          value={tab}
          onChange={setTab}
        />
      </View>
      {loading && !data ? <Loading /> : null}
      {error && !data ? (
        <View style={styles.pad}>
          <InlineBanner title="요청 목록을 불러오지 못했어요" action={<Button label="다시 시도" type="secondary" onPress={reload} />} />
        </View>
      ) : null}
      <FlatList
        data={items}
        keyExtractor={(h) => h.id}
        contentContainerStyle={styles.list}
        // 푸시 알림이 없어도 새로 들어온 요청을 바로 확인할 수 있게 당겨서 새로고침
        refreshControl={<RefreshControl refreshing={loading && !!data} onRefresh={reload} />}
        ListEmptyComponent={
          data ? (
            <EmptyState
              offset={208}
              title={tab === 'UNANSWERED' ? '아직 들어온 도움 요청이 없어요' : '답변한 요청이 없어요'}
              description={'수행자가 도움을 요청하면\n도착한 요청을 이곳에서 확인할 수 있어요.'}
            />
          ) : undefined
        }
        renderItem={({ item }) => (
          <Card onPress={() => router.push(`/expert/help/${item.id}`)}>
            <CardTop item={item} onMore={menu.canOpen(item) ? () => menu.open(item) : undefined} />
            <Txt variant="bodyStrong" numberOfLines={2}>
              {item.question}
            </Txt>
            <Txt variant="caption" color={colors.textSecondary}>
              {item.requesterName} · {item.skillTitle} {item.stepOrder}단계 · {item.equipmentName}
            </Txt>
          </Card>
        )}
      />
      {menu.elements}
    </SafeAreaView>
  );
}

/** 카드 윗줄: 상태 칩 · 받은 시각 · (답변한 요청이면) 더보기 */
function CardTop({ item, onMore }: { item: HelpRequest; onMore?: () => void }) {
  const row = (
    <View style={styles.row}>
      <Chip label={item.status === 'UNANSWERED' ? '미답변' : '답변 완료'} tone={item.status === 'UNANSWERED' ? 'error' : 'success'} fixed />
      <Txt variant="caption" color={colors.textSecondary}>
        {formatDate(item.createdAt)}
      </Txt>
    </View>
  );
  return onMore ? (
    <CardHeader onMore={onMore} moreLabel="요청 더보기">
      {row}
    </CardHeader>
  ) : (
    row
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    flex: { flex: 1, backgroundColor: colors.background },
    pad: { paddingHorizontal: space.screen },
    tabs: { marginTop: space.xl },
    // 화면 골격: 위 32 · 좌우 20 · 카드 간격 16
    list: { paddingHorizontal: space.screen, paddingTop: space.xl, paddingBottom: space.lg, gap: space.md, flexGrow: 1 },
    row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: space.xs },
  }),
);
