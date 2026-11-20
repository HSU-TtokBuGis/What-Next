import { useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { CameraView } from 'expo-camera';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api, isNetworkError } from '../src/api';
import { Button } from '../src/components/Button';
import { CameraFrame } from '../src/components/CameraFrame';
import { InlineBanner } from '../src/components/Feedback';
import { AppBar } from '../src/components/Layout';
import { Txt } from '../src/components/Txt';
import { useAsync } from '../src/hooks/useAsync';
import { equipmentSelection, parseEquipmentQr } from '../src/store/selection';
import { colors, space, themedStyles } from '../src/theme/tokens';
import { useTheme } from '../src/theme/theme';

/**
 * S-21 QR 스캔 (전체 화면): 장비에 붙은 QR로 장비를 특정한다.
 * for=performer → 그 장비의 작업 선택(S-22)으로 / for=expert → 새 작업(S-11)의 대상 장비로
 */
export default function ScanScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const { for: target } = useLocalSearchParams<{ for?: 'performer' | 'expert' }>();
  const equipments = useAsync(() => api.listEquipments(), []);
  const [message, setMessage] = useState<string | null>(null);
  const handled = useRef(false);
  const lastData = useRef<string | null>(null);

  const onScanned = ({ data }: { data: string }) => {
    if (handled.current || !equipments.data || data === lastData.current) return;
    lastData.current = data;
    const eq = parseEquipmentQr(data, equipments.data);
    if (!eq) {
      setMessage('등록되지 않은 QR 코드예요. 장비에 붙은 What-Next QR을 비춰 주세요.');
      // 같은 QR을 계속 비추고 있어도 잠시 뒤 다시 인식하도록
      setTimeout(() => (lastData.current = null), 2000);
      return;
    }
    handled.current = true;
    if (target === 'expert') {
      equipmentSelection.set(eq);
      router.back();
    } else {
      router.replace({ pathname: '/performer/skills/[equipmentId]', params: { equipmentId: eq.id } });
    }
  };

  return (
    <View style={styles.root}>
      <CameraView
        style={StyleSheet.absoluteFill}
        facing="back"
        barcodeScannerSettings={{ barcodeTypes: ['qr'] }}
        onBarcodeScanned={onScanned}
      />
      <SafeAreaView style={{ flex: 1 }} edges={['top', 'bottom']}>
        <View style={styles.top}>
          <AppBar title="QR 코드로 찾기" dark close />
        </View>
        <View style={styles.viewport}>
          <View style={styles.square}>
            <CameraFrame inset={0} />
          </View>
        </View>
        <View style={styles.bottom}>
          {equipments.error ? (
            <InlineBanner
              tone={isNetworkError(equipments.error) ? 'offline' : 'error'}
              title={isNetworkError(equipments.error) ? '네트워크 연결이 필요합니다' : '장비 정보를 불러오지 못했어요'}
              action={<Button label="다시 시도" type="secondary" onPress={equipments.reload} />}
            />
          ) : message ? (
            <InlineBanner title={message} />
          ) : (
            <Txt variant="camera" color={colors.white} center>
              장비에 붙은 QR 코드를{'\n'}네모 안에 비춰 주세요
            </Txt>
          )}
          <Button label="장비 목록에서 고르기" type="secondary" onPress={() => router.back()} />
        </View>
      </SafeAreaView>
    </View>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    root: { flex: 1, backgroundColor: colors.camera },
    top: { backgroundColor: 'rgba(28,31,35,0.55)' },
    viewport: { flex: 1, alignItems: 'center', justifyContent: 'center' },
    square: { width: 280, height: 280 },
    bottom: {
      paddingHorizontal: space.screen,
      paddingTop: space.md,
      paddingBottom: space.sm,
      gap: space.md,
      backgroundColor: 'rgba(28,31,35,0.55)',
    },
  }),
);
