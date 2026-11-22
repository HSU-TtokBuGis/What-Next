import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, BackHandler, Linking, Pressable, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { CameraView, useCameraPermissions } from 'expo-camera';
import * as Speech from 'expo-speech';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import {
  api,
  ApiError,
  errorMessage,
  isCancelled,
  isNetworkError,
  LessonCheckResult,
  LessonFrame,
  LessonVerifyResult,
  TargetBox,
} from '../../../src/api';
import { LESSON_CHECK_INTERVAL, LOCATE_INTERVAL } from '../../../src/api/config';
import { Button } from '../../../src/components/Button';
import { Chip } from '../../../src/components/Chip';
import { ConfirmDialog, FullBlockError, InlineBanner, Loading } from '../../../src/components/Feedback';
import { AppBar, IconButton, Screen } from '../../../src/components/Layout';
import {
  BookmarkButton,
  CheckStatus,
  DemoMedia,
  DoneWhenCard,
  LessonPhase,
  LessonProgress,
  ResultSheet,
  ResultVariant,
  TargetDirection,
  TargetMarker,
  TargetOverlay,
  TryNotes,
  TryStepCard,
  WarningCard,
} from '../../../src/components/lesson/LessonParts';
import { QuestionSheet } from '../../../src/components/lesson/QuestionSheet';
import { Icon, IconLabel, IconName } from '../../../src/components/Icon';
import { toast } from '../../../src/components/Toast';
import { Txt } from '../../../src/components/Txt';
import { useAsync } from '../../../src/hooks/useAsync';
import { useDeviceStill } from '../../../src/hooks/useDeviceStill';
import { useFramePictureSize } from '../../../src/hooks/useFramePictureSize';
import { useOnline } from '../../../src/hooks/useNetwork';
import { discardFrame } from '../../../src/lib/frames';
import { bookmarks, lessonProgress } from '../../../src/store/local';
import { colors, iconSize, radius, size, space, themedStyles } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

type StepRecord = { order: number; verifiedBy: 'AI' | 'MANUAL' };

const READY: LessonCheckResult = { state: 'READY', progress: 0, message: '작업할 곳이 화면에 보이게 해 주세요' };
/** 사람이 확인하는 단계(MANUAL_ONLY): 자동 확인 없이 [다 했어요]로 */
const MANUAL_READY: LessonCheckResult = { state: 'MANUAL', progress: 0, message: '직접 확인하는 단계예요 · 다 하면 [다 했어요]' };

/**
 * S-23 레슨: 업무 수행자가 전수자가 등록한 실행 방법을 한 단계씩 따라 한다.
 * 배우기(전수자 시연) → 해보기(카메라 + AI 진행 확인) → 결과(통과 / 다시 확인) → 다음 단계 … → 레슨 완료(S-26)
 */
export default function LessonScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  // bookmarkTitle / resumeTitle: 북마크 · 이어 하기로 들어온 경우 그때의 단계 제목 → 전수자가 단계를 바꿨는지 확인한다
  const { skillId, startStep, bookmarkTitle, resumeTitle } = useLocalSearchParams<{
    skillId: string;
    startStep?: string;
    bookmarkTitle?: string;
    resumeTitle?: string;
  }>();
  const online = useOnline();
  const insets = useSafeAreaInsets();
  const [cameraPermission] = useCameraPermissions();
  // 레슨을 시작할 때 모든 단계를 한 번에 받아 둔다 → 다음 단계는 네트워크 없이 바로 표시 (NFR-P04)
  const { data: skill, error, loading, reload } = useAsync(() => api.getLesson(skillId), [skillId]);
  // AI 서버의 레슨 세션 (지금 단계·판정 기록은 서버가 기억한다)
  const lesson = useMemo(() => (skill ? api.openLesson(skill) : null), [skill]);

  const [index, setIndex] = useState(Math.max(0, Number(startStep ?? 1) - 1));
  const [phase, setPhase] = useState<LessonPhase>('learn');
  const [check, setCheck] = useState<LessonCheckResult>(READY);
  const [verifying, setVerifying] = useState(false);
  const [result, setResult] = useState<LessonVerifyResult | null>(null);
  const [variant, setVariant] = useState<ResultVariant>('unconfirmed');
  const [myFrame, setMyFrame] = useState<string | null>(null);
  // 작업 전 화면을 보냈는가 (해보기마다 카메라 첫 장 한 번)
  const baselineSent = useRef(false);
  // "여기" 위치: 연속으로 못 찾은 횟수 · 덜 정확한 방법(dino_patch)의 직전 후보
  const locateMisses = useRef(0);
  const weakCandidate = useRef<TargetBox | null>(null);
  const [askOpen, setAskOpen] = useState(false);
  const [quitOpen, setQuitOpen] = useState(false);
  const [bookmarked, setBookmarked] = useState(false);
  const [cameraReady, setCameraReady] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [records, setRecords] = useState<StepRecord[]>([]);
  const startedAt = useRef(Date.now());
  const camera = useRef<CameraView>(null);
  const checking = useRef(false);
  // 마지막으로 "여기" 위치를 찾은 시각
  const lastLocateAt = useRef(0);
  // Visual Target 좌표 변환용: 마지막으로 보낸 프레임 크기(세로 기준)와 카메라 화면 크기
  const frameSize = useRef<{ w: number; h: number } | null>(null);
  // 마지막으로 찾은 대상 위치: 대상이 화면 밖으로 나가면 이 방향으로 화살표를 띄운다
  const lastTarget = useRef<{ box: TargetBox; frame: { w: number; h: number } | null } | null>(null);
  const [screenSize, setScreenSize] = useState<{ w: number; h: number } | null>(null);
  // '다 했어요' AI 확인 중 [취소] (NFR-P06)
  const verifyCtl = useRef<AbortController | null>(null);
  // 서버로 보낼 프레임은 긴 변 약 1024px 크기로 찍는다 (원본 사진은 수 MB)
  const frame = useFramePictureSize(camera, cameraReady);

  const step = skill?.steps[index];
  const total = skill?.steps.length ?? 0;
  const isLast = !!skill && index === total - 1;

  useEffect(() => {
    if (skill && step) bookmarks.isBookmarked(skill.id, step.order).then(setBookmarked);
  }, [skill, step]);

  // 북마크·이어 하기로 연 단계가 전수자 수정으로 바뀌었는지 한 번 확인 (요구사항 5. 데이터: 사라졌으면 첫 단계 + 변경 안내)
  const bookmarkChecked = useRef(false);
  useEffect(() => {
    if (!skill || bookmarkChecked.current) return;
    bookmarkChecked.current = true;
    const wanted = Math.max(0, Number(startStep ?? 1) - 1);
    const anchorTitle = bookmarkTitle ?? resumeTitle;
    const what = resumeTitle && !bookmarkTitle ? '이어 하던' : '북마크한';
    if (anchorTitle) {
      const at = skill.steps.findIndex((s) => s.instruction === anchorTitle);
      if (at >= 0 && at !== wanted) {
        setIndex(at);
        toast.show(`${what} 단계의 순서가 바뀌어 ${at + 1}단계로 열었어요.`);
        return;
      }
      if (at < 0 && wanted < skill.steps.length) {
        toast.show(`${what} 단계의 내용이 바뀌었어요. 확인해 주세요.`);
        return;
      }
    }
    if (wanted >= skill.steps.length) {
      setIndex(0);
      toast.show(`${what} 단계가 없어져 첫 단계부터 시작해요.`);
    }
  }, [skill, startStep, bookmarkTitle, resumeTitle]);

  // 이어 하기: 지금 보는 단계를 작업별로 기억 → 앱이 갑자기 꺼져도 다음에 이 단계부터 (UI 설계 2.2 앱 전환 후 복귀).
  // [그만두기]로 직접 끝내면 지운다 (Figma 레슨 그만두기: 진행 상황은 저장되지 않아요)
  useEffect(() => {
    if (!skill || !step || !bookmarkChecked.current) return;
    lessonProgress.save({
      skillId: skill.id,
      skillTitle: skill.title,
      equipmentName: skill.equipment.name,
      stepOrder: step.order,
      stepTitle: step.instruction,
      totalSteps: skill.steps.length,
    });
  }, [skill, step]);

  // 작업이 삭제됐으면(404) 이어 하기 기록도 지운다 → 홈에 열 수 없는 '이어서 하기'가 남지 않게
  useEffect(() => {
    if (error instanceof ApiError && error.code === 'NOT_FOUND') lessonProgress.clear(skillId);
  }, [error, skillId]);

  // [다 했어요] 때 찍은 사진은 결과 시트에 보여 준 뒤, 다른 사진으로 바뀌거나 화면을 떠나면 지운다
  useEffect(() => () => discardFrame(myFrame), [myFrame]);

  // 단계가 바뀌거나 화면을 떠나면 읽어 주기를 멈춘다
  useEffect(() => {
    Speech.stop();
    setSpeaking(false);
  }, [index, phase]);
  useEffect(() => () => void Speech.stop(), []);

  // 뒤로가기 → 레슨 그만두기 확인 (S-06)
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      setQuitOpen(true);
      return true;
    });
    return () => sub.remove();
  }, []);

  /** 카메라 프레임 1장: 화면 비교용 uri + 서버로 보낼 JPEG base64 */
  const takeFrame = useCallback(async (): Promise<(LessonFrame & { uri: string }) | null> => {
    if (!camera.current || !cameraReady || !frame.settled) return null;
    try {
      // 셔터음·애니메이션 없이 프레임 1장 (서버 분석용, 단말에 남기지 않음). 서버 권장: JPEG 품질 0.8 정도
      const startedAt = Date.now();
      const pic = await camera.current.takePictureAsync({ quality: 0.6, base64: true, skipProcessing: true, shutterSound: false });
      if (!pic) return null;
      const capturedAt = Date.now();
      if (pic.width && pic.height) {
        // 화면은 세로 고정 → 사진이 가로로 저장돼도 세로로 세운 크기로 맞춘다
        frameSize.current = { w: Math.min(pic.width, pic.height), h: Math.max(pic.width, pic.height) };
      }
      // 웹은 uri 자체가 data URL로 온다
      const base64 = pic.base64 ?? (pic.uri?.startsWith('data:') ? pic.uri : null);
      if (!base64) return null;
      return {
        uri: pic.uri,
        base64,
        width: frameSize.current?.w,
        height: frameSize.current?.h,
        capturedAt,
        captureMs: capturedAt - startedAt,
      };
    } catch {
      return null;
    }
  }, [cameraReady, frame.settled]);

  // 사진 찍기는 한 번에 하나씩: 자동 확인 촬영 중에 [다 했어요]를 누르면 앞 촬영이 끝난 뒤 찍는다
  // (카메라에 촬영 요청이 겹치면 기기에 따라 두 번째가 실패한다)
  const captureLock = useRef<Promise<unknown>>(Promise.resolve());
  const captureFrame = useCallback(() => {
    const run = captureLock.current.then(takeFrame, takeFrame);
    captureLock.current = run.catch(() => undefined);
    return run;
  }, [takeFrame]);

  /** "여기" 위치 반영: 못 찾으면 상자를 숨기고, 연속 4번이면 '대상이 화면 밖' (AI_API_GUIDE §5-6) */
  const placeTarget = (found: Awaited<ReturnType<NonNullable<typeof lesson>['locate']>>): { target: TargetBox | null; out: boolean } => {
    if (!found) {
      locateMisses.current += 1;
      weakCandidate.current = null;
      return { target: null, out: locateMisses.current >= 4 };
    }
    locateMisses.current = 0;
    if (found.method === 'dino_patch') {
      // 덜 정확한 방법: 두 번 연속 비슷한 자리일 때만 그린다
      const prev = weakCandidate.current;
      weakCandidate.current = found.box;
      const near =
        prev &&
        Math.abs(prev.x + prev.width / 2 - (found.box.x + found.box.width / 2)) < 0.1 &&
        Math.abs(prev.y + prev.height / 2 - (found.box.y + found.box.height / 2)) < 0.1;
      if (!near) return { target: null, out: false };
    }
    lastTarget.current = { box: found.box, frame: frameSize.current };
    return { target: found.box, out: false };
  };

  // 해보기 중에는 판정 요청을 한 번에 하나씩 보내 AI 진행 상태를 받는다.
  // 첫 장은 '작업 전' 화면으로 등록하고, 그다음부터 자동 확인(+ 위치 찾기)
  // 자동 확인을 보낼 단계: 사람이 확인하는 단계는 빼고, 직접 확인 단계는 AI가 비교할 완료 장면이 있을 때만 (AI 참고 의견)
  const autoCheck = !!step && step.capability !== 'MANUAL_ONLY' && !(step.capability === 'ASSISTED_MANUAL' && !step.afterImageUrl);
  // 휴대폰이 멈췄을 때만 판정을 보낸다 (흔들린 사진은 판정이 나쁘고 GPU만 쓴다 · ai/README.md 프론트 체크리스트)
  const device = useDeviceStill(phase === 'try');
  useEffect(() => {
    if (phase !== 'try' || !lesson || !step || !cameraReady || askOpen || verifying || result || !online || !autoCheck) return;
    const stepIndex = index;
    let stopped = false;
    const id = setInterval(async () => {
      if (checking.current || !device.isStill()) return;
      checking.current = true;
      let shot: Awaited<ReturnType<typeof captureFrame>> = null;
      try {
        const stillAt = device.stillSince();
        shot = await captureFrame();
        if (!shot || stopped) return;
        if (!baselineSent.current) {
          baselineSent.current = true;
          await lesson.baseline(stepIndex, shot).catch(() => undefined);
          return;
        }
        const res = await lesson.check(stepIndex, shot);
        if (stopped) return;
        // "여기" 위치는 0.9초에 한 번만 찾는다 (AI 서버 권장 · 같은 사진을 매번 두 번 보내지 않게)
        const locateNow = step.locatable && Date.now() - lastLocateAt.current >= LOCATE_INTERVAL;
        if (locateNow) lastLocateAt.current = Date.now();
        const found = locateNow ? await lesson.locate(stepIndex, shot).catch(() => null) : null;
        if (stopped || !res) return;
        // 서버가 통과를 확정했다 → 통과 시트
        if (res.confirmed) {
          pass('AI', res.rule);
          return;
        }
        if (!step.locatable) {
          setCheck({ ...res, target: null });
        } else if (!locateNow) {
          // 이번 차례에는 위치를 찾지 않았다 → 상자는 그대로 둔다
          setCheck((prev) => ({ ...res, target: prev.target ?? null }));
        } else if (device.stillSince() !== stillAt) {
          // 위치를 찾는 동안 휴대폰이 움직였으면 그 상자는 이미 어긋났다 → 버린다 (못 찾음으로 세지도 않는다)
          setCheck({ ...res, target: null });
        } else {
          const place = placeTarget(found);
          if (place.out) setCheck({ ...res, state: 'OUT_OF_VIEW', progress: 10, message: '대상이 화면에 보이게 해 주세요', target: null });
          else setCheck({ ...res, target: place.target });
        }
      } catch {
        // 한 번 실패(409 단계 바뀜 · 네트워크)는 무시하고 다음 차례에 다시
      } finally {
        // 서버로 보낸 사진은 휴대폰 임시 폴더에 남기지 않는다 (0.5초마다 찍어서 금방 쌓인다)
        discardFrame(shot?.uri);
        checking.current = false;
      }
    }, LESSON_CHECK_INTERVAL);
    return () => {
      stopped = true;
      clearInterval(id);
    };
    // pass·placeTarget은 매번 새로 만들어지지만 단계·상태가 같으면 같은 일을 한다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase, lesson, step, index, cameraReady, askOpen, verifying, result, online, autoCheck, captureFrame, device]);

  const startTry = () => {
    lesson?.event(index, 'lesson_try');
    lastTarget.current = null;
    baselineSent.current = false;
    locateMisses.current = 0;
    weakCandidate.current = null;
    lastLocateAt.current = 0;
    setCheck(autoCheck ? READY : MANUAL_READY);
    setResult(null);
    setMyFrame(null);
    setCameraReady(false);
    setPhase('try');
  };

  const pass = (verifiedBy: 'AI' | 'MANUAL', rule?: string | null) => {
    if (!step) return;
    lesson?.event(index, 'lesson_pass', { kind: verifiedBy === 'AI' ? 'ai' : 'self', rule: rule ?? null });
    // 직접 확인은 서버에도 알린다 (실패해도 레슨은 계속)
    if (verifiedBy === 'MANUAL') lesson?.manualConfirm(index).catch(() => undefined);
    setRecords((r) => [...r.filter((x) => x.order !== step.order), { order: step.order, verifiedBy }]);
    setResult({ result: 'PASS', verifiedBy, reason: null });
    setPhase('pass');
  };

  /** 해보기 → [다시 보기]: 배우기 화면으로 */
  const backToLearn = () => {
    lesson?.event(index, 'lesson_back_to_learn');
    setPhase('learn');
  };

  const cancelVerify = () => {
    verifyCtl.current?.abort();
    verifyCtl.current = null;
    setVerifying(false);
  };

  const done = async () => {
    if (!skill || !step || !lesson) return;
    lesson.event(index, 'lesson_claim');
    setVerifying(true);
    const controller = new AbortController();
    verifyCtl.current = controller;
    const shot = await captureFrame();
    if (controller.signal.aborted) {
      discardFrame(shot?.uri);
      return;
    }
    setMyFrame(shot?.uri ?? null);
    // 오프라인: AI 확인 없이 직접 비교로
    if (!online) {
      setVariant(step.capability === 'MANUAL_ONLY' || step.capability === 'ASSISTED_MANUAL' ? 'manual' : 'error');
      setResult({ result: 'RETRY', verifiedBy: 'AI', reason: 'ERROR' });
      setVerifying(false);
      return;
    }
    try {
      const res = await lesson.verify(index, shot, controller.signal);
      if (res.result === 'PASS') pass(res.verifiedBy, res.rule);
      else {
        setVariant(
          res.reason === 'MANUAL'
            ? 'manual'
            : res.reason === 'NOT_STARTED'
              ? 'notStarted'
              : res.reason === 'ERROR'
                ? 'error'
                : 'unconfirmed',
        );
        setResult(res);
      }
    } catch (e) {
      // [취소]: 해보기 화면 그대로 (결과 시트 없음)
      if (isCancelled(e)) return;
      setVariant('error');
      setResult({ result: 'RETRY', verifiedBy: 'AI', reason: 'ERROR' });
      if (__DEV__ && !isNetworkError(e)) console.warn('verifyLesson', errorMessage(e));
    } finally {
      if (verifyCtl.current === controller) verifyCtl.current = null;
      if (!controller.signal.aborted) setVerifying(false);
    }
  };

  const next = () => {
    if (!skill) return;
    if (isLast) {
      // 끝까지 마쳤으면 이어 하기 기록은 지운다
      lessonProgress.clear(skill.id);
      router.replace({
        pathname: '/performer/complete',
        params: {
          skillId: skill.id,
          title: skill.title,
          equipmentName: skill.equipment.name,
          total: String(total),
          aiCount: String(records.filter((r) => r.verifiedBy === 'AI').length),
          doneCount: String(records.length),
          durationSec: String(Math.round((Date.now() - startedAt.current) / 1000)),
          steps: JSON.stringify(
            skill.steps.map((s) => ({
              order: s.order,
              title: s.instruction,
              thumb: s.afterImageUrl,
              by: records.find((r) => r.order === s.order)?.verifiedBy ?? null,
            })),
          ),
        },
      });
      return;
    }
    setResult(null);
    setIndex((i) => i + 1);
    setPhase('learn');
  };

  /** 배우기 화면 ‹ › : 이전 단계 / 해보기를 건너뛰고 다음 단계 (건너뛴 단계는 완료 화면에 '건너뜀'으로 남는다) */
  const goStep = (to: number) => {
    if (!skill || to < 0 || to >= total) return;
    setResult(null);
    setIndex(to);
    setPhase('learn');
  };

  const retry = () => {
    lesson?.event(index, 'lesson_retry');
    setResult(null);
    setCheck(autoCheck ? { ...READY, message: '다시 한 번 해 볼까요?' } : MANUAL_READY);
  };

  const toggleBookmark = async () => {
    if (!skill || !step) return;
    const on = await bookmarks.toggle({
      skillId: skill.id,
      skillTitle: skill.title,
      equipmentName: skill.equipment.name,
      stepOrder: step.order,
      stepTitle: step.instruction,
    });
    setBookmarked(on);
  };

  const readAloud = () => {
    if (!step) return;
    if (speaking) {
      Speech.stop();
      setSpeaking(false);
      return;
    }
    const text = [step.instruction, step.warning ? `주의. ${step.warning}` : null, step.expertTip ? `팁. ${step.expertTip}` : null]
      .filter(Boolean)
      .join('. ');
    setSpeaking(true);
    Speech.speak(text, {
      language: 'ko-KR',
      onDone: () => setSpeaking(false),
      onStopped: () => setSpeaking(false),
      onError: () => setSpeaking(false),
    });
  };

  // ── 로딩 · 오류 ──
  if (loading && !skill) {
    return (
      <Screen header={<AppBar title="레슨" close />}>
        <Loading label="레슨을 준비하고 있어요" />
      </Screen>
    );
  }
  if ((error && !skill) || !skill || !step) {
    return (
      <Screen scroll={false} header={<AppBar title="레슨" close />}>
        <FullBlockError
          icon={isNetworkError(error) ? 'wifi-off' : 'alert-circle'}
          title={isNetworkError(error) ? '네트워크 연결이 필요합니다' : '레슨을 불러오지 못했어요'}
          description="연결을 확인하고 다시 시도해 주세요."
          primary={{ label: '다시 시도', onPress: reload }}
          secondary={{ label: '돌아가기', onPress: () => router.back() }}
        />
      </Screen>
    );
  }

  const stepChip = `${skill.equipment.name} · Step ${step.order}/${total}`;
  const outOfView = check.state === 'OUT_OF_VIEW' && !check.target;
  const showingResult = !!result;

  // 레슨 상단바 H56: 왼쪽 비움(앱 바 제목 위치 유지) · 제목 Heading · 북마크 · 닫기 아이콘 버튼
  const header = (title: string, dark: boolean, withBookmark: boolean) => {
    const fg = dark ? colors.white : colors.graphite;
    return (
      <View style={styles.header}>
        <View style={styles.headerSide} />
        <Txt variant="heading" color={fg} style={styles.headerTitle} numberOfLines={1}>
          {title}
        </Txt>
        {withBookmark ? <BookmarkButton on={bookmarked} onPress={toggleBookmark} dark={dark} /> : null}
        <IconButton icon="x" color={fg} label="레슨 그만두기" onPress={() => setQuitOpen(true)} />
      </View>
    );
  };

  const quitDialog = (
    <ConfirmDialog
      visible={quitOpen}
      title="레슨을 그만둘까요?"
      description="진행 상황은 저장되지 않아요."
      confirmLabel="그만두기"
      cancelLabel="계속할게요"
      onCancel={() => setQuitOpen(false)}
      onConfirm={() => {
        setQuitOpen(false);
        Speech.stop();
        // 직접 그만두면 진행 기록도 지운다 (Figma: 진행 상황은 저장되지 않아요). 이어 하기는 앱이 갑자기 꺼졌을 때만 남는다
        lessonProgress.clear(skill.id);
        lesson?.event(index, 'lesson_quit');
        router.back();
      }}
    />
  );

  const questionSheet = (
    <QuestionSheet visible={askOpen} onClose={() => setAskOpen(false)} skill={skill} step={step} lesson={lesson} stepIndex={index} />
  );

  // ── 배우기 ── (Figma [NEW] 레슨 · 배우기 · 영상)
  if (phase === 'learn') {
    return (
      <Screen
        header={header('레슨 · 배우기', false, true)}
        gap={space.lg}
        contentStyle={{ paddingTop: space.md }}
        footer={
          <>
            <Button label="질문" type="secondary" onPress={() => setAskOpen(true)} />
            <Button label="해볼게요" onPress={startTry} />
          </>
        }
      >
        <View style={styles.group}>
          <LessonProgress total={total} index={index} phase="learn" />
          <Chip label={stepChip} tone="source" block />
        </View>
        <DemoMedia step={step} />
        <View style={styles.group}>
          <View style={styles.stepMeta}>
            {/* 단계 이동: ‹ 이전 · n / N단계 · 다음 › (아이콘 버튼 48, 아이콘 바깥 끝을 화면 여백에 맞춤) */}
            <View style={styles.stepNav}>
              <IconButton icon="chevron-left" label="이전 단계" disabled={index === 0} onPress={() => goStep(index - 1)} />
              <Txt variant="caption" color={colors.success}>
                {step.order} / {total}단계
              </Txt>
              <IconButton icon="chevron-right" label="다음 단계 (해보기 건너뛰기)" disabled={isLast} onPress={() => goStep(index + 1)} />
            </View>
            <Pressable
              onPress={readAloud}
              hitSlop={space.sm}
              style={styles.readAloud}
              accessibilityRole="button"
              accessibilityLabel={speaking ? '읽기 멈춤' : '읽어 주기'}
            >
              <IconLabel icon={speaking ? 'square' : 'volume-2'} label={speaking ? '읽기 멈춤' : '읽어 주기'} color={colors.lime800} />
            </Pressable>
          </View>
          <Txt variant="title">{step.instruction}</Txt>
          {step.description ? (
            // 전수자가 영상에서 실제로 한 말 (음성 인식이라 표현이 거칠 수 있다)
            <Txt variant="bodyS" color={colors.gray700}>
              {`전수자 · “${step.description}”`}
            </Txt>
          ) : null}
        </View>
        <DoneWhenCard step={step} />
        {step.warning ? <WarningCard label="주의 · 설명서" text={step.warning} /> : null}
        {step.expertTip ? (
          <View style={styles.tip}>
            <Txt variant="caption" color={colors.lime800}>
              전수자 팁
            </Txt>
            <Txt variant="caption" color={colors.gray700}>
              {`“${step.expertTip}”`}
            </Txt>
          </View>
        ) : null}
        {questionSheet}
        {quitDialog}
      </Screen>
    );
  }

  // 카메라 권한이 꺼져 있으면 해보기·질문을 할 수 없다 (Figma 오류 4.3-08 · 카메라 권한 거부 문구)
  if (cameraPermission && !cameraPermission.granted) {
    return (
      <Screen scroll={false} header={header('레슨 · 해보기', false, false)}>
        <FullBlockError
          icon="camera-off"
          title="카메라 권한이 꺼져 있어요"
          description="장비를 보면서 질문하려면 카메라가 필요해요."
          primary={{ label: '설정에서 허용하기', onPress: () => Linking.openSettings() }}
          secondary={{ label: '장비·작업 선택으로', onPress: () => router.back() }}
        />
        {quitDialog}
      </Screen>
    );
  }

  // ── 해보기 / 결과 (카메라) ── (Figma [NEW] 레슨 · 해보기 · 준비)
  return (
    <View style={styles.cameraRoot} onLayout={(e) => setScreenSize({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}>
      <CameraView
        ref={camera}
        style={StyleSheet.absoluteFill}
        facing="back"
        animateShutter={false}
        pictureSize={frame.pictureSize}
        onCameraReady={() => setCameraReady(true)}
      />
      {/* 카메라 가독성: graphite 36% */}
      <View style={styles.cameraDim} pointerEvents="none" />
      {/* 상단바 · 카메라 가독성: 상태 표시줄까지 graphite 단색 */}
      <View style={[styles.camBar, { paddingTop: insets.top }]}>
        {header(showingResult ? '레슨 · 결과' : '레슨 · 해보기', true, !showingResult)}
      </View>

      <View style={styles.camTop}>
        <LessonProgress total={total} index={index} phase={phase === 'pass' ? 'pass' : 'try'} dark />
        <Chip label={stepChip} tone="source" block />
        <TryStepCard title={phase === 'pass' && isLast ? '모든 단계를 마쳤어요' : step.instruction} thumb={step.afterImageUrl} />
        {/* 카메라를 보면서도 주의사항·Expert Tip 확인 (기능명세서: Live Camera Step 가이드) */}
        {!showingResult ? <TryNotes warning={step.warning} tip={step.expertTip} /> : null}
      </View>

      {/* Visual Target: AI가 위치를 주면 그 자리에 상자 + 이름, 아직 없으면 화면 가운데 기본 표시 */}
      {!showingResult && check.target && screenSize ? (
        <TargetOverlay box={check.target} frame={frameSize.current} screen={screenSize} label={step.visualTarget} />
      ) : null}
      {/* 대상이 화면 밖: 마지막으로 찾은 위치 쪽 가장자리에 화살표 (찾은 적이 없으면 아래 상태 문구로만 안내) */}
      {!showingResult && outOfView && lastTarget.current && screenSize ? (
        <TargetDirection box={lastTarget.current.box} frame={lastTarget.current.frame} screen={screenSize} label={step.visualTarget} />
      ) : null}
      <View style={styles.viewport}>
        {!showingResult && !check.target && !outOfView ? <TargetMarker label={step.visualTarget} /> : null}
      </View>

      {!showingResult ? (
        <View style={[styles.camBottom, { paddingBottom: Math.max(insets.bottom + space.xs, space.lg) }]}>
          {!online ? (
            <InlineBanner tone="offline" title="오프라인 · AI 확인 없이 직접 확인으로 진행해요" />
          ) : (
            <CheckStatus
              state={verifying ? 'CHECKING' : check.state}
              progress={check.progress}
              message={verifying ? 'AI가 완료 장면과 비교하고 있어요' : check.message}
            />
          )}
          {/* 카메라 하단 도크: graphite 90% · 모서리 12 · 안쪽 16 */}
          <View style={styles.dock}>
            <DockButton icon="rotate-ccw" label="다시 보기" onPress={backToLearn} />
            <Pressable
              onPress={verifying ? cancelVerify : done}
              accessibilityRole="button"
              accessibilityLabel={verifying ? 'AI 확인 취소' : '다 했어요'}
              style={({ pressed }) => [styles.doneBtn, pressed && { backgroundColor: colors.limePressed }]}
            >
              {verifying ? <ActivityIndicator size="small" color={colors.gray950} /> : null}
              <Txt variant="bodyStrong" color={colors.gray950}>
                {verifying ? '취소' : '다 했어요'}
              </Txt>
            </Pressable>
            <DockButton icon="message-circle" label="질문" onPress={() => setAskOpen(true)} />
          </View>
        </View>
      ) : null}

      <ResultSheet
        visible={showingResult && !askOpen && !quitOpen}
        result={result}
        variant={variant}
        isLast={isLast}
        nextStep={isLast ? null : skill.steps[index + 1]}
        doneRatio={(index + 1) / total}
        myFrameUri={myFrame}
        step={step}
        hint={result?.hint ?? null}
        aiSimilar={!!result?.aiSimilar}
        manualAllowed={step.manualAllowed}
        onNext={next}
        onRetry={retry}
        onManualPass={() => pass('MANUAL')}
      />
      {questionSheet}
      {quitDialog}
    </View>
  );
}

/** 도크 좌우 버튼: 아웃라인 아이콘 24 (흰색) 위 + Caption 라벨 아래 (간격 4) */
function DockButton({ icon, label, onPress }: { icon: IconName; label: string; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      style={({ pressed }) => [styles.dockSide, pressed && { opacity: 0.7 }]}
      accessibilityRole="button"
      accessibilityLabel={label}
    >
      <Icon name={icon} color={colors.white} />
      <Txt variant="caption" color={colors.white} center>
        {label}
      </Txt>
    </Pressable>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    header: { height: size.appBar, flexDirection: 'row', alignItems: 'center', paddingHorizontal: space.xs },
    headerSide: { width: size.touch, height: size.touch },
    headerTitle: { flex: 1, marginLeft: space.xs },
    group: { gap: space.xs },
    stepMeta: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
    stepNav: { flexDirection: 'row', alignItems: 'center', marginLeft: -(size.touch - iconSize.md) / 2 },
    readAloud: { minHeight: 24, justifyContent: 'center' },
    tip: { gap: space.xs },
    cameraRoot: { flex: 1, backgroundColor: colors.camera },
    cameraDim: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, backgroundColor: 'rgba(35,39,45,0.36)' },
    camBar: { backgroundColor: colors.ink },
    camTop: { paddingHorizontal: space.screen, paddingTop: space.xs, gap: space.xs },
    viewport: { flex: 1, alignItems: 'center', justifyContent: 'center', paddingVertical: space.lg },
    camBottom: { paddingHorizontal: space.screen, gap: space.md },
    dock: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      backgroundColor: 'rgba(35,39,45,0.9)',
      borderRadius: radius.card,
      padding: space.md,
    },
    dockSide: { width: 80, minHeight: size.button, alignItems: 'center', justifyContent: 'center', gap: space.xxs },
    doneBtn: {
      flexDirection: 'row',
      gap: space.xs,
      minWidth: 128,
      height: size.button,
      paddingHorizontal: space.screen,
      alignItems: 'center',
      justifyContent: 'center',
      borderRadius: radius.pill,
      backgroundColor: colors.lime,
    },
  }),
);
