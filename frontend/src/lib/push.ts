import { Platform } from 'react-native';
import Constants, { ExecutionEnvironment } from 'expo-constants';

type NotificationsModule = typeof import('expo-notifications');
type NotificationResponse = import('expo-notifications').NotificationResponse;
type Notification = import('expo-notifications').Notification;

/**
 * 원격 푸시를 받을 수 있는 실행 환경인가.
 * 웹 ✕, Android Expo Go ✕ (SDK 53부터 Expo Go에서 빠졌다 → APK·개발 빌드에서 확인), iPhone Expo Go ○
 */
export const pushSupported =
  Platform.OS !== 'web' && !(Platform.OS === 'android' && Constants.executionEnvironment === ExecutionEnvironment.StoreClient);

// 지원하지 않는 환경에서는 모듈을 불러오지 않는다 (Android Expo Go는 불러오기만 해도 오류 안내가 뜬다)
const N: NotificationsModule | null = pushSupported ? (require('expo-notifications') as NotificationsModule) : null;

// 앱을 보고 있을 때 온 알림도 위쪽 배너로 보여 준다
N?.setNotificationHandler({
  handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false }),
});

/** Expo 푸시 토큰을 받으려면 EAS 프로젝트 id가 필요하다 (npx eas init → app.json extra.eas.projectId) */
function projectId(): string | null {
  const id: unknown = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
  return typeof id === 'string' && id ? id : null;
}

/**
 * 알림 권한을 받고 Expo 푸시 토큰을 돌려준다.
 * 받을 수 없으면 null: 지원하지 않는 환경 · 권한 거부 · 시뮬레이터 · projectId 없음 → 알림만 안 올 뿐 앱은 그대로 쓴다
 */
export async function getExpoPushToken(): Promise<string | null> {
  if (!N) return null;
  const pid = projectId();
  if (!pid) {
    if (__DEV__) console.warn('[push] app.json에 extra.eas.projectId가 없어서 푸시 토큰을 받지 않아요 (npx eas init)');
    return null;
  }
  try {
    // Android 13+: 알림 채널이 있어야 권한 창이 뜬다
    if (Platform.OS === 'android') {
      await N.setNotificationChannelAsync('default', { name: '기본 알림', importance: N.AndroidImportance.DEFAULT });
    }
    let { status } = await N.getPermissionsAsync();
    if (status !== 'granted') ({ status } = await N.requestPermissionsAsync());
    if (status !== 'granted') return null;
    return (await N.getExpoPushTokenAsync({ projectId: pid })).data;
  } catch (e) {
    if (__DEV__) console.warn('[push] 푸시 토큰을 받지 못했어요', e);
    return null;
  }
}

/** 알림 데이터의 도움 요청 id. 백엔드가 data: { requestId }로 보낸다 */
function requestIdOf(n: Notification): string | null {
  const id: unknown = n.request.content.data?.requestId;
  return typeof id === 'string' || typeof id === 'number' ? String(id) : null;
}

/**
 * 앱을 보고 있는 동안 도움 요청 알림이 도착했을 때 (배지 · 목록 바로 갱신). 해제 함수를 돌려준다.
 * 수행자: 전수자 답변 도착 (백엔드 PR #22) · 전수자: 같은 조직의 새 도움 요청 (백엔드 PR #26). 둘 다 data: { requestId }
 */
export function onHelpNotificationReceived(handler: (requestId: string) => void): () => void {
  if (!N) return () => undefined;
  const sub = N.addNotificationReceivedListener((n) => {
    const id = requestIdOf(n);
    if (id) handler(id);
  });
  return () => sub.remove();
}

/** 같은 알림을 두 번 처리하지 않는다 (앱이 알림으로 켜진 경우 '마지막 응답'과 리스너가 겹칠 수 있다) */
const handled = new Set<string>();

/**
 * 도움 요청 알림을 눌렀을 때 (수행자: 답변 도착 · 전수자: 새 요청). 백엔드가 data: { requestId }로 보낸다.
 * 앱이 꺼져 있다가 알림으로 켜진 경우와 켜져 있을 때 모두 handler(requestId)를 부른다. 해제 함수를 돌려준다
 */
export function onHelpNotificationOpened(handler: (requestId: string) => void): () => void {
  if (!N) return () => undefined;
  const handle = (res: NotificationResponse | null) => {
    if (!res) return;
    const key = res.notification.request.identifier;
    if (handled.has(key)) return;
    handled.add(key);
    const id = requestIdOf(res.notification);
    if (id) handler(id);
  };
  const sub = N.addNotificationResponseReceivedListener(handle);
  N.getLastNotificationResponseAsync()
    .then(handle)
    .catch(() => undefined);
  return () => sub.remove();
}
