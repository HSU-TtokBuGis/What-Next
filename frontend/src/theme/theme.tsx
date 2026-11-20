import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { useColorScheme } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { ColorScheme, setColorScheme } from './tokens';

/** 화면 모드: 휴대폰 설정 따르기 / 항상 라이트 / 항상 다크 */
export type ThemeMode = 'system' | 'light' | 'dark';

const KEY = 'wn.theme-mode.v1';

type ThemeValue = {
  /** 사용자가 고른 모드 */
  mode: ThemeMode;
  /** 지금 화면에 적용된 테마 */
  scheme: ColorScheme;
  setMode: (mode: ThemeMode) => void;
  /** 저장된 모드를 읽었는지 (읽기 전에는 화면을 그리지 않아 깜빡임을 막는다) */
  ready: boolean;
};

const ThemeContext = createContext<ThemeValue>({ mode: 'system', scheme: 'light', setMode: () => undefined, ready: true });

/**
 * 다크 모드: 기본은 휴대폰 설정을 따르고, 계정 정보 시트에서 시스템·라이트·다크를 직접 고를 수 있다.
 * 고른 모드는 기기에 저장한다 (계정과 상관없이 이 기기에서 같은 모드).
 */
export function ThemeModeProvider({ children }: { children: ReactNode }) {
  const system = useColorScheme();
  const [mode, setModeState] = useState<ThemeMode>('system');
  const [ready, setReady] = useState(false);

  useEffect(() => {
    AsyncStorage.getItem(KEY)
      .then((saved) => {
        if (saved === 'system' || saved === 'light' || saved === 'dark') setModeState(saved);
      })
      .catch(() => undefined)
      .finally(() => setReady(true));
  }, []);

  const scheme: ColorScheme = mode === 'system' ? (system === 'dark' ? 'dark' : 'light') : mode;
  // 자식 화면이 그려지기 전에 색 값을 이 테마로 맞춘다 (colors.* · themedStyles가 이 값을 읽는다)
  setColorScheme(scheme);

  const setMode = useCallback((next: ThemeMode) => {
    setModeState(next);
    AsyncStorage.setItem(KEY, next).catch(() => undefined);
  }, []);

  const value = useMemo(() => ({ mode, scheme, setMode, ready }), [mode, scheme, setMode, ready]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

/**
 * 테마 구독: 화면(라우트) 컴포넌트에서 한 번 부르면 테마가 바뀔 때 그 화면 전체가 새 색으로 다시 그려진다.
 */
export function useTheme() {
  return useContext(ThemeContext);
}
