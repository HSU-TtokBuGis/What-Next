import { useEffect, useRef, useState } from 'react';
import { Alert, AppState, BackHandler, Linking, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { CameraView, useCameraPermissions, useMicrophonePermissions } from 'expo-camera';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import { Button } from '../../src/components/Button';
import { CameraFrame } from '../../src/components/CameraFrame';
import { Chip } from '../../src/components/Chip';
import { FullBlockError } from '../../src/components/Feedback';
import { AppBar, Screen } from '../../src/components/Layout';
import { Txt } from '../../src/components/Txt';
import { formatDuration } from '../../src/lib/labels';
import { pickVideoFromGallery } from '../../src/lib/pickVideo';
import { colors, space, themedStyles } from '../../src/theme/tokens';
import { useTheme } from '../../src/theme/theme';

const MAX_SEC = 180;

/** S-12 작업 촬영: 카메라 + 하단 녹화 버튼. 권한이 없으면 오류 패턴 A (Figma 4.1-03) */
export default function RecordScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const params = useLocalSearchParams<{ title: string; equipmentId: string; equipmentName: string }>();
  const insets = useSafeAreaInsets();
  const [camPerm, , getCamPerm] = useCameraPermissions();
  const [micPerm, , getMicPerm] = useMicrophonePermissions();
  const camera = useRef<CameraView>(null);
  const [ready, setReady] = useState(false);
  const [recording, setRecording] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const startedAt = useRef(0);

  // 설정에서 권한을 바꾸고 돌아오면 다시 확인
  useEffect(() => {
    const sub = AppState.addEventListener('change', (st) => {
      if (st === 'active') {
        getCamPerm().catch(() => undefined);
        getMicPerm().catch(() => undefined);
      }
    });
    return () => sub.remove();
  }, [getCamPerm, getMicPerm]);

  useEffect(() => {
    if (!recording) return;
    const id = setInterval(() => setElapsed(Math.floor((Date.now() - startedAt.current) / 1000)), 500);
    return () => clearInterval(id);
  }, [recording]);

  // 녹화 중 뒤로가기: 녹화를 멈추고 확인 화면으로 (영상 보존)
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (recording) {
        camera.current?.stopRecording();
        return true;
      }
      return false;
    });
    return () => sub.remove();
  }, [recording]);

  const start = async () => {
    if (!camera.current || recording) return;
    setRecording(true);
    setElapsed(0);
    startedAt.current = Date.now();
    try {
      const video = await camera.current.recordAsync({ maxDuration: MAX_SEC });
      const durationSec = Math.round((Date.now() - startedAt.current) / 1000);
      if (video?.uri) {
        router.replace({
          pathname: '/expert/confirm',
          params: { ...params, videoUri: video.uri, durationSec: String(durationSec), source: 'camera' },
        });
      }
    } catch {
      // 녹화 실패 시 대기 상태로 복귀
    } finally {
      setRecording(false);
    }
  };

  const stop = () => camera.current?.stopRecording();

  const fromGallery = async () => {
    const picked = await pickVideoFromGallery();
    if (picked === 'denied') {
      // 사진 권한도 꺼져 있으면 아무 반응 없이 끝나지 않게 설정으로 안내
      Alert.alert('갤러리 접근 권한이 꺼져 있어요', '설정에서 사진 접근을 허용하면 찍어 둔 영상을 올릴 수 있어요.', [
        { text: '닫기', style: 'cancel' },
        { text: '설정 열기', onPress: () => Linking.openSettings() },
      ]);
      return;
    }
    if (!picked) return;
    router.replace({
      pathname: '/expert/confirm',
      params: { ...params, videoUri: picked.uri, durationSec: String(picked.durationSec), source: 'gallery' },
    });
  };

  // 카메라는 앱 필수 권한이라 보통 허용된 상태 → 실제로 촬영을 막는 조건은 마이크 거부 (UI 설계 1.6 · FR-01 · NFR-S01)
  const camDenied = !!camPerm && !camPerm.granted;
  const micDenied = !!micPerm && !micPerm.granted;

  // FR01-E1 권한 거부: 오류 패턴 A로 촬영을 막고 갤러리 업로드는 허용
  if (camDenied || micDenied) {
    return (
      <Screen scroll={false} header={<AppBar title="작업 촬영" />}>
        <FullBlockError
          icon={camDenied ? 'camera-off' : 'mic-off'}
          title={camDenied ? '촬영하려면 카메라와 마이크가 필요해요' : '촬영하려면 마이크 권한이 필요해요'}
          description={
            camDenied
              ? '작업 모습과 음성 설명을 함께 기록하기 때문이에요.'
              : 'AI가 작업하며 말한 설명을 듣고 단계를 만들어요.\n설정에서 마이크를 허용하거나, 이미 찍어 둔 영상을 올려 주세요.'
          }
          primary={{ label: '설정에서 권한 허용', onPress: () => Linking.openSettings() }}
          secondary={{ label: '갤러리 영상 올리기', onPress: fromGallery }}
        />
      </Screen>
    );
  }

  // 카메라 화면 골격(장비 인식 · QR 스캔과 같음): 어두운 앱 바 · 인식 프레임 · 아래 안내와 버튼
  return (
    <View style={styles.root}>
      {/* 1080p로 찍는다: 4K는 1분에 300~400 MB라 업로드가 길어지고, 화질은 AI 분석에 영향이 작다 (AI_API_GUIDE §8-1-1) */}
      <CameraView
        ref={camera}
        style={StyleSheet.absoluteFill}
        mode="video"
        facing="back"
        videoQuality="1080p"
        onCameraReady={() => setReady(true)}
      />
      <SafeAreaView style={styles.flex} edges={['top']}>
        <View style={styles.top}>
          {/* 전체 화면은 × (UI 설계 2.4: S-12·S-21·S-23) */}
          <AppBar title="작업 촬영" dark close onBack={recording ? stop : undefined} />
        </View>
        <View style={styles.viewport}>
          <CameraFrame />
          {recording ? <Chip label={`녹화 중 · ${formatDuration(elapsed)}`} icon="video" tone="dark" style={styles.rec} /> : null}
        </View>
        <View style={[styles.bottom, { paddingBottom: Math.max(insets.bottom + space.xs, space.lg) }]}>
          <Txt variant="caption" color={colors.gray300} center>
            {recording ? '마이크 켜짐 · 작업 과정 녹화 중' : `${params.title ?? ''} · 작업하며 말로 설명해 주세요`}
          </Txt>
          {recording ? (
            <Button label="녹화 종료" type="secondary" icon="square" onPress={stop} />
          ) : (
            <Button label="녹화 시작" type="lime" icon="video" onPress={start} disabled={!ready} />
          )}
        </View>
      </SafeAreaView>
    </View>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    flex: { flex: 1 },
    root: { flex: 1, backgroundColor: colors.camera },
    top: { backgroundColor: 'rgba(28,31,35,0.55)' },
    viewport: { flex: 1 },
    rec: { position: 'absolute', top: space.xl + space.xs, left: space.xl + space.xs },
    bottom: { paddingHorizontal: space.screen, paddingTop: space.md, gap: space.md, backgroundColor: 'rgba(28,31,35,0.55)' },
  }),
);
