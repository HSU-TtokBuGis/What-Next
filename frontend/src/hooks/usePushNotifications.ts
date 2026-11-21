import { useEffect, useRef, useState } from 'react';
import { router, usePathname } from 'expo-router';
import { api } from '../api';
import { getExpoPushToken, onHelpAnswerOpened } from '../lib/push';
import { useAuth } from '../store/auth';

/**
 * 푸시 알림 (백엔드 PR #22)
 * - 수행자로 로그인하면(저장된 로그인 복원 포함) 이 기기의 Expo 푸시 토큰을 백엔드에 등록한다.
 *   전수자가 도움 요청에 답하면 백엔드가 요청을 보낸 수행자에게 알림을 보낸다.
 * - 알림을 누르면 그 요청의 상세(S-30)를 연다. 앱이 알림으로 켜졌으면 시작 화면이 홈으로 보낸 뒤에 연다.
 */
export function usePushNotifications() {
  const { ready, user } = useAuth();
  const pathname = usePathname();
  const registered = useRef<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);

  // 토큰 등록: 같은 계정·같은 토큰이면 앱이 켜져 있는 동안 한 번만.
  // 수행자 화면에 들어온 뒤에 한다 → 알림 권한 창이 로그인 직후 카메라 권한 화면과 겹치지 않게
  const inPerformer = pathname.startsWith('/performer');
  useEffect(() => {
    if (!user || user.role !== 'PERFORMER' || !inPerformer) return;
    let alive = true;
    (async () => {
      const token = await getExpoPushToken();
      const key = token && `${user.id}:${token}`;
      if (!alive || !key || registered.current === key) return;
      try {
        await api.registerPushToken(token);
        registered.current = key;
      } catch (e) {
        // 등록이 안 돼도 앱 사용에는 지장이 없다 (알림만 안 온다) → 다음 로그인·앱 실행 때 다시 시도
        if (__DEV__) console.warn('[push] 토큰 등록 실패', e);
      }
    })();
    return () => {
      alive = false;
    };
  }, [user, inPerformer]);

  useEffect(() => onHelpAnswerOpened(setPending), []);

  // 알림으로 들어온 요청 열기
  useEffect(() => {
    if (!pending || !ready) return;
    // 로그아웃 상태 · 전수자 계정이면 열지 않는다 (로그인 화면 · 전수자 홈 그대로)
    if (!user || user.role !== 'PERFORMER') {
      setPending(null);
      return;
    }
    // 시작 화면 · 카메라 권한 화면을 지나 수행자 화면에 들어온 뒤에 연다
    if (!pathname.startsWith('/performer')) return;
    setPending(null);
    router.push({ pathname: '/performer/requests/[id]', params: { id: pending } });
  }, [pending, ready, user, pathname]);
}
