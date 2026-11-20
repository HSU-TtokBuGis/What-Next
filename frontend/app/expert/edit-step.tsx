import { useEffect, useRef, useState } from 'react';
import { Alert, StyleSheet, Switch, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { api, errorMessage, Skill, Step } from '../../src/api';
import { Button } from '../../src/components/Button';
import { ConfirmDialog, InlineBanner, Loading } from '../../src/components/Feedback';
import { AppBar, Screen } from '../../src/components/Layout';
import { TextField } from '../../src/components/TextField';
import { toast } from '../../src/components/Toast';
import { Txt } from '../../src/components/Txt';
import { criteriaWarnings } from '../../src/lib/criteria';
import { DRAFT_KEYS, drafts } from '../../src/store/local';
import { colors, space } from '../../src/theme/tokens';
import { useTheme } from '../../src/theme/theme';

const EMPTY_STEP: Step = {
  order: 0,
  instruction: '',
  description: null,
  warning: null,
  expertTip: null,
  visualTarget: null,
  visualCheck: { enabled: false, expectedState: null },
  needsReview: false,
  reviewNotes: [],
  clip: null,
  beforeImageUrl: null,
  afterImageUrl: null,
};

type Form = {
  instruction: string;
  description: string;
  warning: string;
  tip: string;
  checkOn: boolean;
  expected: string;
  /** Visual Target: 해보기에서 봐야 할 대상 (선택) */
  target?: string;
};

const fromStep = (st: Step): Form => ({
  instruction: st.instruction,
  description: st.description ?? '',
  warning: st.warning ?? '',
  tip: st.expertTip ?? '',
  checkOn: st.visualCheck.enabled,
  expected: st.visualCheck.expectedState ?? '',
  target: st.visualTarget ?? '',
});

const orNull = (s: string) => (s.trim() ? s.trim() : null);

/**
 * S-15 단계 편집: 필수(단계 제목)는 비면 저장·승인을 막고, 선택(주의·TIP)은 비워 둘 수 있다.
 * 입력할 때마다 기기에 임시 저장 → 뒤로 가도 잃지 않고, 다시 열면 복원된다 (UI 설계 2.3).
 */
export default function EditStepScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const { id, order } = useLocalSearchParams<{ id: string; order: string }>();
  const isNew = order === 'new';
  const draftKey = DRAFT_KEYS.editStep(id, order);
  const [skill, setSkill] = useState<Skill | null>(null);
  const [form, setForm] = useState<Form>(fromStep(EMPTY_STEP));
  const [restored, setRestored] = useState(false);
  const [saving, setSaving] = useState(false);
  const [touched, setTouched] = useState(false);
  const [removeOpen, setRemoveOpen] = useState(false);
  const [removing, setRemoving] = useState(false);
  const dirty = useRef(false);
  const done = useRef(false);

  // 저장하지 않고 나가면 내용은 기기에 남아 있고, 앞 화면에 스낵바로 알린다 (Figma 2.5-03)
  useEffect(
    () => () => {
      if (dirty.current && !done.current) toast.show('수정 내용을 임시 저장했어요.');
    },
    [],
  );

  useEffect(() => {
    (async () => {
      try {
        const s = await api.getSkill(id);
        setSkill(s);
        const st = s.steps.find((x) => String(x.order) === order);
        const saved = await drafts.get(draftKey);
        if (saved) {
          // 예전 임시 저장본에 없는 칸은 원래 단계 값으로 채운다
          setForm({ ...fromStep(st ?? EMPTY_STEP), ...(JSON.parse(saved) as Partial<Form>) });
          setRestored(true);
        } else if (st) {
          setForm(fromStep(st));
        }
      } catch (e) {
        Alert.alert('단계를 불러오지 못했어요', errorMessage(e), [{ text: '확인', onPress: () => router.back() }]);
      }
    })();
  }, [id, order, draftKey]);

  const update = (patch: Partial<Form>) => {
    setForm((f) => {
      const next = { ...f, ...patch };
      dirty.current = true;
      drafts.set(draftKey, JSON.stringify(next));
      return next;
    });
  };

  // 승인된 작업을 고치면 검토 대기로 돌아간다 → 저장 전에 한 번 확인
  const [reapproveOpen, setReapproveOpen] = useState(false);
  const approved = skill?.status === 'APPROVED';
  const requestSave = () => {
    setTouched(true);
    if (!skill || !form.instruction.trim()) return;
    if (approved) setReapproveOpen(true);
    else save();
  };
  const requestRemove = () => setRemoveOpen(true);

  const save = async () => {
    setReapproveOpen(false);
    setTouched(true);
    if (!skill || !form.instruction.trim()) return;
    const edited: Step = {
      ...(skill.steps.find((x) => String(x.order) === order) ?? EMPTY_STEP),
      instruction: form.instruction.trim(),
      description: orNull(form.description),
      warning: orNull(form.warning),
      expertTip: orNull(form.tip),
      visualTarget: orNull(form.target ?? ''),
      visualCheck: { enabled: form.checkOn && !!form.expected.trim(), expectedState: form.checkOn ? orNull(form.expected) : null },
      needsReview: false,
      reviewNotes: [],
    };
    const steps = isNew
      ? [...skill.steps, { ...edited, order: skill.steps.length + 1 }]
      : skill.steps.map((s) => (String(s.order) === order ? edited : s));
    setSaving(true);
    try {
      await api.updateSteps(id, steps);
      await drafts.clear(draftKey);
      done.current = true;
      router.back();
    } catch (e) {
      Alert.alert('저장하지 못했어요', `${errorMessage(e)}\n입력한 내용은 기기에 임시 저장되어 있어요.`);
    } finally {
      setSaving(false);
    }
  };

  // 단계 삭제: 되돌릴 수 없는 동작이라 확인 다이얼로그(안전한 [취소]를 채운 버튼)로 한 번 더 묻는다
  const remove = async () => {
    setRemoveOpen(false);
    if (!skill || removing) return;
    setRemoving(true);
    try {
      await api.updateSteps(
        id,
        skill.steps.filter((s) => String(s.order) !== order),
      );
      await drafts.clear(draftKey);
      // 뒤 단계 번호가 하나씩 당겨지므로, 그 단계들의 임시 저장 내용도 같은 단계를 따라가게 옮긴다
      const removed = Number(order);
      for (const st of [...skill.steps].sort((a, b) => a.order - b.order)) {
        if (st.order <= removed) continue;
        const from = DRAFT_KEYS.editStep(id, String(st.order));
        const saved = await drafts.get(from);
        await drafts.clear(from);
        if (saved) await drafts.set(DRAFT_KEYS.editStep(id, String(st.order - 1)), saved);
      }
      done.current = true;
      router.back();
    } catch (e) {
      Alert.alert('삭제하지 못했어요', errorMessage(e));
    } finally {
      setRemoving(false);
    }
  };

  const discardDraft = async () => {
    await drafts.clear(draftKey);
    dirty.current = false;
    const st = skill?.steps.find((x) => String(x.order) === order);
    setForm(fromStep(st ?? EMPTY_STEP));
    setRestored(false);
  };

  if (!skill) {
    return (
      <Screen header={<AppBar title="단계 편집" />}>
        <Loading />
      </Screen>
    );
  }

  const warnings = form.checkOn ? criteriaWarnings(form.expected) : [];

  return (
    <Screen
      header={<AppBar title={isNew ? '단계 추가' : `${order}단계 편집`} />}
      footer={
        <>
          <Button label="저장하기" loading={saving} onPress={requestSave} />
          {!isNew ? <Button label="이 단계 삭제" type="ghost" loading={removing} onPress={requestRemove} /> : null}
        </>
      }
    >
      {restored ? (
        <InlineBanner
          tone="info"
          icon="save"
          title="임시 저장된 수정 내용을 불러왔어요"
          description="저장하기를 눌러야 작업에 반영돼요."
          action={<Button label="원래 내용으로 되돌리기" type="ghost" onPress={discardDraft} />}
        />
      ) : null}

      {/* 단계 내용: 입력창(라벨 Caption + H52) 사이 16 */}
      <View style={styles.section}>
        <TextField
          label="단계 설명 (필수)"
          placeholder="예: 레버를 천천히 눌러 주세요"
          value={form.instruction}
          onChangeText={(t) => update({ instruction: t })}
          status={touched && !form.instruction.trim() ? 'error' : 'default'}
          helper={touched && !form.instruction.trim() ? '단계 설명을 입력해 주세요' : undefined}
        />
        <TextField
          label="자세한 설명 (선택)"
          placeholder="어떻게 하는지 자세히 적어 주세요"
          value={form.description}
          onChangeText={(t) => update({ description: t })}
          multiline
        />
        <TextField
          label="주의사항 (선택)"
          placeholder="없음 · 직접 작성"
          value={form.warning}
          onChangeText={(t) => update({ warning: t })}
          multiline
        />
        <TextField label="TIP (선택)" placeholder="없음 · 직접 작성" value={form.tip} onChangeText={(t) => update({ tip: t })} multiline />
      </View>

      {/* 완료 기준 */}
      <View style={styles.section}>
        {/* Visual Target (AI 초안 후보를 전수자가 확인·수정) */}
        <TextField
          label="봐야 할 대상 (선택)"
          placeholder="예: 노즐 옆 레버"
          value={form.target ?? ''}
          onChangeText={(t) => update({ target: t })}
          helper="레슨 해보기 화면의 위치 표시에 이 이름이 나와요."
        />
        <View style={styles.switchRow}>
          <View style={{ flex: 1, gap: space.xxs }}>
            <Txt variant="bodyStrong">완료 기준 사용</Txt>
            <Txt variant="caption" color={colors.textSecondary}>
              레슨에서 AI가 이 상태를 보고 단계를 마쳤는지 확인해요.
            </Txt>
          </View>
          <Switch
            value={form.checkOn}
            onValueChange={(v) => update({ checkOn: v })}
            trackColor={{ true: colors.lime600, false: colors.gray200 }}
          />
        </View>
        {form.checkOn ? (
          <TextField
            label="완료 기준"
            placeholder="예: 레버가 끝까지 눌려 있음"
            value={form.expected}
            onChangeText={(t) => update({ expected: t })}
            status={warnings.length ? 'error' : 'default'}
            helper={warnings.length ? warnings.map((w) => w.message).join('\n') : '화면에 보이는 한 가지 상태로 적어 주세요.'}
          />
        ) : null}
      </View>

      <ConfirmDialog
        visible={reapproveOpen}
        title="수정 내용을 저장할까요?"
        description="승인된 작업이라 저장하면 '검토 대기'로 바뀌어요. 다시 승인할 때까지 업무 수행자에게 보이지 않아요."
        confirmLabel="저장하기"
        onCancel={() => setReapproveOpen(false)}
        onConfirm={save}
      />

      <ConfirmDialog
        visible={removeOpen}
        title="이 단계를 삭제할까요?"
        description={
          approved ? "삭제한 단계는 되돌릴 수 없어요. 승인된 작업이라 삭제하면 '검토 대기'로 바뀌어요." : '삭제한 단계는 되돌릴 수 없어요.'
        }
        confirmLabel="삭제"
        destructive
        onCancel={() => setRemoveOpen(false)}
        onConfirm={remove}
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  section: { gap: space.md },
  switchRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
});
