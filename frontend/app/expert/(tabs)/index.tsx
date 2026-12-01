import { useCallback, useEffect, useState } from 'react';
import { RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { router, useFocusEffect, useIsFocused } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api, isNetworkError, SkillSummary } from '../../../src/api';
import { POLL_INTERVAL } from '../../../src/api/config';
import { Button } from '../../../src/components/Button';
import { Chip } from '../../../src/components/Chip';
import { ConfirmDialog, EmptyState, InlineBanner, Loading } from '../../../src/components/Feedback';
import { HomeHeader } from '../../../src/components/HomeHeader';
import { Card, ProgressBar } from '../../../src/components/Layout';
import { ActionSheet, CardHeader, EditTextSheet, MenuAction } from '../../../src/components/Menu';
import { toast } from '../../../src/components/Toast';
import { PendingUpload, pendingUploads } from '../../../src/store/local';
import { uploadQueue } from '../../../src/store/uploadQueue';
import { TextLink } from '../../../src/components/TextLink';
import { Txt } from '../../../src/components/Txt';
import { useAsync, useInterval, useRefreshOnFocus } from '../../../src/hooks/useAsync';
import { useOnline } from '../../../src/hooks/useNetwork';
import { STATUS_CHIP } from '../../../src/lib/labels';
import { colors, space, themedStyles } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

/** S-10 내 작업 (전수자 홈): 등록한 작업과 AI 분석 상태 */
export default function MySkillsScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const online = useOnline();
  const { data, error, loading, reload, refresh } = useAsync(() => api.listMySkills(), []);

  // 전송 대기 영상: 업로드 중 앱이 꺼졌거나 [나중에 하기]로 남긴 영상 (UI 설계 2.2)
  const [pending, setPending] = useState<PendingUpload[]>([]);
  const [pendingMenu, setPendingMenu] = useState<PendingUpload | null>(null);
  const [pendingDelete, setPendingDelete] = useState<PendingUpload | null>(null);

  // 다른 화면(등록·승인)에서 돌아오면 다시 불러온다 (처음 열 때는 위 useAsync가 불러온다)
  useRefreshOnFocus(refresh);
  useFocusEffect(
    useCallback(() => {
      pendingUploads.list().then(setPending);
    }, []),
  );

  // 자동 전송: 지금 올리는 영상의 진행률을 카드에 보여 주고, 다 올리면 목록을 새로 불러온다
  const [sending, setSending] = useState(uploadQueue.state().sending);
  useEffect(
    () =>
      uploadQueue.subscribe((e) => {
        setSending(uploadQueue.state().sending);
        pendingUploads.list().then(setPending);
        if (e.type === 'sent') void refresh();
      }),
    [refresh],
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

  // 분석 중인 작업이 있으면 3초마다 상태를 갱신 (로딩 표시 없이).
  // 이 화면이 보일 때만: 검토 화면 등으로 들어가 있으면 그 화면이 따로 갱신한다
  const focused = useIsFocused();
  const analyzing = data?.some((s) => s.status === 'ANALYZING');
  useInterval(
    () => {
      refresh();
    },
    analyzing && online && focused ? POLL_INTERVAL : null,
  );

  // 더보기 메뉴: 이름 수정 · 단계 수정(승인 전) / 단계 보기(승인 후).
  // AI 서버에는 작업 삭제·분석 취소가 없고, 승인된 작업은 고칠 수 없다 (ai/AI_API_GUIDE.md §8-6)
  const [menuFor, setMenuFor] = useState<SkillSummary | null>(null);
  const [renameFor, setRenameFor] = useState<SkillSummary | null>(null);

  const menuActions = (s: SkillSummary): MenuAction[] => {
    if (s.status === 'REVIEW_PENDING') {
      return [
        { label: '작업 이름 수정', icon: 'edit-2', onPress: () => setRenameFor(s) },
        { label: '단계 수정', icon: 'list', onPress: () => router.push(`/expert/review/${s.id}`) },
      ];
    }
    if (s.status === 'APPROVED') return [{ label: '단계 보기', icon: 'list', onPress: () => router.push(`/expert/review/${s.id}`) }];
    if (s.status === 'FAILED') return [{ label: '다시 분석', icon: 'rotate-ccw', onPress: () => router.push(`/expert/review/${s.id}`) }];
    return [];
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
            description="새 작업은 기기에 저장해 두었다가 연결되면 자동으로 올려요."
          />
        ) : null}

        {loading && !data ? <Loading label="작업 목록을 불러오고 있어요" /> : null}

        {error && !data ? (
          <InlineBanner
            title={isNetworkError(error) ? '네트워크 연결이 필요합니다' : '목록을 불러오지 못했어요'}
            action={<Button label="다시 시도" type="secondary" onPress={reload} />}
          />
        ) : null}

        {pending.map((u) => {
          const now = sending?.videoUri === u.videoUri ? sending : null;
          const auto = u.auto === true;
          return (
            // 올리는 중에는 누르거나 메뉴를 열 수 없다 (같은 영상을 두 번 올리지 않게)
            <Card key={u.id} onPress={now ? undefined : () => resume(u)}>
              <CardHeader onMore={now ? undefined : () => setPendingMenu(u)} moreLabel={`${u.title} 더보기`}>
                <Txt variant="bodyStrong" numberOfLines={1}>
                  {u.title}
                </Txt>
              </CardHeader>
              <View style={styles.cardRow}>
                <Chip label={now ? '보내는 중' : '전송 대기'} tone={now ? 'soft' : 'muted'} fixed />
                <View style={styles.cardRight}>
                  {now ? (
                    <Txt variant="caption" color={colors.textSecondary}>
                      {now.progress}%
                    </Txt>
                  ) : auto ? null : (
                    <TextLink label="다시 올리기" color={colors.textSecondary} />
                  )}
                </View>
              </View>
              {now ? <ProgressBar value={now.progress} height={4} /> : null}
              <Txt variant="caption" color={colors.textSecondary}>
                {now
                  ? `연결돼서 자동으로 올리는 중이에요 · ${u.equipmentName}`
                  : auto
                    ? `${online ? '곧 자동으로 올려요' : '연결되면 자동으로 올려요'} · ${u.equipmentName}`
                    : `${u.lastError ? `올리지 못했어요 (${u.lastError})` : '영상을 아직 올리지 못했어요'} · ${u.equipmentName}`}
              </Txt>
            </Card>
          );
        })}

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
            onMore={s.status === 'ANALYZING' ? undefined : () => setMenuFor(s)}
            onRetry={() => router.push(`/expert/review/${s.id}`)}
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
    </SafeAreaView>
  );
}

/** 작업 카드: 표준 카드(안쪽 16 · 간격 8) · 제목 Body-Strong · 상태 칩(105, 텍스트 병기) + 오른쪽 보조 정보 */
function SkillCard({
  skill,
  onPress,
  onMore,
  onRetry,
}: {
  skill: SkillSummary;
  onPress: () => void;
  /** 분석 중에는 메뉴가 없다 */
  onMore?: () => void;
  onRetry: () => void;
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
            // 분석 중: 지금 하는 일 + 진행률
            <Txt variant="caption" color={colors.textSecondary} numberOfLines={1}>
              {[skill.progressMessage, info].filter(Boolean).join(' · ')}
            </Txt>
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
