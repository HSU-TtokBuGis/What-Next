import { useEffect, useRef, useState } from 'react';
import { Alert, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { api, errorMessage, isNetworkError } from '../../../src/api';
import { Button } from '../../../src/components/Button';
import { Chip } from '../../../src/components/Chip';
import { EmptyState, FullBlockError, Loading } from '../../../src/components/Feedback';
import { useHelpRequestMenu } from '../../../src/components/HelpRequestMenu';
import { AppBar, Card, Screen } from '../../../src/components/Layout';
import { AppBarMore } from '../../../src/components/Menu';
import { TextField } from '../../../src/components/TextField';
import { toast } from '../../../src/components/Toast';
import { Txt } from '../../../src/components/Txt';
import { useAsync } from '../../../src/hooks/useAsync';
import { formatDate } from '../../../src/lib/labels';
import { DRAFT_KEYS, drafts } from '../../../src/store/local';
import { colors, space, themedStyles } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

/** S-18 요청 상세 · 답변 (답변한 뒤에는 답변 수정 · 목록에서 삭제) */
export default function HelpDetailScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { data, error, loading, reload, setData } = useAsync(
    async () => (await api.listReceivedHelpRequests()).find((h) => h.id === id) ?? null,
    [id],
  );
  const [answer, setAnswer] = useState('');
  const [sending, setSending] = useState(false);

  // 답변 입력은 바로 기기에 임시 저장 → 뒤로 가도 잃지 않고, 다시 열면 복원 (UI 설계 2.3 S-18)
  const draftKey = DRAFT_KEYS.helpAnswer(id);
  const dirty = useRef(false);
  useEffect(() => {
    drafts.get(draftKey).then((saved) => {
      if (saved) setAnswer(saved);
    });
  }, [draftKey]);
  useEffect(
    () => () => {
      if (dirty.current) toast.show('작성 중인 답변을 임시 저장했어요.');
    },
    [],
  );
  const changeAnswer = (t: string) => {
    setAnswer(t);
    dirty.current = t.trim().length > 0;
    if (t) drafts.set(draftKey, t);
    else drafts.clear(draftKey);
  };
  // 알림으로 바로 들어와 이전 화면이 없으면 받은 도움 요청 목록(S-17)으로 보낸다
  const back = () => (router.canGoBack() ? router.back() : router.replace('/expert/help'));
  const menu = useHelpRequestMenu({ role: 'EXPERT', onChanged: setData, onDeleted: back });

  const send = async () => {
    if (!data) return;
    setSending(true);
    try {
      setData(await api.answerHelpRequest(data, answer.trim()));
      setAnswer('');
      dirty.current = false;
      await drafts.clear(draftKey);
      Alert.alert('답변을 보냈어요', '업무 수행자의 보낸 도움 요청에서 답변을 확인할 수 있어요.');
    } catch (e) {
      Alert.alert('보내지 못했어요', errorMessage(e));
    } finally {
      setSending(false);
    }
  };

  if (loading && data === undefined) {
    return (
      <Screen header={<AppBar title="요청 상세" onBack={back} />}>
        <Loading />
      </Screen>
    );
  }
  // 불러오기 실패(네트워크 등)는 '삭제됨'이 아니라 다시 시도로 안내
  if (error && !data) {
    return (
      <Screen scroll={false} header={<AppBar title="요청 상세" onBack={back} />}>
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
      <Screen header={<AppBar title="요청 상세" onBack={back} />}>
        <EmptyState offset={176} title="요청을 찾을 수 없어요" description="이미 삭제됐거나 업무 수행자가 요청을 취소했어요." />
      </Screen>
    );
  }

  const answered = data.status === 'ANSWERED';
  return (
    <Screen
      header={
        <AppBar
          title="요청 상세"
          onBack={back}
          right={answered ? <AppBarMore label="요청 더보기" onPress={() => menu.open(data)} /> : null}
        />
      }
      footer={
        answered ? (
          <Button label="답변 수정" type="secondary" icon="edit-2" onPress={() => menu.edit(data)} />
        ) : (
          <Button label="답변 보내기" disabled={!answer.trim()} loading={sending} onPress={send} />
        )
      }
    >
      <View style={styles.group}>
        <Chip label={answered ? '답변 완료' : '미답변'} tone={answered ? 'success' : 'error'} fixed />
        <Chip label={`${data.skillTitle} · ${data.stepOrder}단계 · ${data.equipmentName}`} tone="source" block />
      </View>
      <Card>
        <Txt variant="caption" color={colors.textSecondary}>
          {data.requesterName} · {formatDate(data.createdAt)}
        </Txt>
        <Txt variant="bodyStrong">{data.question}</Txt>
        <Txt variant="caption" color={colors.textSecondary}>
          AI가 승인된 작업 내용에서 답을 찾지 못한 질문이에요.
        </Txt>
      </Card>
      {answered ? (
        <Card style={styles.answer}>
          <Txt variant="caption" color={colors.lime800}>
            내 답변{data.answeredAt ? ` · ${formatDate(data.answeredAt)}` : ''}
          </Txt>
          <Txt variant="body">{data.answer}</Txt>
        </Card>
      ) : (
        <TextField
          label="답변"
          placeholder="업무 수행자에게 해결 방법을 알려 주세요"
          multiline
          value={answer}
          onChangeText={changeAnswer}
        />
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
