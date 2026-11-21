import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Linking, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { CameraView, useCameraPermissions } from 'expo-camera';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api, ApiError, Equipment, isNetworkError } from '../src/api';
import { Button } from '../src/components/Button';
import { Chip } from '../src/components/Chip';
import { CameraFrame } from '../src/components/CameraFrame';
import { FullBlockError, Sheet } from '../src/components/Feedback';
import { AppBar, Screen } from '../src/components/Layout';
import { Icon } from '../src/components/Icon';
import { Txt } from '../src/components/Txt';
import { useFramePictureSize } from '../src/hooks/useFramePictureSize';
import { discardFrame } from '../src/lib/frames';
import { equipmentSelection } from '../src/store/selection';
import { colors, space, themedStyles } from '../src/theme/tokens';
import { useTheme } from '../src/theme/theme';

type Failure = { title: string; description: string } | null;

/**
 * S-03 장비 인식 (실패: Figma 오류 4.1-07 · 장비 식별 실패 · 패턴 C)
 * 카메라로 장비를 비추면 AI가 장비를 알아본다. 못 알아보면 카메라 위 바텀시트(패턴 C)로
 * [다시 인식하기] / [장비 목록에서 고르기]. QR 찾기는 보조 수단으로 그대로 둔다.
 * for=expert → 새 작업(S-11)의 대상 장비로 / for=performer → 그 장비의 작업 선택(S-22)으로
 */
export default function IdentifyScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const { for: target } = useLocalSearchParams<{ for?: 'performer' | 'expert' }>();
  const [permission, requestPermission] = useCameraPermissions();
  const camera = useRef<CameraView>(null);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure>(null);
  // 인식 성공 시 Design System '카메라 인식 칩'(✓ 장비 이름)을 잠깐 보여 준 뒤 이동
  const [recognized, setRecognized] = useState<string | null>(null);
  // 비슷한 장비가 여럿이면 후보를 보여 주고 고르게 한다
  const [candidates, setCandidates] = useState<Equipment[]>([]);
  const done = useRef(false);
  // 서버로 보낼 사진은 긴 변 약 1024px 크기로 찍는다 (원본 사진은 수 MB)
  const frame = useFramePictureSize(camera, ready);

  useEffect(() => {
    if (permission && !permission.granted && permission.canAskAgain) requestPermission();
  }, [permission, requestPermission]);

  // 화면을 떠난 뒤(× · 목록에서 고르기)에 결과가 와도 다른 화면으로 넘어가지 않게
  const alive = useRef(true);
  useEffect(
    () => () => {
      alive.current = false;
    },
    [],
  );

  /** 장비를 정했으면 잠깐 칩을 보여 준 뒤 이동 */
  const choose = useCallback(
    (eq: Equipment, delay = 800) => {
      done.current = true;
      setCandidates([]);
      setRecognized(eq.name);
      setTimeout(() => {
        if (!alive.current) return;
        if (target === 'expert') {
          equipmentSelection.set(eq);
          router.back();
        } else {
          router.replace({ pathname: '/performer/skills/[equipmentId]', params: { equipmentId: eq.id } });
        }
      }, delay);
    },
    [target],
  );

  const identify = useCallback(async () => {
    if (!camera.current || busy || done.current) return;
    setBusy(true);
    setFailure(null);
    setCandidates([]);
    let shot: { uri: string; base64?: string } | undefined;
    try {
      shot = await camera.current.takePictureAsync({ quality: 0.6, base64: true, skipProcessing: true });
      // 웹은 uri 자체가 data URL로 온다
      const base64 = shot?.base64 ?? (shot?.uri?.startsWith('data:') ? shot.uri : null);
      if (!base64) throw new Error('capture');
      const res = await api.identifyEquipment({ base64 });
      if (!alive.current) return;
      if (res.equipment) {
        choose(res.equipment);
        return;
      }
      if (res.candidates.length) {
        setCandidates(res.candidates);
        return;
      }
      setFailure({ title: '어떤 장비인지 알아보지 못했어요', description: '장비 전체가 보이게 정면에서 다시 비춰 주세요.' });
    } catch (e) {
      if (!alive.current) return;
      setFailure(
        isNetworkError(e)
          ? { title: '네트워크 연결이 필요합니다', description: '연결을 확인하고 다시 시도해 주세요.' }
          : e instanceof ApiError && e.code === 'UNAVAILABLE'
            ? { title: '지금은 장비 인식을 쓸 수 없어요', description: '장비 목록에서 골라 주세요.' }
            : { title: '어떤 장비인지 알아보지 못했어요', description: '장비 전체가 보이게 정면에서 다시 비춰 주세요.' },
      );
    } finally {
      // 서버로 보낸 사진은 휴대폰 임시 폴더에 남기지 않는다
      discardFrame(shot?.uri);
      if (alive.current) setBusy(false);
    }
  }, [busy, choose]);

  // 카메라가 준비되면 잠깐 비출 시간을 준 뒤 자동으로 인식한다
  useEffect(() => {
    if (!ready || !frame.settled || failure || candidates.length || done.current) return;
    const t = setTimeout(identify, 1500);
    return () => clearTimeout(t);
  }, [ready, frame.settled, failure, candidates.length, identify]);

  if (permission && !permission.granted && !permission.canAskAgain) {
    return (
      <Screen scroll={false} header={<AppBar title="장비 인식" />}>
        <FullBlockError
          icon="camera-off"
          title="카메라 권한이 꺼져 있어요"
          description="장비를 비춰 인식하려면 카메라가 필요해요."
          primary={{ label: '설정에서 허용하기', onPress: () => Linking.openSettings() }}
          secondary={{ label: '장비 목록에서 고르기', onPress: () => router.back() }}
        />
      </Screen>
    );
  }

  // 카메라 화면 골격은 QR 스캔(S-21)과 같다: 어두운 카메라 · 앱 바 · 가운데 인식 프레임 · 아래 안내와 보조 버튼
  return (
    <View style={styles.root}>
      {permission?.granted ? (
        <CameraView
          ref={camera}
          style={StyleSheet.absoluteFill}
          facing="back"
          animateShutter={false}
          pictureSize={frame.pictureSize}
          onCameraReady={() => setReady(true)}
        />
      ) : null}
      <SafeAreaView style={styles.flex} edges={['top', 'bottom']}>
        <View style={styles.top}>
          <AppBar title="장비 인식" dark close />
        </View>
        <View style={styles.viewport}>
          <View style={styles.square}>
            <CameraFrame inset={0} />
            {recognized ? (
              <Chip label={recognized} icon="check" tone="dark" style={styles.recognized} />
            ) : busy ? (
              <ActivityIndicator color={colors.lime} style={styles.center} />
            ) : null}
          </View>
        </View>
        <View style={styles.bottom}>
          <Txt variant="camera" color={colors.white} center>
            {recognized ? '장비를 찾았어요' : '장비 전체를\n프레임 안에 맞춰 주세요'}
          </Txt>
          <Button label="장비 목록에서 고르기" type="secondary" onPress={() => router.back()} />
        </View>
      </SafeAreaView>

      {/* 비슷한 장비가 여럿: 위 2~3개 중에서 고르기 */}
      <Sheet visible={candidates.length > 0 && !failure} dismissable={false}>
        <Txt variant="heading">어떤 장비인가요?</Txt>
        <Txt variant="bodyS" color={colors.textSecondary}>
          비슷한 장비가 여럿 보여요. 맞는 장비를 골라 주세요.
        </Txt>
        <View style={styles.actions}>
          {candidates.map((eq) => (
            <Button key={eq.id} label={eq.name} type="secondary" onPress={() => choose(eq, 0)} />
          ))}
          <Button label="다시 인식하기" type="ghost" onPress={identify} loading={busy} />
        </View>
      </Sheet>
      {/* 오류 패턴 C · 카메라 위 바텀시트 */}
      <Sheet visible={!!failure} dismissable={false}>
        <View style={styles.sheetTitle}>
          <Icon name="alert-circle" color={colors.error} />
          <Txt variant="heading" style={styles.flex}>
            {failure?.title}
          </Txt>
        </View>
        <Txt variant="bodyS" color={colors.textSecondary}>
          {failure?.description}
        </Txt>
        <View style={styles.actions}>
          <Button label="다시 인식하기" onPress={identify} loading={busy} />
          <Button label="장비 목록에서 고르기" type="secondary" onPress={() => router.back()} />
        </View>
      </Sheet>
    </View>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    flex: { flex: 1 },
    root: { flex: 1, backgroundColor: colors.camera },
    top: { backgroundColor: 'rgba(28,31,35,0.55)' },
    viewport: { flex: 1, alignItems: 'center', justifyContent: 'center' },
    square: { width: 280, height: 280, alignItems: 'center', justifyContent: 'center' },
    center: { alignSelf: 'center' },
    recognized: { alignSelf: 'center', height: 32, paddingHorizontal: space.md },
    bottom: {
      paddingHorizontal: space.screen,
      paddingTop: space.md,
      paddingBottom: space.sm,
      gap: space.md,
      backgroundColor: 'rgba(28,31,35,0.55)',
    },
    sheetTitle: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
    actions: { gap: space.xs, marginTop: space.xs },
  }),
);
