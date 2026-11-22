import { useEffect } from 'react';
import { router, useLocalSearchParams } from 'expo-router';
import { StyleSheet, View } from 'react-native';
import { api, isNetworkError } from '../../../src/api';
import { Button } from '../../../src/components/Button';
import { Chip } from '../../../src/components/Chip';
import { EmptyState, FullBlockError, Loading } from '../../../src/components/Feedback';
import { useHelpRequestMenu } from '../../../src/components/HelpRequestMenu';
import { AppBar, Card, Screen } from '../../../src/components/Layout';
import { AppBarMore } from '../../../src/components/Menu';
import { TextLink } from '../../../src/components/TextLink';
import { Txt } from '../../../src/components/Txt';
import { useAsync } from '../../../src/hooks/useAsync';
import { formatDate } from '../../../src/lib/labels';
import { onHelpNotificationReceived } from '../../../src/lib/push';
import { colors, space, themedStyles } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

/**
 * S-30 요청 상세·답변 보기 (수행자)
 * 뒤로가기: S-30 → S-29(보낸 도움 요청) → S-20. 알림으로 바로 들어와 이전 화면이 없으면 S-29로 보낸다 (UI 설계 2.3)
 */
export default function MyRequestDetailScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { data, error, loading, reload, setData } = useAsync(
    async () => (await api.listMyHelpRequests()).find((h) => h.id === id) ?? null,
    [id],
  );

  // 이 요청에 답변 알림이 오면 바로 다시 불러온다
  useEffect(
    () =>
      onHelpNotificationReceived((rid) => {
        if (rid === id) reload();
      }),
    [id, reload],
  );

  const back = () => (router.canGoBack() ? router.back() : router.replace('/performer/requests'));
  const menu = useHelpRequestMenu({ role: 'PERFORMER', onChanged: setData, onDeleted: back });
  const header = (
    <AppBar title="요청 상세" onBack={back} right={data ? <AppBarMore label="요청 더보기" onPress={() => menu.open(data)} /> : null} />
  );

  if (loading && data === undefined) {
    return (
      <Screen header={header}>
        <Loading />
      </Screen>
    );
  }
  if (error && !data) {
    return (
      <Screen scroll={false} header={header}>
        <FullBlockError
          icon={isNetworkError(error) ? 'wifi-off' : 'alert-circle'}
          title={isNetworkError(error) ? '네트워크 연결이 필요합니다' : '요청을 불러오지 못했어요'}
          description="연결을 확인하고 다시 시도해 주세요."
          primary={{ label: '다시 시도', onPress: reload }}
          secondary={{ label: '목록으로', onPress: back }}
        />
      </Screen>
    );
  }
  if (!data) {
    return (
      <Screen header={header}>
        <EmptyState offset={176} title="요청을 찾을 수 없어요" description="목록에서 다시 선택해 주세요." />
      </Screen>
    );
  }

  const answered = data.status === 'ANSWERED' && !!data.answer;
  return (
    <Screen
      header={header}
      footer={
        <Button
          label={`${data.stepOrder}단계로 레슨 열기`}
          type={answered ? 'primary' : 'secondary'}
          onPress={() =>
            router.push({ pathname: '/performer/lesson/[skillId]', params: { skillId: data.skillId, startStep: String(data.stepOrder) } })
          }
        />
      }
    >
      <View style={styles.group}>
        <Chip label={answered ? '답변 도착' : '답변 대기 중'} tone={answered ? 'success' : 'soft'} fixed />
        <Chip label={`${data.skillTitle} · ${data.stepOrder}단계 · ${data.equipmentName}`} tone="source" block />
      </View>

      <Card>
        <Txt variant="caption" color={colors.textSecondary}>
          내 질문 · {formatDate(data.createdAt)}
        </Txt>
        <Txt variant="bodyStrong">{data.question}</Txt>
        <Txt variant="caption" color={colors.textSecondary}>
          AI가 승인된 작업 내용에서 답을 찾지 못해 전수자에게 보낸 질문이에요.
        </Txt>
      </Card>

      {answered ? (
        <Card style={styles.answer}>
          <Txt variant="caption" color={colors.lime800}>
            전수자 답변{data.answeredAt ? ` · ${formatDate(data.answeredAt)}` : ''}
          </Txt>
          <Txt variant="body">{data.answer}</Txt>
        </Card>
      ) : (
        <Card>
          <Txt variant="bodyStrong">전수자가 답변을 준비하고 있어요</Txt>
          <Txt variant="bodyS" color={colors.gray700}>
            답변이 오면 [보낸 도움 요청] 목록에 '답변 도착'으로 표시되고, 이 화면에서 바로 볼 수 있어요.
          </Txt>
          <TextLink label="질문 수정" icon="edit-2" color={colors.lime800} onPress={() => menu.edit(data)} />
        </Card>
      )}
      {menu.elements}
    </Screen>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    group: { gap: space.xs },
    answer: { backgroundColor: colors.lime50, gap: space.sm },
  }),
);
