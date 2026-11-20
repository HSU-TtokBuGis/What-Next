import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { Alert } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { router } from 'expo-router';
import { api } from '../api';
import { USE_MOCK } from '../api/config';
import { onUnauthorized, setAuthToken } from '../api/http';
import { restoreMockUser } from '../api/mock';
import { setStorageUser } from './local';
import type { AuthResult, Role, SignupInput, User } from '../api/types';

const KEY = 'wn.session.v1';

type Session = { token: string; user: User };

type AuthContextValue = {
  ready: boolean;
  user: User | null;
  signIn: (input: { email: string; password: string; role: Role; organizationId: string }) => Promise<User>;
  /** 회원가입 후 바로 로그인 상태로 */
  signUp: (input: SignupInput) => Promise<User>;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [session, setSession] = useState<Session | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const raw = await AsyncStorage.getItem(KEY);
        if (raw) {
          const saved = JSON.parse(raw) as Session;
          setAuthToken(saved.token);
          setStorageUser(saved.user.id);
          if (USE_MOCK) restoreMockUser(saved.user);
          setSession(saved);
        }
      } finally {
        setReady(true);
      }
    })();
  }, []);

  const start = useCallback(async (res: AuthResult) => {
    setAuthToken(res.token);
    setStorageUser(res.user.id);
    await AsyncStorage.setItem(KEY, JSON.stringify(res));
    setSession(res);
    return res.user;
  }, []);

  const signIn = useCallback<AuthContextValue['signIn']>(async (input) => start(await api.login(input)), [start]);
  const signUp = useCallback<AuthContextValue['signUp']>(async (input) => start(await api.signup(input)), [start]);

  const signOut = useCallback(async () => {
    setAuthToken(null);
    // 기기 저장 데이터는 지우지 않는다 → 같은 계정으로 다시 로그인하면 돌아온다
    setStorageUser(null);
    if (USE_MOCK) restoreMockUser(null);
    await AsyncStorage.removeItem(KEY);
    setSession(null);
  }, []);

  // 서버가 401을 주면(토큰 만료) 한 번만 안내하고 로그인 화면으로 보낸다
  useEffect(() => {
    let handling = false;
    onUnauthorized(async () => {
      if (handling) return;
      handling = true;
      await signOut();
      Alert.alert('다시 로그인해 주세요', '로그인이 만료됐어요.');
      router.replace('/login');
      handling = false;
    });
    return () => onUnauthorized(null);
  }, [signOut]);

  const value = useMemo(() => ({ ready, user: session?.user ?? null, signIn, signUp, signOut }), [ready, session, signIn, signUp, signOut]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}

export const roleHome = (role: Role) => (role === 'EXPERT' ? '/expert' : '/performer');
