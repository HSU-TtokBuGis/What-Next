import { View } from 'react-native';
import { DarkTheme, DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { useFonts, NotoSansKR_400Regular, NotoSansKR_500Medium, NotoSansKR_700Bold } from '@expo-google-fonts/noto-sans-kr';
import * as SplashScreen from 'expo-splash-screen';
import { useEffect, useMemo } from 'react';
import { ToastHost } from '../src/components/Toast';
import { usePushNotifications } from '../src/hooks/usePushNotifications';
import { AuthProvider } from '../src/store/auth';
import { colors } from '../src/theme/tokens';
import { ThemeModeProvider, useTheme } from '../src/theme/theme';

// 글꼴을 불러오는 동안 기기 기본 스플래시(실제 빌드) / Expo Go 로딩 화면을 유지한다.
// 글꼴이 준비되면 내리고, 바로 이어서 Figma '앱 시작 · 준비 중' 화면(app/index.tsx)이 보인다.
SplashScreen.preventAutoHideAsync().catch(() => undefined);

export default function RootLayout() {
  // 다크 모드: 휴대폰 설정 + 계정 정보 시트에서 고른 모드 (src/theme/theme.tsx)
  return (
    <ThemeModeProvider>
      <AppRoot />
    </ThemeModeProvider>
  );
}

function AppRoot() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  const { scheme, ready } = useTheme();
  const [loaded, error] = useFonts({ NotoSansKR_400Regular, NotoSansKR_500Medium, NotoSansKR_700Bold });
  const fontsDone = loaded || !!error;

  useEffect(() => {
    if (fontsDone && ready) SplashScreen.hideAsync().catch(() => undefined);
  }, [fontsDone, ready]);

  // 화면 전환 중 비치는 바탕까지 테마 색으로 (흰 화면이 번쩍이지 않게)
  const navTheme = useMemo(() => {
    const base = scheme === 'dark' ? DarkTheme : DefaultTheme;
    return {
      ...base,
      colors: {
        ...base.colors,
        primary: colors.lime600,
        background: colors.background,
        card: colors.background,
        text: colors.graphite,
        border: colors.line,
      },
    };
  }, [scheme]);

  // 글꼴과 저장된 화면 모드를 읽는 동안은 기본 스플래시를 유지한다
  if (!fontsDone || !ready) return <View style={{ flex: 1, backgroundColor: colors.background }} />;

  return (
    <SafeAreaProvider>
      <ThemeProvider value={navTheme}>
        <AuthProvider>
          <StatusBar style={scheme === 'dark' ? 'light' : 'dark'} />
          <Stack
            screenOptions={{
              headerShown: false,
              contentStyle: { backgroundColor: colors.background },
              animation: 'slide_from_right',
            }}
          />
          <ToastHost />
          <PushNotifications />
        </AuthProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}

/** 푸시 토큰 등록 · 알림 누르면 요청 상세 열기 (로그인 정보가 필요해서 AuthProvider 안에 둔다) */
function PushNotifications() {
  usePushNotifications();
  return null;
}
