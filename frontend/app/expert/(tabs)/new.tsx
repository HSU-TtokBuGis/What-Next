import { useCallback, useState } from 'react';
import { Linking, StyleSheet, View } from 'react-native';
import { router, useFocusEffect } from 'expo-router';
import { useMicrophonePermissions } from 'expo-camera';
import { api, Equipment } from '../../../src/api';
import { Button } from '../../../src/components/Button';
import { InlineBanner, Loading, Sheet } from '../../../src/components/Feedback';
import { HomeHeader } from '../../../src/components/HomeHeader';
import { Icon } from '../../../src/components/Icon';
import { Screen, SelectCard } from '../../../src/components/Layout';
import { TextField } from '../../../src/components/TextField';
import { TextLink } from '../../../src/components/TextLink';
import { Txt } from '../../../src/components/Txt';
import { useAsync } from '../../../src/hooks/useAsync';
import { pickVideoFromGallery } from '../../../src/lib/pickVideo';
import { DRAFT_KEYS, drafts } from '../../../src/store/local';
import { equipmentSelection } from '../../../src/store/selection';
import { colors, space } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

/** S-11 새 작업: 대상 장비(S-04 목록 선택) → 작업 이름 → 촬영 시작 또는 갤러리 영상 */
export default function NewSkillScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const [title, setTitle] = useState('');
  const [equipment, setEquipment] = useState<Equipment | null>(null);
  // 목록에 없는 새 장비: 이름을 직접 적는다 (AI 서버는 장비를 이름으로만 구분한다)
  const [customName, setCustomName] = useState('');
  const [micPermission, requestMic] = useMicrophonePermissions();
  const [micSheet, setMicSheet] = useState(false);
  const [galleryDenied, setGalleryDenied] = useState(false);
  const equipments = useAsync(() => api.listEquipments(), []);

  // 화면에 돌아올 때마다: 임시 저장된 작업 이름 복원, QR 스캔으로 고른 장비 반영
  useFocusEffect(
    useCallback(() => {
      drafts.get(DRAFT_KEYS.newSkillTitle).then((t) => setTitle(t ?? ''));
      const picked = equipmentSelection.take();
      if (picked) {
        setEquipment(picked);
        setCustomName('');
      }
    }, []),
  );

  const changeTitle = (t: string) => {
    setTitle(t);
    drafts.set(DRAFT_KEYS.newSkillTitle, t);
  };

  const equipmentName = customName.trim() || equipment?.name || '';
  const ready = title.trim().length > 0 && !!equipmentName;
  const params = () => ({ title: title.trim(), equipmentId: equipmentName, equipmentName });

  const goRecord = () => router.push({ pathname: '/expert/record', params: params() });

  const startRecording = () => {
    // 마이크는 촬영을 처음 시작할 때 목적을 먼저 보여 주고 요청한다 (S-02 마이크 사용 안내, Figma 2.5-04).
    // 이미 거부했다면 촬영 화면이 권한 필요 안내를 보여 준다.
    if (micPermission?.granted || micPermission?.canAskAgain === false) goRecord();
    else setMicSheet(true);
  };

  const allowMic = async () => {
    setMicSheet(false);
    await requestMic();
    goRecord();
  };

  const pickFromGallery = async () => {
    const picked = await pickVideoFromGallery();
    if (picked === 'denied') {
      setGalleryDenied(true);
      return;
    }
    setGalleryDenied(false);
    if (!picked) return;
    router.push({
      pathname: '/expert/confirm',
      params: { ...params(), videoUri: picked.uri, durationSec: String(picked.durationSec), source: 'gallery' },
    });
  };

  return (
    <Screen
      withTabBar
      header={<HomeHeader title="새 작업" />}
      footer={
        <>
          {galleryDenied ? (
            <Button label="설정 열기" type="secondary" onPress={() => Linking.openSettings()} />
          ) : (
            <Button label="갤러리 영상 올리기" type="secondary" icon="image" disabled={!ready} onPress={pickFromGallery} />
          )}
          <Button label="촬영 시작" disabled={!ready} onPress={startRecording} />
        </>
      }
    >
      <View style={styles.group}>
        <View style={styles.labelRow}>
          <Txt variant="caption">대상 장비</Txt>
          <View style={styles.findRow}>
            <TextLink
              label="카메라로 인식"
              color={colors.lime800}
              onPress={() => router.push({ pathname: '/identify', params: { for: 'expert' } })}
            />
            <TextLink
              label="QR로 찾기"
              color={colors.textSecondary}
              onPress={() => router.push({ pathname: '/scan', params: { for: 'expert' } })}
            />
          </View>
        </View>
        {equipments.loading ? <Loading /> : null}
        {equipments.error ? (
          <InlineBanner
            title="장비 목록을 불러오지 못했어요"
            action={<Button label="다시 시도" type="secondary" onPress={equipments.reload} />}
          />
        ) : null}
        {equipments.data?.map((eq) => (
          <SelectCard
            key={eq.id}
            title={eq.name}
            description={`등록된 작업 ${eq.skillCount}개`}
            selected={!customName.trim() && equipment?.id === eq.id}
            onPress={() => {
              setEquipment(eq);
              setCustomName('');
            }}
          />
        ))}
        <TextField
          label="목록에 없으면 장비 이름 입력"
          placeholder="예: 3D 프린터"
          value={customName}
          onChangeText={setCustomName}
          returnKeyType="done"
          helper="같은 이름의 장비끼리 작업이 묶여요."
        />
      </View>

      {/* 장비를 먼저 고른 뒤 작업 이름을 적는다 */}
      <TextField label="작업 이름" placeholder="예: 노즐 교체" value={title} onChangeText={changeTitle} returnKeyType="done" />

      {galleryDenied ? (
        <InlineBanner title="갤러리 접근 권한이 꺼져 있어요" description="설정에서 권한을 허용하거나 카메라로 직접 촬영하세요." />
      ) : null}

      <Txt variant="caption" color={colors.textSecondary}>
        장비 앞에서 실제로 작업하며 말로 설명해 주세요. 2분 이내 영상을 권장해요.
      </Txt>

      <Sheet visible={micSheet} onClose={() => setMicSheet(false)}>
        {/* 권한 안내 바텀시트: 아이콘 24 + Heading · 설명 Body-S · 버튼 간격 8 */}
        <View style={styles.sheetTitle}>
          <Icon name="mic" />
          <Txt variant="heading" style={{ flex: 1 }}>
            마이크 사용 안내
          </Txt>
        </View>
        <Txt variant="bodyS" color={colors.gray700}>
          작업 과정을 음성으로 설명하면{'\n'}AI가 단계별 작업을 만드는 데 활용해요.{'\n\n'}거부하면 갤러리 영상만 등록할 수 있어요.
        </Txt>
        <View style={styles.sheetActions}>
          <Button label="마이크 권한 허용" onPress={allowMic} />
          <Button label="나중에" type="secondary" onPress={() => setMicSheet(false)} />
        </View>
      </Sheet>
    </Screen>
  );
}

const styles = StyleSheet.create({
  group: { gap: space.xs },
  labelRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  findRow: { flexDirection: 'row', gap: space.md },
  sheetTitle: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  sheetActions: { gap: space.xs, marginTop: space.xs },
});
