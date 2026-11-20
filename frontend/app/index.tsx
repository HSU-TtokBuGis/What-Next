import { useEffect, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { Redirect } from 'expo-router';
import { useCameraPermissions } from 'expo-camera';
import { SplashLogo } from '../src/components/Brand';
import { LoadingDots } from '../src/components/Feedback';
import { Txt } from '../src/components/Txt';
import { roleHome, useAuth } from '../src/store/auth';
import { colors, space, themedStyles } from '../src/theme/tokens';
import { useTheme } from '../src/theme/theme';

/** 앱을 켤 때 '앱 시작 · 준비 중' 화면을 보여 주는 최소 시간 (준비가 더 빨리 끝나도 이만큼은 보인다) */
const SPLASH_MIN_MS = 1500;
/** 앱 실행 중 한 번만: 로그인 직후 등으로 이 화면에 다시 들어오면 기다리지 않고 바로 이동 */
let splashShown = false;

/** 앱 시작 · 준비 중 (Figma All UI › 로딩 › 앱 시작 · 준비 중): 로그인 여부 → 카메라 권한(앱 필수) → 역할별 홈 */
export default function Index() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const { ready, user } = useAuth();
  const [permission] = useCameraPermissions();
  const [minDone, setMinDone] = useState(splashShown);

  useEffect(() => {
    if (splashShown) return;
    const t = setTimeout(() => {
      splashShown = true;
      setMinDone(true);
    }, SPLASH_MIN_MS);
    return () => clearTimeout(t);
  }, []);

  if (!ready || !permission || !minDone) {
    return (
      // Figma: 360×800 화면 정가운데에 '브랜드와 시작 안내' 묶음(320×268)
      // 로고와 영문 서비스명(로고 144×96 · 16 · WhatNext) → 32 → 서비스 메시지 → 32 → 로딩 점 3개 · 12 · 앱 준비 안내
      <View style={styles.root} accessibilityLabel="앱을 준비하고 있어요">
        <View style={styles.group}>
          <SplashLogo />
          <Txt variant="bodyS" center>
            작업을 함께 해결해요
          </Txt>
          <View style={styles.status}>
            <LoadingDots />
            <Txt variant="caption" color={colors.gray700} center>
              앱을 준비하고 있어요
            </Txt>
          </View>
        </View>
      </View>
    );
  }
  if (!user) return <Redirect href="/login" />;
  if (!permission.granted) return <Redirect href="/permission" />;
  return <Redirect href={roleHome(user.role)} />;
}

const styles = themedStyles(() =>
  StyleSheet.create({
    // 상태 표시줄까지 포함한 전체 화면 기준 가운데 (Figma와 같은 위치)
    root: { flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.background },
    group: { width: 320, alignItems: 'center', gap: space.xl },
    status: { alignItems: 'center', gap: space.sm },
  }),
);
