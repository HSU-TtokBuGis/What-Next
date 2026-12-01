import { useCallback, useEffect, useRef, useState } from 'react';
import { BackHandler, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { useVideoPlayer, VideoView } from 'expo-video';
import { api, errorMessage, isCancelled, isNetworkError } from '../../src/api';
import { Button } from '../../src/components/Button';
import { Chip } from '../../src/components/Chip';
import { ConfirmDialog, InlineBanner } from '../../src/components/Feedback';
import { AppBar, Card, ProgressBar, Screen } from '../../src/components/Layout';
import { Icon } from '../../src/components/Icon';
import { toast } from '../../src/components/Toast';
import { Txt } from '../../src/components/Txt';
import { isOnline } from '../../src/hooks/useNetwork';
import { DRAFT_KEYS, drafts, pendingUploads } from '../../src/store/local';
import { uploadQueue } from '../../src/store/uploadQueue';
import { formatDuration } from '../../src/lib/labels';
import { colors, iconSize, radius, space, themedStyles } from '../../src/theme/tokens';
import { useTheme } from '../../src/theme/theme';

type Params = {
  title: string;
  equipmentId: string;
  equipmentName: string;
  videoUri: string;
  durationSec?: string;
  /** camera: 앱에서 촬영 / gallery: 갤러리에서 고름 (나갈 때 안내 문구가 다르다) */
  source?: 'camera' | 'gallery';
};

/** S-13 촬영 확인·등록: 미리보기 → 업로드 → AI 분석 요청 → 내 작업(S-10)으로 */
export default function ConfirmScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const p = useLocalSearchParams<Params>();
  const player = useVideoPlayer(p.videoUri, (pl) => {
    pl.loop = false;
  });
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState<string | null>(null);
  // 업로드가 끊겨서 실패했는가 → [연결되면 자동으로 올리기]를 보여 준다
  const [networkFailed, setNetworkFailed] = useState(false);
  const [confirmLeave, setConfirmLeave] = useState(false);
  const [confirmStop, setConfirmStop] = useState(false);
  const upload = useRef<AbortController | null>(null);
  const fromGallery = p.source === 'gallery';
  // 화면을 떠난 뒤 업로드가 끝나도 다른 화면에서 갑자기 이동하지 않게
  const alive = useRef(true);
  useEffect(
    () => () => {
      alive.current = false;
    },
    [],
  );
  // 이 화면이 열려 있는 동안은 이 화면이 직접 올린다 → 자동 전송이 같은 영상을 함께 올리지 않게 잡아 둔다
  useEffect(() => {
    uploadQueue.hold(p.videoUri);
    return () => uploadQueue.release(p.videoUri);
  }, [p.videoUri]);
  const pending = {
    title: p.title,
    equipmentId: p.equipmentId,
    equipmentName: p.equipmentName,
    videoUri: p.videoUri,
    durationSec: p.durationSec ?? '0',
    source: fromGallery ? ('gallery' as const) : ('camera' as const),
  };

  // 뒤로가기(S-06): 업로드 중이면 멈출지, 아니면 등록하지 않은 영상을 삭제하고 나갈지 묻는다 (UI 설계 2.3·2.4)
  const askBack = useCallback(() => (upload.current ? setConfirmStop(true) : setConfirmLeave(true)), []);
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      askBack();
      return true;
    });
    return () => sub.remove();
  }, [askBack]);

  /** 내 작업으로 돌아간다 (전송 대기 카드가 맨 위에 보인다) */
  const goHome = () => {
    player.pause();
    router.dismissAll();
    router.navigate('/expert');
  };

  const register = async () => {
    setError(null);
    setNetworkFailed(false);
    // 오프라인 등록: 오류 대신 전송 대기로 저장하고 돌아간다 → 연결되면 자동으로 올린다 (12주차 시나리오 ③·④)
    if (!(await isOnline())) {
      await pendingUploads.save({ ...pending, auto: true });
      await drafts.clear(DRAFT_KEYS.newSkillTitle);
      toast.show('오프라인이라 전송 대기로 저장했어요. 연결되면 자동으로 올려요.', 3500);
      goHome();
      return;
    }
    setUploading(true);
    setProgress(0);
    // 업로드 도중 앱이 꺼져도 '전송 대기'로 남아, 다음에 앱을 열면 자동으로 다시 올리게 먼저 기록
    await pendingUploads.save({ ...pending, auto: true });
    const controller = new AbortController();
    upload.current = controller;
    try {
      await api.createSkill({ title: p.title, equipmentName: p.equipmentName, videoUri: p.videoUri }, setProgress, controller.signal);
      await pendingUploads.remove(p.videoUri);
      await drafts.clear(DRAFT_KEYS.newSkillTitle);
      if (!alive.current) return;
      player.pause();
      router.dismissAll();
      router.navigate('/expert');
    } catch (e) {
      // [업로드 멈추기]: 오류가 아니라 등록 전 상태로 돌아간다
      if (isCancelled(e) || !alive.current) return;
      setNetworkFailed(isNetworkError(e));
      setError(
        isNetworkError(e)
          ? '인터넷 연결이 끊겼어요.\n영상은 기기에 그대로 있어요.'
          : `${errorMessage(e, '잠시 후 다시 시도해 주세요.')}\n영상은 기기에 그대로 있어요.`,
      );
    } finally {
      upload.current = null;
      if (alive.current) setUploading(false);
    }
  };

  const stopUpload = () => {
    setConfirmStop(false);
    upload.current?.abort();
    // 사용자가 멈춘 영상은 자동으로 다시 올리지 않는다 (내 작업의 [다시 올리기]로 직접)
    void pendingUploads.save({ ...pending, auto: false });
    toast.show('업로드를 멈췄어요. 영상은 기기에 그대로 있어요.');
  };

  const retake = () => {
    player.pause();
    pendingUploads.remove(p.videoUri);
    router.replace({ pathname: '/expert/record', params: { title: p.title, equipmentId: p.equipmentId, equipmentName: p.equipmentName } });
  };

  const duration = Number(p.durationSec ?? 0);

  return (
    <Screen
      header={<AppBar title="촬영 확인·등록" onBack={askBack} />}
      footer={
        error ? (
          // FR01-E3 업로드 실패
          <>
            <Button label="다시 올리기" onPress={register} />
            {networkFailed ? (
              // 연결이 끊겨 실패: 전송 대기로 두면 연결이 돌아올 때 자동으로 올린다
              <Button
                label="연결되면 자동으로 올리기"
                type="secondary"
                onPress={async () => {
                  await pendingUploads.save({ ...pending, auto: true });
                  toast.show('전송 대기로 저장했어요. 연결되면 자동으로 올려요.', 3500);
                  goHome();
                }}
              />
            ) : (
              <Button
                label="나중에 하기"
                type="secondary"
                onPress={async () => {
                  // 내 작업 맨 위에 '전송 대기' 카드로 남는다 (직접 [다시 올리기]로 올린다)
                  await pendingUploads.save({ ...pending, auto: false });
                  goHome();
                }}
              />
            )}
          </>
        ) : (
          <>
            {/* 업로드 중: 진행률 버튼(비활성) + [업로드 멈추기] — 3초 넘는 요청에는 취소를 둔다 (NFR-P06) */}
            <Button label={uploading ? `업로드 중 · ${progress}%` : '등록하고 AI 분석 시작'} disabled={uploading} onPress={register} />
            {uploading ? (
              <Button label="업로드 멈추기" type="secondary" onPress={() => setConfirmStop(true)} />
            ) : (
              <Button label="다시 촬영" type="secondary" onPress={retake} />
            )}
          </>
        )
      }
    >
      {/* 영상 미리보기: camera 바탕 · 모서리 12 (업로드 실패 시 낮게).
          재생 조작 버튼을 가리지 않도록 영상 위에는 아무것도 올리지 않는다 — 길이·상태는 아래 정보로 */}
      <View style={[styles.video, error ? styles.videoSmall : null]}>
        <VideoView player={player} style={StyleSheet.absoluteFill} nativeControls contentFit="contain" />
      </View>

      {error ? (
        <>
          <View style={styles.chips}>
            <Chip label="전송 대기" tone="muted" fixed />
            <Chip label={`${p.title} · ${p.equipmentName}`} tone="source" style={styles.flex} />
          </View>
          {/* 패턴 A · 업로드 실패: 경고 48 · Title · Body-S text/secondary · 간격 16 */}
          <View style={styles.failed}>
            <Icon name="alert-circle" size={iconSize.hero} color={colors.error} />
            <Txt variant="title" center>
              영상을 올리지 못했어요
            </Txt>
            <Txt variant="bodyS" color={colors.textSecondary} center>
              {error}
            </Txt>
            <Txt variant="bodyS" color={colors.textSecondary} center>
              입력한 작업 이름도 그대로예요.
            </Txt>
          </View>
        </>
      ) : (
        <>
          {/* 등록 정보: 라벨 Caption · 값 Body-Strong (간격 8), 두 항목 간격 16 */}
          <View style={styles.infoGroup}>
            <View style={styles.info}>
              <Txt variant="caption" color={colors.textSecondary}>
                작업 이름
              </Txt>
              <Txt variant="bodyStrong">{p.title}</Txt>
            </View>
            <View style={styles.info}>
              <Txt variant="caption" color={colors.textSecondary}>
                대상 장비
              </Txt>
              <Txt variant="bodyStrong">{p.equipmentName}</Txt>
            </View>
            {duration > 0 ? (
              <View style={styles.info}>
                <Txt variant="caption" color={colors.textSecondary}>
                  영상 길이
                </Txt>
                <Txt variant="bodyStrong">{formatDuration(duration)}</Txt>
              </View>
            ) : null}
          </View>
          {uploading ? (
            <Card>
              <Txt variant="caption" color={colors.success}>
                영상 업로드 중 · {progress}%
              </Txt>
              <ProgressBar value={progress} height={4} />
              <Txt variant="caption" color={colors.textSecondary}>
                업로드가 끝나면 AI 분석이 시작돼요.{'\n'}분석을 통해 작업 절차를 만들어요.
              </Txt>
            </Card>
          ) : (
            <InlineBanner tone="info" title="AI 분석 안내" description="2분 영상 기준 분석에 최대 5분이 걸릴 수 있어요." />
          )}
        </>
      )}

      {/* 촬영한 영상은 나가면 지워진다 → 위험 동작 확인 / 갤러리 영상은 원본이 그대로라 '등록하지 않고 나가기'만 확인 */}
      <ConfirmDialog
        visible={confirmLeave}
        title={fromGallery ? '등록하지 않고 나갈까요?' : '등록하지 않은 영상'}
        description={
          fromGallery
            ? '고른 영상은 등록되지 않아요.\n갤러리의 원본 영상은 그대로 있어요.'
            : '나가면 촬영한 영상이 삭제돼요.\n삭제 후에는 복구할 수 없어요.'
        }
        confirmLabel={fromGallery ? '나가기' : '삭제하고 나가기'}
        destructive={!fromGallery}
        onCancel={() => setConfirmLeave(false)}
        onConfirm={() => {
          setConfirmLeave(false);
          player.pause();
          pendingUploads.remove(p.videoUri);
          router.back();
        }}
      />

      <ConfirmDialog
        visible={confirmStop}
        title="업로드를 멈출까요?"
        description="지금까지 올린 내용은 사라져요. 영상과 입력한 내용은 기기에 그대로 있어요."
        confirmLabel="업로드 멈추기"
        cancelLabel="계속 올리기"
        destructive
        onCancel={() => setConfirmStop(false)}
        onConfirm={stopUpload}
      />
    </Screen>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    video: {
      height: 240,
      borderRadius: radius.card,
      overflow: 'hidden',
      backgroundColor: colors.camera,
    },
    videoSmall: { height: 176 },
    flex: { flex: 1 },
    chips: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
    // 등록 정보: 작업 이름 · 대상 장비 · 영상 길이 (간격 16)
    infoGroup: { gap: space.md },
    info: { gap: space.xs },
    failed: { alignItems: 'center', gap: space.md },
  }),
);
