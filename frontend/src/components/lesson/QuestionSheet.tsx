import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Linking, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { useMicrophonePermissions } from 'expo-camera';
import { router } from 'expo-router';
import { api, AskResult, errorMessage, isCancelled, isNetworkError, Skill, Step } from '../../api';
import { DRAFT_KEYS, drafts, qaRecords } from '../../store/local';
import { useOnline } from '../../hooks/useNetwork';
import { colors, radius, size, space, themedStyles } from '../../theme/tokens';
import { Button } from '../Button';
import { Chip } from '../Chip';
import { ConfirmDialog, InlineBanner, Sheet } from '../Feedback';
import { IconButton } from '../Layout';
import { FIELD_ICON_INSET, FieldIconButton, TextField } from '../TextField';
import { ClipPlayer } from './LessonParts';
import { Txt } from '../Txt';

const SUGGESTIONS = ['이거 어떻게 해요?', '잘못하면 어떻게 돼요?', '다 했는지 어떻게 알아요?'];
const SOURCE_LABEL = { EXPERT_VIDEO: '전수자 영상', EXPERT_ANSWER: '전수자 답변', MANUAL: '설명서' } as const;

type Props = {
  visible: boolean;
  onClose: () => void;
  skill: Skill;
  step: Step;
  /** 해보기 중이면 현재 카메라 프레임을 찍어 함께 보낸다 */
  captureFrame?: () => Promise<string | null>;
};

/** 레슨 중 질문 시트 (S-24) + 도움 요청 확인 (S-25): 근거 있는 답변 · 근거 없으면 확인 후 전수자에게 도움 요청 */
export function QuestionSheet({ visible, onClose, skill, step, captureFrame }: Props) {
  const online = useOnline();
  const [question, setQuestion] = useState('');
  const [asked, setAsked] = useState<string | null>(null);
  const [result, setResult] = useState<AskResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [helpSent, setHelpSent] = useState(false);
  const [helpLoading, setHelpLoading] = useState(false);
  // S-25 도움 요청 확인: 다이얼로그만 닫히고 요청은 보내지 않는다 (UI 설계 2.4)
  const [helpConfirm, setHelpConfirm] = useState(false);
  // AI 답변 대기 중 [취소] · 시트 닫기 → 요청을 멈춘다 (UI 설계 2.3 · NFR-P06)
  const pendingAsk = useRef<AbortController | null>(null);

  // 음성 질문의 마이크 권한: 처음 누를 때 목적을 먼저 보여 주고 요청, 거부하면 글로 질문하도록 안내 (NFR-S03·S04)
  const [micPermission, requestMic] = useMicrophonePermissions();
  const [micNotice, setMicNotice] = useState<'ask' | 'denied' | 'pending' | null>(null);
  const onMic = () => {
    if (micPermission?.granted) setMicNotice('pending');
    else if (micPermission && !micPermission.canAskAgain) setMicNotice('denied');
    else setMicNotice('ask');
  };
  const allowMic = async () => {
    const res = await requestMic();
    setMicNotice(res.granted ? 'pending' : 'denied');
  };

  // 입력 중인 질문은 임시 저장 → 시트를 닫았다 열어도 남아 있다 (UI 설계 2.3)
  const draftKey = DRAFT_KEYS.question(skill.id, step.order);
  useEffect(() => {
    if (visible) drafts.get(draftKey).then((q) => setQuestion(q ?? ''));
  }, [visible, draftKey]);
  const changeQuestion = (q: string) => {
    setQuestion(q);
    drafts.set(draftKey, q);
  };

  useEffect(() => {
    // 단계가 바뀌면 이전 질문은 비운다
    setAsked(null);
    setResult(null);
    setError(null);
    setSaved(false);
    setHelpSent(false);
  }, [step.order]);

  const send = async (q: string) => {
    const text = q.trim();
    if (!text || loading) return;
    if (!online) {
      setError('네트워크 연결이 필요합니다. 저장된 답변은 보관함에서 볼 수 있어요.');
      return;
    }
    setAsked(text);
    setQuestion('');
    drafts.clear(draftKey);
    setResult(null);
    setError(null);
    setSaved(false);
    setHelpSent(false);
    setLoading(true);
    const controller = new AbortController();
    pendingAsk.current = controller;
    try {
      const imageUri = captureFrame ? await captureFrame() : null;
      const res = await api.ask({ skillId: skill.id, stepOrder: step.order, question: text, imageUri }, controller.signal);
      if (!controller.signal.aborted) setResult(res);
    } catch (e) {
      if (!isCancelled(e)) setError(isNetworkError(e) ? '연결이 끊겨 답변을 받지 못했어요. 다시 보내 주세요.' : errorMessage(e));
    } finally {
      if (pendingAsk.current === controller) pendingAsk.current = null;
      setLoading(false);
    }
  };

  /** 답변 대기 취소: 질문을 입력창에 돌려놓아 고쳐서 다시 보낼 수 있게 */
  const cancelAsk = () => {
    pendingAsk.current?.abort();
    pendingAsk.current = null;
    setLoading(false);
    if (asked) changeQuestion(asked);
    setAsked(null);
  };

  const close = () => {
    if (pendingAsk.current) cancelAsk();
    onClose();
  };

  const save = async () => {
    if (!asked || !result?.answer) return;
    await qaRecords.add({
      skillId: skill.id,
      skillTitle: skill.title,
      equipmentName: skill.equipment.name,
      stepOrder: step.order,
      question: asked,
      answer: result.answer,
      source: result.source,
    });
    setSaved(true);
  };

  const requestHelp = async () => {
    setHelpConfirm(false);
    if (!asked) return;
    setHelpLoading(true);
    try {
      await api.createHelpRequest({ skillId: skill.id, stepOrder: step.order, question: asked });
      setHelpSent(true);
    } catch (e) {
      setError(errorMessage(e, '도움 요청을 보내지 못했어요.'));
    } finally {
      setHelpLoading(false);
    }
  };

  const changeQuestionAgain = () => {
    // '질문 바꾸기': 답변을 지우고 입력으로 돌아간다
    setAsked(null);
    setResult(null);
    setError(null);
    setHelpSent(false);
  };

  return (
    <Sheet
      visible={visible}
      onClose={close}
      scrim={colors.overlayLight}
      topBanner={`${skill.equipment.typeLabel} · Step ${step.order}/${skill.steps.length} · 레슨 진행 중`}
    >
      {/* 시트 머리: 제목 Heading + 닫기 아이콘 버튼 */}
      <View style={styles.header}>
        <Txt variant="heading" style={{ flex: 1 }}>
          AI에게 질문
        </Txt>
        <IconButton icon="x" label="질문 닫기" onPress={close} />
      </View>

      <ScrollView style={styles.scroll} contentContainerStyle={{ gap: space.xl }} keyboardShouldPersistTaps="handled">
        {/* 질문 추천 칩(H28 · 간격 8)은 항상 위에 둔다 */}
        <View style={{ gap: space.xs }}>
          {SUGGESTIONS.map((sg) => (
            <Pressable
              key={sg}
              disabled={!online || loading}
              onPress={() => send(sg)}
              style={({ pressed }) => [styles.suggest, pressed && { backgroundColor: colors.lime200 }]}
              accessibilityRole="button"
            >
              <Txt variant="caption" color={colors.chipText} center numberOfLines={1}>
                {sg}
              </Txt>
            </Pressable>
          ))}
        </View>

        {/* '현재 단계 답변' 카드: bg/app · 모서리 12 · 안쪽 16 · 간격 16 — 상태마다 내용만 바뀐다 */}
        {!online ? (
          // FR03-E3 오프라인 (기존 S-24 문구)
          <View style={styles.answerCard}>
            <Txt variant="bodyStrong" color={colors.error}>
              오프라인 · 새 질문은 연결 후에 할 수 있어요
            </Txt>
            <Txt variant="bodyS">저장한 답변은 오프라인에서도 볼 수 있어요.</Txt>
            <Button
              label="저장된 답변 보기"
              type="secondary"
              onPress={() => {
                onClose();
                router.navigate('/performer/saved');
              }}
            />
          </View>
        ) : loading ? (
          <View style={styles.answerCard}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.xs }}>
              <ActivityIndicator size="small" color={colors.graphite} />
              <Txt variant="bodyStrong">AI 답변 생성 중..</Txt>
            </View>
            <Txt variant="bodyS">승인된 작업 설명에서 근거를 찾고 있어요.</Txt>
            {asked ? (
              <Txt variant="caption" color={colors.textSecondary}>
                질문: {asked}
              </Txt>
            ) : null}
            <Button label="취소" type="secondary" onPress={cancelAsk} />
          </View>
        ) : result?.answerable && asked ? (
          <View style={styles.answerCard}>
            {/* 답변의 근거: 출처 종류 + 근거가 된 단계 (UI 설계 3.3) */}
            {result.source ? (
              <Chip
                label={
                  result.source.stepOrder
                    ? `근거 · ${result.source.stepOrder}단계 · ${SOURCE_LABEL[result.source.type]}`
                    : `근거 · ${SOURCE_LABEL[result.source.type]}`
                }
                tone="source"
                block
              />
            ) : null}
            <Txt variant="bodyS">{result.answer}</Txt>
            <Txt variant="caption" color={colors.textSecondary}>
              질문: {asked}
            </Txt>
            {result.source?.clip ? <ClipButton skill={skill} clip={result.source.clip} /> : null}
            <Button label={saved ? '저장했어요' : '저장하기'} type="secondary" disabled={saved} onPress={save} />
          </View>
        ) : result && !result.answerable && asked && result.reason === 'EQUIPMENT_NOT_FOUND' ? (
          // FR03-E4 장비 미인식 (기존 S-24 4.3-07 문구)
          <View style={styles.answerCard}>
            <Txt variant="bodyStrong" color={colors.error}>
              화면에서 장비를 찾지 못했어요
            </Txt>
            <Txt variant="bodyS">장비가 화면 가운데 오도록 비춘 뒤 다시 질문해 주세요.</Txt>
            <Txt variant="caption" color={colors.textSecondary}>
              질문: {asked}
            </Txt>
            <Button label="다시 질문하기" onPress={() => send(asked)} />
            <Button label="닫기" type="secondary" onPress={close} />
          </View>
        ) : result && !result.answerable && asked ? (
          helpSent ? (
            // Figma [NEW] 전수자에게 전달됨
            <View style={styles.answerCard}>
              <Chip label="전수자에게 전달됨" tone="muted" block />
              <Txt variant="bodyS">전수자에게 질문을 전달했어요.{'\n'}답변이 오면 알려 드릴게요.</Txt>
              <Txt variant="caption" color={colors.textSecondary}>
                답변을 기다리는 동안 시연을 다시 봐요.
              </Txt>
              {step.clip ? <ClipButton skill={skill} clip={step.clip} /> : null}
            </View>
          ) : (
            // FR03-E1 답변 근거 없음 (기존 S-24 문구)
            <View style={styles.answerCard}>
              <Txt variant="bodyStrong" color={colors.error}>
                이 질문에는 답할 수 없어요
              </Txt>
              <Txt variant="bodyS">승인된 작업 설명에 관련 내용이 없어요.{'\n'}임의로 답하지 않아요.</Txt>
              <Txt variant="caption" color={colors.textSecondary}>
                질문: {asked}
              </Txt>
              <Button label="전수자에게 도움 요청" loading={helpLoading} onPress={() => setHelpConfirm(true)} />
              <Button label="질문 바꾸기" type="secondary" onPress={changeQuestionAgain} />
            </View>
          )
        ) : null}

        {error ? <InlineBanner title={error} tone={online ? 'error' : 'offline'} /> : null}

        <Txt variant="caption" color={colors.textSecondary}>
          현재 단계는 유지돼요. 닫으면 레슨으로 돌아가요.
        </Txt>
      </ScrollView>

      {/* 마이크 안내는 스크롤 밖, 입력창 바로 위에 — 마이크 버튼을 누르면 바로 보이게 */}
      {micNotice === 'ask' ? (
        <InlineBanner
          tone="info"
          icon="mic"
          title="음성으로 질문하려면 마이크가 필요해요"
          description="말한 질문을 글자로 바꿔 AI에게 보내요. 녹음은 질문에만 쓰고 저장하지 않아요."
          action={
            <View style={styles.micActions}>
              <Button label="마이크 허용" onPress={allowMic} />
              <Button label="나중에" type="ghost" onPress={() => setMicNotice(null)} />
            </View>
          }
        />
      ) : micNotice === 'denied' ? (
        <InlineBanner
          tone="info"
          icon="mic-off"
          title="마이크 권한이 꺼져 있어요"
          description="글로 질문할 수 있어요. 음성으로 질문하려면 설정에서 마이크를 허용해 주세요."
          action={<Button label="설정 열기" type="secondary" onPress={() => Linking.openSettings()} />}
        />
      ) : micNotice === 'pending' ? (
        <InlineBanner
          tone="info"
          icon="mic"
          title="음성 질문은 곧 쓸 수 있어요"
          description="서버의 음성 인식이 연결되면 바로 동작해요. 지금은 글로 질문해 주세요."
          action={<Button label="확인" type="ghost" onPress={() => setMicNotice(null)} />}
        />
      ) : null}
      {/* 입력창(Design System Input H52) + 마이크 아이콘 버튼 → 보내기 */}
      <View style={styles.compose}>
        <TextField
          value={question}
          onChangeText={changeQuestion}
          placeholder="질문을 입력해 주세요"
          returnKeyType="send"
          editable={online}
          onSubmitEditing={() => send(question)}
          boxStyle={styles.inputBox}
          right={
            <FieldIconButton
              icon={micPermission && !micPermission.granted && !micPermission.canAskAgain ? 'mic-off' : 'mic'}
              label="음성으로 질문"
              disabled={!online}
              onPress={onMic}
            />
          }
        />
        <Button
          label={online ? '보내기' : '질문 전송 불가'}
          disabled={!question.trim() || !online}
          loading={loading}
          onPress={() => send(question)}
        />
      </View>

      {/* S-25 도움 요청 확인 다이얼로그 */}
      <ConfirmDialog
        visible={helpConfirm}
        title="전수자에게 도움을 요청할까요?"
        description={`'${asked ?? ''}' 질문을 ${step.order}단계 정보와 함께 전수자에게 보내요. 답변이 오면 [도움 요청] 탭에서 확인할 수 있어요.`}
        confirmLabel="요청하기"
        onCancel={() => setHelpConfirm(false)}
        onConfirm={requestHelp}
      />
    </Sheet>
  );
}

/** '전수자 영상 보기 (12~18초)' 버튼 → 누르면 그 구간만 재생 */
function ClipButton({ skill, clip }: { skill: Skill; clip: { startSec: number; endSec: number } }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button
        label={`${open ? '영상 닫기' : '전수자 영상 보기'} (${clip.startSec}~${clip.endSec}초)`}
        icon={open ? 'square' : 'play'}
        type="secondary"
        onPress={() => setOpen((v) => !v)}
      />
      {open ? (
        skill.videoUrl ? (
          <ClipPlayer url={skill.videoUrl} start={clip.startSec} end={clip.endSec} height={176} />
        ) : (
          <Txt variant="caption" color={colors.textSecondary} center>
            전수자 영상이 아직 연결되지 않았어요.
          </Txt>
        )
      ) : null}
    </>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    header: { flexDirection: 'row', alignItems: 'center', marginRight: -space.sm },
    // 답변 영역: 고정 높이 대신 시트 최대 높이(화면의 88%) 안에서 남는 만큼 → 답변 카드 버튼이 잘리지 않게
    scroll: { flexGrow: 0, flexShrink: 1 },
    // 질문 추천 칩: H28 · lime100 · Caption chip/text
    suggest: {
      height: size.chipTall,
      borderRadius: radius.pill,
      backgroundColor: colors.lime100,
      justifyContent: 'center',
      paddingHorizontal: space.sm,
    },
    // 현재 단계 답변 카드: bg/app · 모서리 12 · 안쪽 16 · 간격 16
    answerCard: {
      backgroundColor: colors.background,
      borderRadius: radius.card,
      padding: space.md,
      gap: space.md,
    },
    compose: { gap: space.xs, marginTop: space.xs },
    micActions: { gap: space.xs },
    inputBox: { paddingRight: FIELD_ICON_INSET },
  }),
);
