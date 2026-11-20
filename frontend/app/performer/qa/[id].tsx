import { useCallback, useEffect, useState } from 'react';
import { StyleSheet } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { Chip } from '../../../src/components/Chip';
import { ConfirmDialog, EmptyState } from '../../../src/components/Feedback';
import { AppBar, Card, Screen } from '../../../src/components/Layout';
import { ActionSheet, AppBarMore, EditTextSheet, Memo } from '../../../src/components/Menu';
import { TextLink } from '../../../src/components/TextLink';
import { toast } from '../../../src/components/Toast';
import { Txt } from '../../../src/components/Txt';
import { formatDate } from '../../../src/lib/labels';
import { QaRecord, qaRecords } from '../../../src/store/local';
import { colors, space } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

const SOURCE_LABEL = { EXPERT_VIDEO: '전수자 영상', EXPERT_ANSWER: '전수자 답변', MANUAL: '설명서' } as const;

/** S-28 질문·답변 상세 (단말 저장본, 카메라 이미지는 없음) · 내 메모 · 삭제 */
export default function QaDetailScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const [rec, setRec] = useState<QaRecord | null | undefined>(undefined);
  const [menuOpen, setMenuOpen] = useState(false);
  const [memoOpen, setMemoOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);

  const load = useCallback(() => {
    qaRecords.get(id).then(setRec);
  }, [id]);
  useEffect(load, [load]);

  const remove = async () => {
    setDeleteOpen(false);
    await qaRecords.remove(id);
    toast.show('질문·답변을 삭제했어요.');
    router.back();
  };

  return (
    <Screen
      header={<AppBar title="질문·답변" right={rec ? <AppBarMore label="질문·답변 더보기" onPress={() => setMenuOpen(true)} /> : null} />}
    >
      {rec === null ? <EmptyState offset={176} title="기록을 찾을 수 없어요" /> : null}
      {rec ? (
        <>
          <Chip label={`${rec.skillTitle} · ${rec.stepOrder}단계 · ${rec.equipmentName}`} tone="source" block />
          <Card>
            <Txt variant="caption" color={colors.textSecondary}>
              질문 · {formatDate(rec.createdAt)}
            </Txt>
            <Txt variant="bodyStrong">{rec.question}</Txt>
          </Card>
          {/* 질문 시트의 답변 카드와 같은 구성: 출처 칩 · 답변 Body-S (간격 16) */}
          <Card style={styles.answer}>
            <Chip
              label={
                rec.source
                  ? `저장된 답변 · 근거 ${rec.source.stepOrder ? `${rec.source.stepOrder}단계 · ` : ''}${SOURCE_LABEL[rec.source.type]}`
                  : '저장된 답변'
              }
              tone="source"
              block
            />
            <Txt variant="bodyS">{rec.answer}</Txt>
          </Card>
          {rec.memo ? (
            <Memo text={rec.memo} />
          ) : (
            <TextLink label="메모 추가" icon="plus" color={colors.lime800} onPress={() => setMemoOpen(true)} />
          )}
          <Txt variant="caption" color={colors.textSecondary}>
            저장한 답변은 오프라인에서도 볼 수 있어요.
          </Txt>

          <ActionSheet
            visible={menuOpen}
            title={rec.question}
            actions={[
              { label: rec.memo ? '메모 수정' : '메모 추가', icon: 'edit-3', onPress: () => setMemoOpen(true) },
              { label: '질문·답변 삭제', icon: 'trash-2', destructive: true, onPress: () => setDeleteOpen(true) },
            ]}
            onClose={() => setMenuOpen(false)}
          />
          <EditTextSheet
            visible={memoOpen}
            title={rec.memo ? '메모 수정' : '메모 추가'}
            description="나만 보는 메모예요. 비우고 저장하면 메모가 지워져요."
            label="내 메모"
            initial={rec.memo ?? ''}
            multiline
            required={false}
            maxLength={200}
            onSave={async (memo) => {
              await qaRecords.setMemo(id, memo);
              load();
              toast.show(memo ? '메모를 저장했어요.' : '메모를 지웠어요.');
            }}
            onClose={() => setMemoOpen(false)}
          />
          <ConfirmDialog
            visible={deleteOpen}
            title="저장한 질문·답변을 삭제할까요?"
            description="보관함에서 사라지고 되돌릴 수 없어요. 남긴 메모도 함께 지워져요."
            confirmLabel="삭제"
            destructive
            onCancel={() => setDeleteOpen(false)}
            onConfirm={remove}
          />
        </>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  answer: { gap: space.md },
});
