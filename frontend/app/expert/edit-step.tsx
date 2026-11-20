import { useEffect, useRef, useState } from 'react';
import { Alert, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { api, errorMessage, Skill } from '../../src/api';
import { Button } from '../../src/components/Button';
import { ConfirmDialog, InlineBanner, Loading } from '../../src/components/Feedback';
import { IconLabel } from '../../src/components/Icon';
import { AppBar, Screen } from '../../src/components/Layout';
import { editFromForm, formFromStep, StepForm } from '../../src/components/MissingStepCard';
import { TextField } from '../../src/components/TextField';
import { toast } from '../../src/components/Toast';
import { Txt } from '../../src/components/Txt';
import { DRAFT_KEYS, drafts } from '../../src/store/local';
import { colors, space } from '../../src/theme/tokens';
import { useTheme } from '../../src/theme/theme';

/** AI가 정한 확인 방식 (전수자가 바꾸지 않는다) */
const CAPABILITY_TEXT: Record<string, string> = {
  AUTO_VERIFY: 'AI가 카메라로 완료를 확인하는 단계예요.',
  AI_ASSIST: 'AI가 카메라로 완료를 확인하는 단계예요. 확신하지 못하면 수행자가 직접 확인해요.',
  ASSISTED_MANUAL: '수행자가 직접 확인하는 단계예요. AI는 완료 장면과 비교해 참고 의견만 줘요.',
  MANUAL_ONLY: '수행자가 직접 확인하는 단계예요.',
};

/**
 * S-15 단계 편집: 필수(단계 제목)는 비면 저장을 막고, 선택(주의·TIP 등)은 비워 둘 수 있다.
 * 입력할 때마다 기기에 임시 저장 → 뒤로 가도 잃지 않고, 다시 열면 복원된다 (UI 설계 2.3).
 * 저장하면 바뀐 칸만 AI 서버에 보내고, 서버가 완료 기준 경고를 다시 계산한다. 승인된 작업은 고칠 수 없다.
 */
export default function EditStepScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const { id, order } = useLocalSearchParams<{ id: string; order: string }>();
  const draftKey = DRAFT_KEYS.editStep(id, order);
  const [skill, setSkill] = useState<Skill | null>(null);
  const [form, setForm] = useState<StepForm | null>(null);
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
        const st = s.steps.find((x) => String(x.order) === order);
        if (!st) throw new Error('없는 단계');
        if (s.status === 'APPROVED') {
          Alert.alert('승인된 작업은 고칠 수 없어요', '고치려면 영상을 새로 등록해 주세요.', [
            { text: '확인', onPress: () => router.back() },
          ]);
          return;
        }
        setSkill(s);
        const saved = await drafts.get(draftKey);
        if (saved) {
          // 예전 임시 저장본에 없는 칸은 원래 단계 값으로 채운다
          setForm({ ...formFromStep(st), ...(JSON.parse(saved) as Partial<StepForm>) });
          setRestored(true);
        } else {
          setForm(formFromStep(st));
        }
      } catch (e) {
        Alert.alert('단계를 불러오지 못했어요', errorMessage(e), [{ text: '확인', onPress: () => router.back() }]);
      }
    })();
  }, [id, order, draftKey]);

  const step = skill?.steps.find((x) => String(x.order) === order) ?? null;

  const update = (patch: Partial<StepForm>) => {
    setForm((f) => {
      if (!f) return f;
      const next = { ...f, ...patch };
      dirty.current = true;
      drafts.set(draftKey, JSON.stringify(next));
      return next;
    });
  };

  const save = async () => {
    setTouched(true);
    if (!skill || !step || !form || !form.instruction.trim()) return;
    const edit = editFromForm(step, form);
    setSaving(true);
    try {
      if (Object.keys(edit).length) await api.editStep(id, step.stepId, edit);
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
    if (!skill || !step || removing) return;
    setRemoving(true);
    try {
      await api.deleteStep(id, step.stepId);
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
    if (step) setForm(formFromStep(step));
    setRestored(false);
  };

  if (!skill || !step || !form) {
    return (
      <Screen header={<AppBar title="단계 편집" />}>
        <Loading />
      </Screen>
    );
  }

  return (
    <Screen
      header={<AppBar title={`${order}단계 편집`} />}
      footer={
        <>
          <Button label="저장하기" loading={saving} onPress={save} />
          <Button label="이 단계 삭제" type="ghost" loading={removing} onPress={() => setRemoveOpen(true)} />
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
        {step.description ? (
          <View style={styles.speech}>
            <Txt variant="caption" color={colors.textSecondary}>
              영상에서 한 말
            </Txt>
            <Txt variant="bodyS" color={colors.gray700}>{`“${step.description}”`}</Txt>
          </View>
        ) : null}
        <TextField
          label="주의사항 (선택)"
          placeholder="없음 · 직접 작성 (한 줄에 하나)"
          value={form.warning}
          onChangeText={(t) => update({ warning: t })}
          multiline
        />
        <TextField label="TIP (선택)" placeholder="없음 · 직접 작성" value={form.tip} onChangeText={(t) => update({ tip: t })} multiline />
      </View>

      {/* 봐야 할 곳 · 완료 기준 */}
      <View style={styles.section}>
        {/* Visual Target (AI 초안 후보를 전수자가 확인·수정) */}
        <TextField
          label="봐야 할 대상 (선택)"
          placeholder="예: 레버"
          value={form.target}
          onChangeText={(t) => update({ target: t })}
          helper="레슨 해보기 화면의 위치 표시에 이 이름이 나와요."
        />
        <TextField label="대상이 있는 곳 (선택)" placeholder="예: 손잡이" value={form.where} onChangeText={(t) => update({ where: t })} />
        <TextField
          label="완료 기준"
          placeholder="예: 레버가 끝까지 눌려 있다."
          value={form.expected}
          onChangeText={(t) => update({ expected: t })}
          multiline
          status={step.lint.length ? 'error' : 'default'}
          helper="완료됐을 때 화면에 보이는 한 가지 상태로 적어 주세요. 촬영 방향(화면 왼쪽 등)은 빼 주세요."
        />
        {/* 서버가 마지막으로 점검한 경고 (저장하면 다시 점검해요) */}
        {step.lint.map((w) => (
          <IconLabel key={`${w.code}-${w.criterion}`} icon="alert-circle" label={w.message} color={colors.error} flex />
        ))}
        {step.capability ? (
          <Txt variant="caption" color={colors.textSecondary}>
            {CAPABILITY_TEXT[step.capability] ?? ''}
          </Txt>
        ) : null}
      </View>

      <ConfirmDialog
        visible={removeOpen}
        title="이 단계를 삭제할까요?"
        description="삭제한 단계는 되돌릴 수 없어요."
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
  speech: { gap: space.xxs },
});
