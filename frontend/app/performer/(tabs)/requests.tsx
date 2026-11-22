import { useCallback, useEffect } from 'react';
import { FlatList, RefreshControl, StyleSheet, View } from 'react-native';
import { router, useFocusEffect } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '../../../src/api';
import { Button } from '../../../src/components/Button';
import { Chip } from '../../../src/components/Chip';
import { EmptyState, InlineBanner, Loading } from '../../../src/components/Feedback';
import { useHelpRequestMenu } from '../../../src/components/HelpRequestMenu';
import { HomeHeader } from '../../../src/components/HomeHeader';
import { Card } from '../../../src/components/Layout';
import { CardHeader } from '../../../src/components/Menu';
import { Txt } from '../../../src/components/Txt';
import { useAsync, useRefocus } from '../../../src/hooks/useAsync';
import { formatDate } from '../../../src/lib/labels';
import { onHelpNotificationReceived } from '../../../src/lib/push';
import { colors, radius, space, themedStyles } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

/** S-29 보낸 도움 요청: 미답변은 대기 중, 답변이 오면 미리보기 → 카드를 누르면 S-30 상세 */
export default function MyRequestsScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const { data, error, loading, reload, setData } = useAsync(() => api.listMyHelpRequests(), []);

  // 다른 화면에서 돌아오면 다시 불러온다 (처음 열 때는 위 useAsync가 불러온다)
  const refocused = useRefocus();
  useFocusEffect(
    useCallback(() => {
      if (!refocused()) return;
      api
        .listMyHelpRequests()
        .then(setData)
        .catch(() => undefined);
    }, [setData, refocused]),
  );

  // 이 화면을 보고 있는 동안 답변 알림이 오면 바로 다시 불러온다
  useEffect(
    () =>
      onHelpNotificationReceived(() => {
        api
          .listMyHelpRequests()
          .then(setData)
          .catch(() => undefined);
      }),
    [setData],
  );

  // 답변 전: 질문 수정 · 요청 취소 / 답변 후: 목록에서 삭제
  const menu = useHelpRequestMenu({
    role: 'PERFORMER',
    onChanged: (h) => setData((data ?? []).map((x) => (x.id === h.id ? h : x))),
    onDeleted: (id) => setData((data ?? []).filter((x) => x.id !== id)),
  });

  return (
    <SafeAreaView style={styles.flex} edges={['top']}>
      <HomeHeader title="보낸 도움 요청" />
      {loading && !data ? <Loading /> : null}
      <FlatList
        data={data ?? []}
        keyExtractor={(h) => h.id}
        contentContainerStyle={styles.list}
        refreshControl={<RefreshControl refreshing={loading && !!data} onRefresh={reload} />}
        ListHeaderComponent={
          error && !data ? (
            <InlineBanner title="요청 목록을 불러오지 못했어요" action={<Button label="다시 시도" type="secondary" onPress={reload} />} />
          ) : undefined
        }
        ListEmptyComponent={
          data ? (
            <EmptyState
              offset={208}
              title="아직 보낸 도움 요청이 없어요"
              description={'AI가 답변하지 못할 때 도움을 요청하면\n보낸 요청을 이곳에서 확인할 수 있어요.'}
            />
          ) : undefined
        }
        renderItem={({ item }) => {
          const answered = item.status === 'ANSWERED';
          return (
            // 카드를 누르면 S-30 요청 상세·답변 보기
            <Card onPress={() => router.push({ pathname: '/performer/requests/[id]', params: { id: item.id } })}>
              <CardHeader onMore={() => menu.open(item)} moreLabel="요청 더보기">
                <View style={styles.row}>
                  <Chip label={answered ? '답변 도착' : '답변 대기 중'} tone={answered ? 'success' : 'soft'} fixed />
                  <Txt variant="caption" color={colors.textSecondary}>
                    {formatDate(item.createdAt)}
                  </Txt>
                </View>
              </CardHeader>
              <Txt variant="bodyStrong" numberOfLines={2}>
                {item.question}
              </Txt>
              <Txt variant="caption" color={colors.textSecondary}>
                {item.skillTitle} {item.stepOrder}단계 · {item.equipmentName}
              </Txt>
              {item.answer ? (
                <View style={styles.answer}>
                  <Txt variant="caption" color={colors.lime800}>
                    전수자 답변
                  </Txt>
                  <Txt variant="bodyS" numberOfLines={2}>
                    {item.answer}
                  </Txt>
                </View>
              ) : null}
            </Card>
          );
        }}
      />
      {menu.elements}
    </SafeAreaView>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    flex: { flex: 1, backgroundColor: colors.background },
    // 화면 골격: 위 32 · 좌우 20 · 카드 간격 16
    list: { paddingHorizontal: space.screen, paddingTop: space.xl, paddingBottom: space.lg, gap: space.md, flexGrow: 1 },
    row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: space.xs },
    answer: { backgroundColor: colors.lime50, borderRadius: radius.card, padding: space.sm, gap: space.xxs },
  }),
);
