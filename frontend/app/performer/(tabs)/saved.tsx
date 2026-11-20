import { useCallback, useState } from 'react';
import { FlatList, StyleSheet, View } from 'react-native';
import { router, useFocusEffect } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import { ConfirmDialog, EmptyState } from '../../../src/components/Feedback';
import { HomeHeader } from '../../../src/components/HomeHeader';
import { IconLabel } from '../../../src/components/Icon';
import { Card, SegmentedTabs } from '../../../src/components/Layout';
import { ActionSheet, CardHeader, EditTextSheet, Memo } from '../../../src/components/Menu';
import { TextLink } from '../../../src/components/TextLink';
import { toast } from '../../../src/components/Toast';
import { Txt } from '../../../src/components/Txt';
import { formatDate } from '../../../src/lib/labels';
import { Bookmark, bookmarks, QaRecord, qaRecords } from '../../../src/store/local';
import { colors, space, themedStyles } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

type Tab = 'bookmarks' | 'qa';

/** 더보기 메뉴의 대상: 북마크 한 개 또는 저장한 질문·답변 한 개 */
type Target = { kind: 'bookmark'; item: Bookmark } | { kind: 'qa'; item: QaRecord };

const targetTitle = (t: Target) => (t.kind === 'bookmark' ? `${t.item.stepOrder}단계 · ${t.item.stepTitle}` : t.item.question);

/** S-27 보관함: 북마크 / 질문·답변 (단말 저장, 오프라인에서도 조회) · 내 메모 추가·수정 · 삭제 */
export default function SavedScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const [tab, setTab] = useState<Tab>('bookmarks');
  const [marks, setMarks] = useState<Bookmark[]>([]);
  const [qa, setQa] = useState<QaRecord[]>([]);
  const [menuFor, setMenuFor] = useState<Target | null>(null);
  const [memoFor, setMemoFor] = useState<Target | null>(null);
  const [deleteFor, setDeleteFor] = useState<Target | null>(null);

  const load = useCallback(() => {
    bookmarks.list().then(setMarks);
    qaRecords.list().then(setQa);
  }, []);
  useFocusEffect(load);

  const saveMemo = async (memo: string) => {
    if (!memoFor) return;
    if (memoFor.kind === 'bookmark') await bookmarks.setMemo(memoFor.item.skillId, memoFor.item.stepOrder, memo);
    else await qaRecords.setMemo(memoFor.item.id, memo);
    load();
    toast.show(memo ? '메모를 저장했어요.' : '메모를 지웠어요.');
  };

  const remove = async () => {
    const t = deleteFor;
    setDeleteFor(null);
    if (!t) return;
    if (t.kind === 'bookmark') await bookmarks.remove(t.item.skillId, t.item.stepOrder);
    else await qaRecords.remove(t.item.id);
    load();
    toast.show(t.kind === 'bookmark' ? '북마크를 삭제했어요.' : '질문·답변을 삭제했어요.');
  };

  return (
    <SafeAreaView style={styles.flex} edges={['top']}>
      <HomeHeader title="보관함" />
      <View style={styles.tabs}>
        <SegmentedTabs
          items={[
            { key: 'bookmarks', label: '북마크' },
            { key: 'qa', label: '질문·답변' },
          ]}
          value={tab}
          onChange={setTab}
        />
      </View>

      {tab === 'bookmarks' ? (
        <FlatList
          data={marks}
          keyExtractor={(b) => `${b.skillId}:${b.stepOrder}`}
          contentContainerStyle={styles.list}
          ListEmptyComponent={
            <EmptyState
              offset={128}
              title="아직 북마크한 단계가 없어요"
              description={'아직 저장된 단계가 없어요.\n작업 가이드에서 단계를 북마크해 보세요.'}
            />
          }
          renderItem={({ item }) => (
            <Card
              onPress={() =>
                router.push({
                  pathname: '/performer/lesson/[skillId]',
                  params: { skillId: item.skillId, startStep: String(item.stepOrder), bookmarkTitle: item.stepTitle },
                })
              }
            >
              <CardHeader onMore={() => setMenuFor({ kind: 'bookmark', item })} moreLabel="북마크 더보기">
                <Txt variant="bodyStrong" numberOfLines={1}>
                  {`${String(item.stepOrder).padStart(2, '0')}  ${item.stepTitle}`}
                </Txt>
              </CardHeader>
              <View style={styles.row}>
                <IconLabel
                  icon="bookmark"
                  label={`${item.skillTitle} · ${item.equipmentName}`}
                  color={colors.success}
                  numberOfLines={1}
                  flex
                  style={styles.flex1}
                />
                <TextLink label="다시 보기" color={colors.textSecondary} />
              </View>
              {item.memo ? <Memo text={item.memo} /> : null}
            </Card>
          )}
        />
      ) : (
        <FlatList
          data={qa}
          keyExtractor={(r) => r.id}
          contentContainerStyle={styles.list}
          ListEmptyComponent={
            <EmptyState
              offset={128}
              title="아직 저장한 질문·답변이 없어요"
              description={'AI 답변을 아직 저장하지 않았어요.\n답변을 저장하면 이곳에 표시돼요.'}
            />
          }
          renderItem={({ item }) => (
            <Card onPress={() => router.push(`/performer/qa/${item.id}`)}>
              <CardHeader onMore={() => setMenuFor({ kind: 'qa', item })} moreLabel="질문·답변 더보기">
                <Txt variant="bodyStrong" numberOfLines={1}>
                  Q. {item.question}
                </Txt>
              </CardHeader>
              <Txt variant="bodyS" color={colors.gray700} numberOfLines={2}>
                {item.answer}
              </Txt>
              <Txt variant="caption" color={colors.textSecondary}>
                {item.skillTitle} {item.stepOrder}단계 · {formatDate(item.createdAt)}
              </Txt>
              {item.memo ? <Memo text={item.memo} /> : null}
            </Card>
          )}
        />
      )}

      <ActionSheet
        visible={!!menuFor}
        title={menuFor ? targetTitle(menuFor) : undefined}
        actions={
          menuFor
            ? [
                { label: menuFor.item.memo ? '메모 수정' : '메모 추가', icon: 'edit-3', onPress: () => setMemoFor(menuFor) },
                {
                  label: menuFor.kind === 'bookmark' ? '북마크 삭제' : '질문·답변 삭제',
                  icon: 'trash-2',
                  destructive: true,
                  onPress: () => setDeleteFor(menuFor),
                },
              ]
            : []
        }
        onClose={() => setMenuFor(null)}
      />
      <EditTextSheet
        visible={!!memoFor}
        title={memoFor?.item.memo ? '메모 수정' : '메모 추가'}
        description="나만 보는 메모예요. 비우고 저장하면 메모가 지워져요."
        label="내 메모"
        placeholder="예: 레버를 끝까지 누른 상태에서 빼야 함"
        initial={memoFor?.item.memo ?? ''}
        multiline
        required={false}
        maxLength={200}
        onSave={saveMemo}
        onClose={() => setMemoFor(null)}
      />
      <ConfirmDialog
        visible={!!deleteFor}
        title={deleteFor?.kind === 'bookmark' ? '북마크를 삭제할까요?' : '저장한 질문·답변을 삭제할까요?'}
        description={
          deleteFor?.kind === 'bookmark'
            ? '작업 단계는 그대로이고, 보관함에서만 사라져요. 남긴 메모도 함께 지워져요.'
            : '보관함에서 사라지고 되돌릴 수 없어요. 남긴 메모도 함께 지워져요.'
        }
        confirmLabel="삭제"
        destructive
        onCancel={() => setDeleteFor(null)}
        onConfirm={remove}
      />
    </SafeAreaView>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    flex: { flex: 1, backgroundColor: colors.background },
    flex1: { flex: 1 },
    // 보관함: 탭은 헤더 아래 32 · 목록은 탭 아래 32 · 카드 간격 16
    tabs: { marginTop: space.xl },
    list: { paddingHorizontal: space.screen, paddingTop: space.xl, paddingBottom: space.lg, gap: space.md, flexGrow: 1 },
    row: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  }),
);
