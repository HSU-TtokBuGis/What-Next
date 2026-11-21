import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, StyleSheet, View } from 'react-native';
import { router, useFocusEffect, useIsFocused, useLocalSearchParams, useNavigation } from 'expo-router';
import { api, errorMessage, isNetworkError, Skill } from '../../../src/api';
import { POLL_INTERVAL } from '../../../src/api/config';
import { Button } from '../../../src/components/Button';
import { Chip } from '../../../src/components/Chip';
import { ConfirmDialog, FullBlockError, InlineBanner, Loading } from '../../../src/components/Feedback';
import { AppBar, ProgressBar, Screen } from '../../../src/components/Layout';
import { editFromForm, formFromStep, MissingStepCard, StepForm } from '../../../src/components/MissingStepCard';
import { StepCard } from '../../../src/components/StepCard';
import { Txt } from '../../../src/components/Txt';
import { useAsync, useInterval } from '../../../src/hooks/useAsync';
import { useOnline } from '../../../src/hooks/useNetwork';
import { FAILURE, FAILURE_KEEP } from '../../../src/lib/labels';
import { DRAFT_KEYS, drafts } from '../../../src/store/local';
import { colors, space } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

/** S-14 AI 초안 검토 → S-15 단계 편집 / S-16 승인 확인 */
export default function ReviewScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const online = useOnline();
  const { data: skill, error, loading, reload, setData } = useAsync(() => api.getSkill(id), [id]);
  const [confirm, setConfirm] = useState(false);
  const [approving, setApproving] = useState(false);
  const [busy, setBusy] = useState(false);
  const [draftOrders, setDraftOrders] = useState<number[]>([]);
  const [loadedAt, setLoadedAt] = useState<Date | null>(null);
  const [offlineRetry, setOfflineRetry] = useState(false);
  // 단계 설명이 빈 단계를 검토 화면에서 바로 채우는 입력값 (단계 편집 화면과 같은 임시 저장 키)
  const [edits, setEdits] = useState<Record<number, StepForm>>({});
  const [savingEdits, setSavingEdits] = useState(false);
  const [leaveOpen, setLeaveOpen] = useState(false);
  const pendingLeave = useRef<any>(null);
  const leaving = useRef(false);
  const navigation = useNavigation();

  // 편집 화면에서 돌아오면 최신 초안과 임시 저장 여부를 다시 읽는다
  useFocusEffect(
    useCallback(() => {
      api
        .getSkill(id)
        .then(async (s) => {
          setData(s);
          setLoadedAt(new Date());
          const found: number[] = [];
          for (const st of s.steps) {
            if (await drafts.get(DRAFT_KEYS.editStep(id, String(st.order)))) found.push(st.order);
          }
          setDraftOrders(found);
        })
        .catch(() => undefined);
    }, [id, setData]),
  );

  // 빈 단계는 임시 저장된 입력이 있으면 그것으로, 없으면 현재 값으로 채운다
  const loadEdits = useCallback(
    async (s: Skill) => {
      const next: Record<number, StepForm> = {};
      for (const st of s.steps.filter((x) => !x.instruction.trim())) {
        const saved = await drafts.get(DRAFT_KEYS.editStep(id, String(st.order)));
        next[st.order] = saved ? (JSON.parse(saved) as StepForm) : formFromStep(st);
      }
      setEdits(next);
    },
    [id],
  );
  useEffect(() => {
    if (skill) loadEdits(skill);
  }, [skill, loadEdits]);

  const changeEdit = (order: number, patch: Partial<StepForm>) => {
    setEdits((all) => {
      const next = { ...all, [order]: { ...all[order], ...patch } };
      drafts.set(DRAFT_KEYS.editStep(id, String(order)), JSON.stringify(next[order]));
      return next;
    });
  };

  const missingSteps = skill ? skill.steps.filter((x) => !x.instruction.trim()) : [];
  const editsFilled = missingSteps.every((st) => (edits[st.order]?.instruction ?? '').trim());

  // Figma 2.5-05: 빈 단계가 남은 채 승인하지 않고 나가려 하면 확인 (입력 내용은 임시 저장)
  useEffect(() => {
    const sub = (navigation as any).addListener('beforeRemove', (e: any) => {
      if (leaving.current || !skill || skill.status === 'APPROVED' || missingSteps.length === 0) return;
      e.preventDefault();
      pendingLeave.current = e.data.action;
      setLeaveOpen(true);
    });
    return sub;
  }, [navigation, skill, missingSteps.length]);

  /** 검토 화면에서 채운 빈 단계를 저장한 뒤 승인 확인으로 */
  const saveEditsThenConfirm = async () => {
    if (!skill) return;
    setSavingEdits(true);
    try {
      const changes: Record<string, ReturnType<typeof editFromForm>> = {};
      for (const st of skill.steps) {
        const f = edits[st.order];
        if (f) changes[st.stepId] = editFromForm(st, f);
      }
      const updated = await api.editSteps(id, changes);
      for (const st of missingSteps) await drafts.clear(DRAFT_KEYS.editStep(id, String(st.order)));
      setData(updated);
      setConfirm(true);
    } catch (e) {
      Alert.alert('저장하지 못했어요', `${errorMessage(e)}\n입력한 내용은 기기에 임시 저장돼요.`);
    } finally {
      setSavingEdits(false);
    }
  };

  // 분석 중이면 3초마다 갱신 (단계 편집 화면으로 들어가 있는 동안은 쉰다)
  const focused = useIsFocused();
  useInterval(
    () => {
      api
        .getSkill(id)
        .then(setData)
        .catch(() => undefined);
    },
    skill?.status === 'ANALYZING' && online && focused ? POLL_INTERVAL : null,
  );

  const approve = async () => {
    setConfirm(false);
    setApproving(true);
    try {
      await api.approveSkill(id);
      Alert.alert('승인했어요', '업무 수행자가 이제 이 작업을 레슨으로 따라 할 수 있어요.');
      router.back();
    } catch (e) {
      Alert.alert('승인하지 못했어요', errorMessage(e));
    } finally {
      setApproving(false);
    }
  };

  const reanalyze = async () => {
    if (!online) {
      setOfflineRetry(true);
      return;
    }
    setOfflineRetry(false);
    setBusy(true);
    try {
      await api.reanalyzeSkill(id);
      await reload();
    } catch (e) {
      Alert.alert('다시 분석하지 못했어요', errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  if (loading && !skill) {
    return (
      <Screen header={<AppBar title="초안 검토" />}>
        <Loading label="초안을 불러오고 있어요" />
      </Screen>
    );
  }

  if (error && !skill) {
    return (
      <Screen scroll={false} header={<AppBar title="초안 검토" />}>
        <FullBlockError
          icon={isNetworkError(error) ? 'wifi-off' : 'alert-circle'}
          title={isNetworkError(error) ? '네트워크 연결이 필요합니다' : '초안을 불러오지 못했어요'}
          description={errorMessage(error)}
          primary={{ label: '다시 시도', onPress: reload }}
        />
      </Screen>
    );
  }
  if (!skill) return null;

  if (skill.status === 'ANALYZING') {
    return (
      <Screen header={<AppBar title="초안 검토" />}>
        <View style={styles.analyzing}>
          <Txt variant="heading" center>
            AI가 작업 단계를 정리하고 있어요
          </Txt>
          <ProgressBar value={skill.progress ?? 10} />
          <Txt variant="bodyS" color={colors.gray700} center>
            {[skill.progressMessage, skill.progress != null ? `${skill.progress}%` : null].filter(Boolean).join(' · ')}
            {'\n'}화면을 떠나도 분석은 계속돼요.
          </Txt>
        </View>
      </Screen>
    );
  }

  if (skill.status === 'FAILED') {
    const f = FAILURE[skill.failureReason ?? 'UNKNOWN'];
    return (
      <Screen scroll={false} header={<AppBar title={offlineRetry ? '초안 검토' : '촬영 확인·등록'} />}>
        <Chip label={[skill.title, skill.equipment.name].filter(Boolean).join(' · ')} tone="source" block />
        {offlineRetry ? (
          // FR02-E2 오프라인 분석 요청
          <FullBlockError
            title="AI 분석에는 인터넷 연결이 필요해요"
            description={'연결된 뒤 다시 분석하기를 눌러 주세요.\n영상은 저장돼 있어요.'}
            primary={{ label: '다시 분석하기', onPress: reanalyze }}
            secondary={{ label: '이전 화면으로', onPress: () => router.back() }}
          />
        ) : (
          // FR02-E1 분석 실패 (원인 ①②③)
          <FullBlockError
            title={f.title}
            description={`${f.guide}\n\n${FAILURE_KEEP}`}
            primary={{ label: busy ? '요청 중…' : '다시 분석하기', onPress: reanalyze }}
            secondary={{ label: '다시 촬영하기', onPress: () => router.navigate('/expert/new') }}
          />
        )}
      </Screen>
    );
  }

  const approved = skill.status === 'APPROVED';
  const missing = skill.steps.some((s) => !s.instruction.trim());
  const warnings = skill.steps.filter((s) => s.warning).length;
  const tips = skill.steps.filter((s) => s.expertTip).length;
  // 완료 기준 경고(서버가 계산한 VIEWPOINT · MULTI)가 남은 단계
  const warnedSteps = skill.steps.filter((s) => s.lint.length > 0);
  const warned = warnedSteps[0];
  const warnedCount = warnedSteps.length;
  const editStep = (order: number) => router.push({ pathname: '/expert/edit-step', params: { id, order: String(order) } });

  return (
    <Screen
      header={<AppBar title={approved ? '승인된 작업' : '초안 검토'} />}
      footer={
        approved ? null : missing ? (
          // Figma 4.2-03: 빈 단계 설명을 채워야 승인할 수 있다
          <Button label="승인" disabled={!editsFilled || !online} loading={savingEdits} onPress={saveEditsThenConfirm} />
        ) : warned ? (
          // Figma: 완료 기준 경고가 있으면 수정부터
          <Button label="완료 기준 수정하기" onPress={() => editStep(warned.order)} />
        ) : (
          <Button label="승인하기" disabled={missing || !online} loading={approving} onPress={() => setConfirm(true)} />
        )
      }
    >
      {/* 머리 묶음: 출처 칩 · 제목 (간격 8) */}
      <View style={styles.group}>
        <Chip label={[skill.title, skill.equipment.name].filter(Boolean).join(' · ')} tone="source" block />
        <View style={styles.titleRow}>
          <Txt variant="title" style={{ flex: 1 }}>
            {approved ? '작업 단계' : 'AI가 정리한 작업 단계'}
          </Txt>
          {approved ? <Chip label="승인됨" tone="success" fixed /> : null}
        </View>
      </View>

      {/* AI 서버 규칙: 승인된 작업은 읽기 전용 (고치려면 새로 등록) */}
      {approved ? (
        <InlineBanner
          tone="info"
          title="승인된 작업이에요"
          description="업무 수행자가 레슨으로 따라 하고 있어요. 승인된 작업은 고칠 수 없어요."
        />
      ) : null}

      {/* 승인을 막는 검증 오류 (서버) */}
      {!approved && skill.validationErrors.length ? (
        <InlineBanner title="고쳐야 승인할 수 있어요" description={skill.validationErrors.slice(0, 3).join('\n')} />
      ) : null}

      {!online ? (
        <InlineBanner
          tone="offline"
          title={`오프라인 · 마지막 불러옴 ${loadedAt ? `${String(loadedAt.getHours()).padStart(2, '0')}:${String(loadedAt.getMinutes()).padStart(2, '0')}` : ''}`}
          description="승인은 연결된 뒤에 할 수 있어요."
        />
      ) : null}

      {/* Figma 4.2-03: 누락 설명 요약 — 오류 패턴 B(인라인 카드) */}
      {missing ? (
        <InlineBanner title="설명이 비어 있어요" description="빈 단계 설명을 채우면 승인할 수 있어요. 입력한 다른 내용은 그대로예요." />
      ) : null}

      {/* 단계 카드 목록: 카드 간격 16 + 요약 Caption */}
      <View style={styles.list}>
        {skill.steps.map((st) =>
          !approved && !st.instruction.trim() && edits[st.order] ? (
            <MissingStepCard key={`edit-${st.order}`} step={st} form={edits[st.order]} onChange={(p) => changeEdit(st.order, p)} />
          ) : (
            <StepCard
              key={`${st.order}-${st.instruction}`}
              step={st}
              hasDraft={draftOrders.includes(st.order)}
              onPress={approved ? undefined : () => editStep(st.order)}
            />
          ),
        )}
        <Txt variant="caption" color={!missing && warnedCount ? colors.error : colors.textSecondary}>
          {missing
            ? `${skill.steps.length}단계 · 단계 설명 확인 필요`
            : warnedCount
              ? `${skill.steps.length}단계 · 완료 기준 ${warnedCount}개를 수정해 주세요`
              : `${skill.steps.length}단계 · 주의 ${warnings} · TIP ${tips}`}
        </Txt>
      </View>

      <ConfirmDialog
        visible={leaveOpen}
        title="승인하지 않고 나갈까요?"
        description={'입력한 내용은 임시 저장돼요.\n계속 작성하면 빈 칸을 채울 수 있어요.'}
        cancelLabel="계속 작성"
        confirmLabel="나가기"
        onCancel={() => setLeaveOpen(false)}
        onConfirm={() => {
          setLeaveOpen(false);
          const action = pendingLeave.current;
          pendingLeave.current = null;
          leaving.current = true;
          if (action) (navigation as any).dispatch(action);
        }}
      />

      <ConfirmDialog
        visible={confirm}
        title="이 작업을 승인할까요?"
        description={
          'AI가 확인하는 단계의 완료 기준을 모두 확인했다는 뜻이에요.\n승인하면 업무 수행자가 바로 레슨으로 따라 할 수 있고, 승인한 작업은 더 고칠 수 없어요.'
        }
        confirmLabel="승인하기"
        onCancel={() => setConfirm(false)}
        onConfirm={approve}
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  analyzing: { flex: 1, minHeight: 400, justifyContent: 'center', gap: space.md },
  group: { gap: space.xs },
  titleRow: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  list: { gap: space.md },
});
