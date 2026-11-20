import { useCallback, useState } from 'react';
import { Alert, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { router, useFocusEffect } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api, errorMessage, isNetworkError, SkillSummary } from '../../../src/api';
import { POLL_INTERVAL } from '../../../src/api/config';
import { Button } from '../../../src/components/Button';
import { Chip } from '../../../src/components/Chip';
import { ConfirmDialog, EmptyState, InlineBanner, Loading } from '../../../src/components/Feedback';
import { HomeHeader } from '../../../src/components/HomeHeader';
import { Card } from '../../../src/components/Layout';
import { ActionSheet, CardHeader, EditTextSheet, MenuAction } from '../../../src/components/Menu';
import { toast } from '../../../src/components/Toast';
import { PendingUpload, pendingUploads } from '../../../src/store/local';
import { TextLink } from '../../../src/components/TextLink';
import { Txt } from '../../../src/components/Txt';
import { useAsync, useInterval } from '../../../src/hooks/useAsync';
import { useOnline } from '../../../src/hooks/useNetwork';
import { STATUS_CHIP } from '../../../src/lib/labels';
import { colors, space, themedStyles } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

/** S-10 내 작업 (전수자 홈): 등록한 작업과 AI 분석 상태 */
export default function MySkillsScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const online = useOnline();
  const { data, error, loading, reload, setData } = useAsync(() => api.listMySkills(), []);

  // 전송 대기 영상: 업로드 중 앱이 꺼졌거나 [나중에 하기]로 남긴 영상 (UI 설계 2.2)
  const [pending, setPending] = useState<PendingUpload[]>([]);
  const [pendingMenu, setPendingMenu] = useState<PendingUpload | null>(null);
  const [pendingDelete, setPendingDelete] = useState<PendingUpload | null>(null);

  // 다른 화면(등록·승인)에서 돌아오면 다시 불러온다
  useFocusEffect(
    useCallback(() => {
      api
        .listMySkills()
        .then(setData)
        .catch(() => undefined);
      pendingUploads.list().then(setPending);
    }, [setData]),
  );

  const resume = (u: PendingUpload) =>
    router.push({
      pathname: '/expert/confirm',
      params: {
        title: u.title,
        equipmentId: u.equipmentId,
        equipmentName: u.equipmentName,
        videoUri: u.videoUri,
        durationSec: u.durationSec,
        source: u.source ?? 'camera',
      },
    });

  // 분석 중인 작업이 있으면 3초마다 상태를 갱신 (로딩 표시 없이)
  const analyzing = data?.some((s) => s.status === 'ANALYZING');
  useInterval(
    () => {
      api
        .listMySkills()
        .then(setData)
        .catch(() => undefined);
    },
    analyzing && online ? POLL_INTERVAL : null,
  );

  // 더보기 메뉴: 이름 수정 · 단계 수정 · 삭제
  const [menuFor, setMenuFor] = useState<SkillSummary | null>(null);
  const [renameFor, setRenameFor] = useState<SkillSummary | null>(null);
  const [deleteFor, setDeleteFor] = useState<SkillSummary | null>(null);
  const [deleting, setDeleting] = useState(false);
  const refresh = () =>
    api
      .listMySkills()
      .then(setData)
      .catch(() => undefined);

  const remove = async () => {
    // 처리 중에 [삭제]를 한 번 더 눌러도 요청은 한 번만
    if (!deleteFor || deleting) return;
    setDeleting(true);
    try {
      await api.deleteSkill(deleteFor.id);
      setData((data ?? []).filter((s) => s.id !== deleteFor.id));
      toast.show(deleteFor.status === 'ANALYZING' ? '분석을 취소했어요.' : '작업을 삭제했어요.');
    } catch (e) {
      Alert.alert('삭제하지 못했어요', errorMessage(e));
    } finally {
      setDeleting(false);
      setDeleteFor(null);
    }
  };

  const menuActions = (s: SkillSummary): MenuAction[] => {
    const actions: MenuAction[] = [{ label: '작업 이름 수정', icon: 'edit-2', onPress: () => setRenameFor(s) }];
    if (s.status === 'REVIEW_PENDING' || s.status === 'APPROVED') {
      actions.push({ label: '단계 수정', icon: 'list', onPress: () => router.push(`/expert/review/${s.id}`) });
    }
    // 분석 중에는 '분석 취소' (NFR-P05): 서버 분석을 멈추고 작업을 지운다
    actions.push(
      s.status === 'ANALYZING'
        ? { label: '분석 취소', icon: 'x-circle', destructive: true, onPress: () => setDeleteFor(s) }
        : { label: '작업 삭제', icon: 'trash-2', destructive: true, onPress: () => setDeleteFor(s) },
    );
    return actions;
  };

  const open = (s: SkillSummary) => {
    if (s.status === 'ANALYZING') return;
    router.push(`/expert/review/${s.id}`);
  };

  return (
    <SafeAreaView style={styles.flex} edges={['top']}>
      <HomeHeader title="내 작업" isHome />
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={<RefreshControl refreshing={loading && !!data} onRefresh={reload} />}
      >
        {!online ? (
          <InlineBanner
            tone="offline"
            title="오프라인 · 연결되면 상태가 갱신돼요"
            description="새 작업 등록과 AI 분석은 네트워크가 필요해요."
          />
        ) : null}

        {loading && !data ? <Loading label="작업 목록을 불러오고 있어요" /> : null}

        {error && !data ? (
          <InlineBanner
            title={isNetworkError(error) ? '네트워크 연결이 필요합니다' : '목록을 불러오지 못했어요'}
            action={<Button label="다시 시도" type="secondary" onPress={reload} />}
          />
        ) : null}

        {pending.map((u) => (
          <Card key={u.id} onPress={() => resume(u)}>
            <CardHeader onMore={() => setPendingMenu(u)} moreLabel={`${u.title} 더보기`}>
              <Txt variant="bodyStrong" numberOfLines={1}>
                {u.title}
              </Txt>
            </CardHeader>
            <View style={styles.cardRow}>
              <Chip label="전송 대기" tone="muted" fixed />
              <View style={styles.cardRight}>
                <TextLink label="다시 올리기" color={colors.textSecondary} />
              </View>
            </View>
            <Txt variant="caption" color={colors.textSecondary}>
              영상을 아직 올리지 못했어요 · {u.equipmentName}
            </Txt>
          </Card>
        ))}

        {data && data.length === 0 && pending.length === 0 ? (
          <EmptyState
            offset={208}
            title="아직 등록한 작업이 없어요"
            description={'새 작업을 시작해 작업을 등록하면\n이곳에서 확인할 수 있어요.'}
            action={<Button label="새 작업 시작" onPress={() => router.navigate('/expert/new')} />}
          />
        ) : null}

        {/* Figma 'AI 분석 중': 분석 중인 작업이 있을 때만 맨 위 요약과 아래 안내 두 줄 */}
        {analyzing && data ? (
          <Txt variant="caption" color={colors.textSecondary}>
            전체 작업 {data.length} · 분석 중 {data.filter((s) => s.status === 'ANALYZING').length}
          </Txt>
        ) : null}

        {data?.map((s) => (
          <SkillCard
            key={s.id}
            skill={s}
            onPress={() => open(s)}
            onMore={() => setMenuFor(s)}
            onRetry={() => router.push(`/expert/review/${s.id}`)}
            onCancel={() => setDeleteFor(s)}
          />
        ))}

        {analyzing ? (
          <View style={styles.hint}>
            <Txt variant="caption" color={colors.textSecondary} center>
              작업 절차를 생성하고 있어요
            </Txt>
            <Txt variant="caption" color={colors.textSecondary} center>
              분석이 끝나면 검토 대기로 바뀌어요.
            </Txt>
          </View>
        ) : null}
      </ScrollView>

      <ActionSheet
        visible={!!menuFor}
        title={menuFor?.title}
        actions={menuFor ? menuActions(menuFor) : []}
        onClose={() => setMenuFor(null)}
      />
      <EditTextSheet
        visible={!!renameFor}
        title="작업 이름 수정"
        description="이름만 바뀌고 단계와 승인 상태는 그대로예요."
        label="작업 이름"
        initial={renameFor?.title ?? ''}
        maxLength={40}
        onSave={async (title) => {
          if (!renameFor) return;
          await api.renameSkill(renameFor.id, title);
          await refresh();
          toast.show('작업 이름을 바꿨어요.');
        }}
        onClose={() => setRenameFor(null)}
      />
      <ActionSheet
        visible={!!pendingMenu}
        title={pendingMenu?.title}
        actions={
          pendingMenu
            ? [
                { label: '다시 올리기', icon: 'upload', onPress: () => resume(pendingMenu) },
                { label: '영상 삭제', icon: 'trash-2', destructive: true, onPress: () => setPendingDelete(pendingMenu) },
              ]
            : []
        }
        onClose={() => setPendingMenu(null)}
      />
      <ConfirmDialog
        visible={!!pendingDelete}
        title="올리지 않은 영상을 삭제할까요?"
        description="목록에서 사라지고 다시 올릴 수 없어요. 삭제한 영상은 되돌릴 수 없어요."
        confirmLabel="삭제"
        destructive
        onCancel={() => setPendingDelete(null)}
        onConfirm={async () => {
          const u = pendingDelete;
          setPendingDelete(null);
          if (!u) return;
          await pendingUploads.remove(u.videoUri);
          setPending(await pendingUploads.list());
          toast.show('영상을 삭제했어요.');
        }}
      />
      <ConfirmDialog
        visible={!!deleteFor}
        title={deleteFor?.status === 'ANALYZING' ? 'AI 분석을 취소할까요?' : '이 작업을 삭제할까요?'}
        description={
          deleteFor?.status === 'ANALYZING'
            ? '분석을 멈추고 등록한 영상과 작업을 지워요. 다시 하려면 새로 등록해야 해요.'
            : deleteFor?.status === 'APPROVED'
              ? '영상과 단계가 모두 지워지고, 업무 수행자도 더 이상 이 작업을 볼 수 없어요. 삭제한 작업은 되돌릴 수 없어요.'
              : '영상과 단계가 모두 지워져요. 삭제한 작업은 되돌릴 수 없어요.'
        }
        confirmLabel={deleting ? '처리 중…' : deleteFor?.status === 'ANALYZING' ? '분석 취소' : '삭제'}
        cancelLabel={deleteFor?.status === 'ANALYZING' ? '계속 분석' : '취소'}
        destructive
        onCancel={() => setDeleteFor(null)}
        onConfirm={remove}
      />
    </SafeAreaView>
  );
}

/** 작업 카드: 표준 카드(안쪽 16 · 간격 8) · 제목 Body-Strong · 상태 칩(105, 텍스트 병기) + 오른쪽 보조 정보 */
function SkillCard({
  skill,
  onPress,
  onMore,
  onRetry,
  onCancel,
}: {
  skill: SkillSummary;
  onPress: () => void;
  onMore: () => void;
  onRetry: () => void;
  onCancel: () => void;
}) {
  const chip = STATUS_CHIP[skill.status];
  const info =
    skill.status === 'ANALYZING'
      ? skill.progress != null
        ? `${skill.progress}%`
        : ''
      : skill.status === 'UPLOADING'
        ? ''
        : `${skill.stepCount}단계`;
  return (
    <Card onPress={onPress}>
      <CardHeader onMore={onMore} moreLabel={`${skill.title} 더보기`}>
        <Txt variant="bodyStrong" numberOfLines={1}>
          {skill.title}
        </Txt>
      </CardHeader>
      <View style={styles.cardRow}>
        <Chip label={chip.label} tone={chip.tone} fixed />
        <View style={styles.cardRight}>
          {skill.status === 'FAILED' ? (
            <TextLink label="다시 분석" color={colors.textSecondary} onPress={onRetry} />
          ) : skill.status === 'ANALYZING' ? (
            // 분석 대기 중: 진행률 + [분석 취소] (NFR-P05)
            <View style={styles.inline}>
              <Txt variant="caption" color={colors.textSecondary}>
                {info}
              </Txt>
              <TextLink label="분석 취소" icon="x" color={colors.textSecondary} onPress={onCancel} />
            </View>
          ) : (
            <Txt variant="caption" color={colors.textSecondary}>
              {info}
            </Txt>
          )}
        </View>
      </View>
    </Card>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    flex: { flex: 1, backgroundColor: colors.background },
    // 헤더 아래 32 · 좌우 20 · 카드 간격 16
    content: { paddingHorizontal: space.screen, paddingTop: space.xl, paddingBottom: space.lg, gap: space.md, flexGrow: 1 },
    cardRow: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
    cardRight: { flex: 1, alignItems: 'flex-end' },
    hint: { gap: space.xxs, paddingTop: space.xs },
    inline: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  }),
);
