import { DependencyList, useCallback, useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';

export type AsyncState<T> = {
  data: T | undefined;
  error: unknown;
  loading: boolean;
  reload: () => Promise<void>;
  setData: (d: T) => void;
};

/** 화면 데이터 로딩 공통 훅: 로딩 / 성공 / 오류 상태와 다시 불러오기 */
export function useAsync<T>(fn: () => Promise<T>, deps: DependencyList = []): AsyncState<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const alive = useRef(true);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(fn, deps);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const d = await run();
      if (alive.current) setData(d);
    } catch (e) {
      if (alive.current) setError(e);
    } finally {
      if (alive.current) setLoading(false);
    }
  }, [run]);

  useEffect(() => {
    alive.current = true;
    reload();
    return () => {
      alive.current = false;
    };
  }, [reload]);

  return { data, error, loading, reload, setData };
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
 * 화면에 다시 돌아왔을 때만 true를 돌려주는 판별 함수.
 * useAsync가 처음 불러오는 것과 useFocusEffect의 첫 실행이 겹쳐 같은 요청을 두 번 보내지 않게 한다.
 */
export function useRefocus() {
  const first = useRef(true);
  return useCallback(() => {
    if (first.current) {
      first.current = false;
      return false;
    }
    return true;
  }, []);
}
