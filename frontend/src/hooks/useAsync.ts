import { DependencyList, useCallback, useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { useFocusEffect } from 'expo-router';

export type AsyncState<T> = {
  data: T | undefined;
  error: unknown;
  loading: boolean;
  /** 로딩 표시와 함께 다시 불러오기 (처음 열 때 · [다시 시도] · 당겨서 새로고침) */
  reload: () => Promise<void>;
  /** 화면은 그대로 두고 조용히 다시 불러오기 (화면 복귀 · 주기 갱신 · 알림). 실패하면 이전 데이터를 그대로 둔다 */
  refresh: () => Promise<void>;
  setData: (d: T) => void;
};

/** 화면 데이터 로딩 공통 훅: 로딩 / 성공 / 오류 상태와 다시 불러오기 */
export function useAsync<T>(fn: () => Promise<T>, deps: DependencyList = []): AsyncState<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const alive = useRef(true);
  // 요청 번호: 늦게 도착한 앞 요청의 응답이 더 새로운 응답을 덮어쓰지 않게 마지막 요청의 결과만 쓴다
  const seq = useRef(0);
  const reloading = useRef(false);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(fn, deps);

  const reload = useCallback(async () => {
    const my = ++seq.current;
    reloading.current = true;
    setLoading(true);
    setError(null);
    try {
      const d = await run();
      if (alive.current && my === seq.current) setData(d);
    } catch (e) {
      if (alive.current && my === seq.current) setError(e);
    } finally {
      if (my === seq.current) {
        reloading.current = false;
        if (alive.current) setLoading(false);
      }
    }
  }, [run]);

  const refresh = useCallback(async () => {
    // 로딩 표시와 함께 불러오는 중이면 그 결과를 기다린다 (같은 요청을 겹쳐 보내지 않게)
    if (reloading.current) return;
    const my = ++seq.current;
    try {
      const d = await run();
      if (alive.current && my === seq.current) setData(d);
    } catch {
      // 조용히 실패: 이전 데이터 유지
    }
  }, [run]);

  useEffect(() => {
    alive.current = true;
    reload();
    return () => {
      alive.current = false;
    };
  }, [reload]);

  return { data, error, loading, reload, refresh, setData };
}

/**
 * 조건이 참인 동안 주기적으로 실행 (분석 상태 폴링).
 * 앱이 백그라운드에 있는 동안은 건너뛴다 (보이지 않는 화면을 위해 서버·배터리를 쓰지 않게)
 */
export function useInterval(callback: () => void, ms: number | null) {
  const saved = useRef(callback);
  saved.current = callback;
  useEffect(() => {
    if (ms === null) return;
    const id = setInterval(() => {
      if (AppState.currentState === 'active') saved.current();
    }, ms);
    return () => clearInterval(id);
  }, [ms]);
}

/**
 * 다른 화면에서 이 화면으로 돌아올 때마다 refresh를 부른다 (조용히 다시 불러오기).
 * 처음 열 때는 부르지 않는다: useAsync가 이미 불러오므로 같은 요청을 두 번 보내지 않게.
 */
export function useRefreshOnFocus(refresh: () => unknown) {
  const first = useRef(true);
  useFocusEffect(
    useCallback(() => {
      if (first.current) {
        first.current = false;
        return;
      }
      refresh();
    }, [refresh]),
  );
}
