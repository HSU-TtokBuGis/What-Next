import { useEffect, useRef, useState } from 'react';
import { router, usePathname } from 'expo-router';
import { api } from '../api';
import { getExpoPushToken, onHelpNotificationOpened } from '../lib/push';
import { useAuth } from '../store/auth';

/** 역할별 화면 영역: 시작 화면 · 권한 화면을 지나 이 경로 아래로 들어온 뒤에 토큰 등록 · 알림 열기를 한다 */
const AREA = { PERFORMER: '/performer', EXPERT: '/expert' } as const;

/**
 * 푸시 알림
 * - 로그인하면(저장된 로그인 복원 포함) 이 기기의 Expo 푸시 토큰을 백엔드에 등록한다. 수행자 · 전수자 모두.
 *   같은 토큰을 다시 보내면 백엔드가 지금 계정으로 옮기므로, 이 기기에는 마지막으로 로그인한 계정의 알림이 온다.
 *   - 수행자: 전수자가 내 도움 요청에 답하면 (백엔드 PR #22)
 *   - 전수자: 같은 조직에 새 도움 요청이 오면 (백엔드 PR #26)
 * - 알림을 누르면 지금 계정의 역할에 맞는 요청 상세를 연다.
 *   수행자 → 보낸 도움 요청 상세(S-30) · 전수자 → 받은 도움 요청 상세 · 답변(S-18).
 *   앱이 알림으로 켜졌으면 시작 화면이 홈으로 보낸 뒤에 연다.
 */
export function usePushNotifications() {
  const { ready, user } = useAuth();
  const pathname = usePathname();
  const registered = useRef<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);

  // 지금 계정의 화면 영역에 들어와 있는가 (알림 권한 창이 로그인 직후 카메라 권한 화면과 겹치지 않게)
  const inArea = !!user && pathname.startsWith(AREA[user.role]);

  // 토큰 등록: 같은 계정 · 같은 토큰이면 앱이 켜져 있는 동안 한 번만
  useEffect(() => {
    if (!user || !inArea) return;
    let alive = true;
    (async () => {
      const token = await getExpoPushToken();
      const key = token && `${user.id}:${token}`;
      if (!alive || !key || registered.current === key) return;
      try {
        await api.registerPushToken(token);
        registered.current = key;
      } catch (e) {
        // 등록이 안 돼도 앱 사용에는 지장이 없다 (알림만 안 온다) → 다음 로그인 · 앱 실행 때 다시 시도
        if (__DEV__) console.warn('[push] 토큰 등록 실패', e);
      }
    })();
    return () => {
      alive = false;
    };
  }, [user, inArea]);

  useEffect(() => onHelpNotificationOpened(setPending), []);

  // 알림으로 들어온 요청 열기
  useEffect(() => {
    if (!pending || !ready) return;
    // 로그아웃 상태면 열지 않는다 (로그인 화면 그대로)
    if (!user) {
      setPending(null);
      return;
    }
    // 시작 화면 · 카메라 권한 화면을 지나 역할 화면에 들어온 뒤에 연다
    if (!inArea) return;
    setPending(null);
    if (user.role === 'EXPERT') router.push({ pathname: '/expert/help/[id]', params: { id: pending } });
    else router.push({ pathname: '/performer/requests/[id]', params: { id: pending } });
  }, [pending, ready, user, inArea]);
}
