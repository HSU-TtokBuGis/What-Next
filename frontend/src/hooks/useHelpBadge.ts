import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { usePathname } from 'expo-router';
import { api, Role } from '../api';
import { onHelpAnswerReceived } from '../lib/push';
import { seenAnswers } from '../store/local';
import { useInterval } from './useAsync';
import { useOnline } from './useNetwork';

/** 배지 갱신 주기 (ms): 푸시 알림을 못 받는 환경에서도 새 요청·답변을 알아채는 용도 */
const BADGE_INTERVAL = 30_000;
/** 수행자의 [보낸 도움 요청] 탭 경로 — 이 탭을 열면 도착한 답변을 모두 본 것으로 친다 */
const PERFORMER_REQUESTS = '/performer/requests';
/** 하단 탭이 보이는 화면들. 레슨·상세처럼 탭이 가려진 화면에서는 배지를 다시 세지 않는다 */
const TAB_PATHS: Record<Role, string[]> = {
  PERFORMER: ['/performer', '/performer/saved', PERFORMER_REQUESTS],
  EXPERT: ['/expert', '/expert/new', '/expert/help'],
};

/**
 * 하단 탭 숫자 배지 (FR-06·07 알림 보완, 요구사항 5. 데이터 '푸시가 안 와도 목록에서 확인')
 * - 전수자 [도움 요청]: 아직 답하지 않은 요청 수
 * - 수행자 [보낸 도움 요청]: 도착했지만 아직 보지 않은 답변 수 (탭을 열면 0)
 * 탭 화면에 있을 때만 다시 센다: 탭을 옮길 때 · 앱으로 돌아올 때 · 30초마다(온라인) · 답변 알림이 왔을 때.
 * 실패하면 이전 숫자를 그대로 둔다.
 */
export function useHelpBadge(role: Role) {
  const [count, setCount] = useState(0);
  const pathname = usePathname();
  const online = useOnline();
  const onTab = TAB_PATHS[role].includes(pathname);

  const refresh = useCallback(async () => {
    try {
      if (role === 'EXPERT') {
        const list = await api.listReceivedHelpRequests();
        setCount(list.filter((h) => h.status === 'UNANSWERED').length);
        return;
      }
      const list = await api.listMyHelpRequests();
      const answered = list.filter((h) => h.status === 'ANSWERED').map((h) => h.id);
      if (pathname === PERFORMER_REQUESTS) {
        await seenAnswers.add(answered);
        setCount(0);
        return;
      }
      const seen = await seenAnswers.list();
      setCount(answered.filter((id) => !seen.includes(id)).length);
    } catch {
      // 오프라인·서버 오류: 배지는 이전 값 유지
    }
  }, [role, pathname]);

  // 탭 화면에 들어오거나 탭을 옮겼을 때
  useEffect(() => {
    if (onTab) refresh();
  }, [onTab, refresh]);

  // 앱으로 돌아왔을 때 (탭 화면일 때만)
  const latest = useRef({ onTab, refresh });
  latest.current = { onTab, refresh };
  useEffect(() => {
    const sub = AppState.addEventListener('change', (st) => {
      if (st === 'active' && latest.current.onTab) latest.current.refresh();
    });
    return () => sub.remove();
  }, []);

  // 답변 알림이 왔을 때: 바로 다시 센다 (수행자)
  useEffect(() => (role === 'PERFORMER' ? onHelpAnswerReceived(() => latest.current.refresh()) : undefined), [role]);

  useInterval(refresh, online && onTab ? BADGE_INTERVAL : null);

  return count;
}
