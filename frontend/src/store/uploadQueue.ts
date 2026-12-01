import { useEffect } from 'react';
import { AppState } from 'react-native';
import NetInfo from '@react-native-community/netinfo';
import { api, errorMessage, isCancelled, isNetworkError } from '../api';
import { toast } from '../components/Toast';
import { isOnline } from '../hooks/useNetwork';
import { PendingUpload, pendingUploads } from './local';

/**
 * 전송 대기 영상 자동 전송 (12주차 오프라인 퍼스트: 쓰기는 큐에 쌓아 두고, 연결되면 순서대로 보낸다)
 *
 * - 큐는 기기 저장소의 '전송 대기' 목록(pendingUploads)이다 → 앱을 껐다 켜도 남는다
 * - 연결이 돌아오면 · 앱을 열면 · 앱으로 돌아오면 먼저 저장한 영상부터 하나씩 올린다 (성공해야 다음으로)
 * - 다시 끊기면 그 영상은 대기로 남고 다음 연결 때 다시 보낸다.
 *   연결 표시는 있는데 실제로는 아직 안 되는 순간(기내 모드를 막 끈 직후 등)에 실패하면 5초 → 10초 → … 최대 60초 간격으로 다시 시도한다
 * - 그 밖의 실패(서버 오류 등)는 자동 전송을 멈추고 카드에서 [다시 올리기]로 직접 올리게 한다
 * - 촬영 확인 화면이 열려 있는 영상은 그 화면이 올리므로 건드리지 않는다 (같은 영상을 두 번 올리지 않게)
 */

export type QueueState = { sending: { videoUri: string; progress: number } | null };
type QueueEvent = { type: 'changed' } | { type: 'sent'; title: string };

let sending: QueueState['sending'] = null;
let running = false;
const held = new Set<string>();
const listeners = new Set<(e: QueueEvent) => void>();

const emit = (e: QueueEvent) => listeners.forEach((fn) => fn(e));

// 연결은 됐다고 나오는데 전송이 끊겨 실패했을 때 다시 시도할 간격 (점점 벌린다)
const RETRY_FIRST = 5_000;
const RETRY_MAX = 60_000;
/** 서버가 오래 안 될 때 같은 영상을 끝없이 다시 보내지 않게: 연결이 다시 바뀔 때까지 이만큼만 */
const RETRY_LIMIT = 5;
let retryDelay = RETRY_FIRST;
let retries = 0;
let retryTimer: ReturnType<typeof setTimeout> | null = null;

function cancelRetry() {
  if (retryTimer) clearTimeout(retryTimer);
  retryTimer = null;
}

/** 새 연결 · 전송 성공 → 다시 시도 간격과 횟수를 처음으로 */
function resetRetry() {
  retryDelay = RETRY_FIRST;
  retries = 0;
}

function scheduleRetry() {
  if (retryTimer || retries >= RETRY_LIMIT) return;
  retries += 1;
  retryTimer = setTimeout(() => {
    retryTimer = null;
    void flush();
  }, retryDelay);
  retryDelay = Math.min(retryDelay * 2, RETRY_MAX);
}

/** 자동으로 보낼 영상: 자동 전송으로 저장했고(예전 기록·사용자가 미룬 영상 제외), 촬영 확인 화면이 잡고 있지 않은 것 · 먼저 저장한 것부터 */
async function nextToSend(): Promise<PendingUpload | undefined> {
  const list = await pendingUploads.list();
  return list.filter((u) => u.auto === true && !held.has(u.videoUri)).sort((a, b) => a.createdAt.localeCompare(b.createdAt))[0];
}

async function flush() {
  if (running) return;
  running = true;
  cancelRetry();
  try {
    for (;;) {
      if (!(await isOnline())) return;
      const next = await nextToSend();
      if (!next) return;
      sending = { videoUri: next.videoUri, progress: 0 };
      emit({ type: 'changed' });
      try {
        await api.createSkill({ title: next.title, equipmentName: next.equipmentName, videoUri: next.videoUri }, (pct) => {
          if (sending) sending = { ...sending, progress: pct };
          emit({ type: 'changed' });
        });
        await pendingUploads.remove(next.videoUri);
        resetRetry();
        emit({ type: 'sent', title: next.title });
      } catch (e) {
        // 연결이 다시 끊김 → 대기로 두고 다음 연결 때 다시 보낸다.
        // 연결 표시가 그대로면(연결 직후 아직 안 되는 순간 등) 잠시 뒤 다시 시도한다
        if (isNetworkError(e) || isCancelled(e)) {
          if (isNetworkError(e) && (await isOnline())) scheduleRetry();
          return;
        }
        // 그 밖의 실패 → 자동 전송을 멈추고 직접 다시 올리게 한다 (같은 실패를 반복해서 보내지 않게)
        await pendingUploads.save({ ...next, auto: false, lastError: errorMessage(e) });
      } finally {
        sending = null;
        emit({ type: 'changed' });
      }
    }
  } finally {
    running = false;
  }
}

export const uploadQueue = {
  /** 지금 올리는 영상과 진행률 */
  state: (): QueueState => ({ sending }),
  /** 목록·진행률이 바뀌면 알려 준다 */
  subscribe(fn: (e: QueueEvent) => void) {
    listeners.add(fn);
    return () => {
      listeners.delete(fn);
    };
  },
  /** 촬영 확인 화면이 이 영상을 직접 올리는 동안 자동 전송에서 뺀다 */
  hold(videoUri: string) {
    held.add(videoUri);
  },
  /** 화면을 떠나면 다시 자동 전송 대상이 된다 (연결돼 있으면 바로 보낸다) */
  release(videoUri: string) {
    held.delete(videoUri);
    void flush();
  },
  flush,
};

/**
 * 전수자 화면이 켜져 있는 동안 자동 전송을 돌린다: 처음 열 때 · 연결이 돌아올 때 · 앱으로 돌아올 때.
 * 다 올리면 짧게 알린다 (어느 탭에 있든 보이게)
 */
export function useUploadQueue() {
  useEffect(() => {
    void flush();
    let wasOnline = true;
    let wasReachable = false;
    const unsubNet = NetInfo.addEventListener((s) => {
      const online = s.isConnected !== false && s.isInternetReachable !== false;
      const reachable = s.isInternetReachable === true;
      // 연결이 돌아왔을 때 · 인터넷이 실제로 되는 게 확인됐을 때 보낸다
      if (online && (!wasOnline || (reachable && !wasReachable))) {
        resetRetry();
        void flush();
      }
      wasOnline = online;
      wasReachable = reachable;
    });
    const appSub = AppState.addEventListener('change', (st) => {
      if (st === 'active') void flush();
    });
    const unsubQueue = uploadQueue.subscribe((e) => {
      if (e.type === 'sent') toast.show(`'${e.title}' 영상을 올렸어요. AI 분석을 시작해요.`);
    });
    return () => {
      unsubNet();
      appSub.remove();
      unsubQueue();
      cancelRetry();
    };
  }, []);
}
