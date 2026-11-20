import { useCallback, useEffect, useMemo, useRef } from 'react';
import { Platform } from 'react-native';
import { Gyroscope } from 'expo-sensors';

/** 회전 속도(rad/s)가 이보다 크면 '움직이는 중'. 손떨림·호흡 정도는 멈춘 것으로 본다 */
const MOVING_RAD_PER_SEC = 0.25;
/** 이만큼 계속 멈춰 있어야 판정을 보낸다 (AI 서버 참고 화면과 같은 값, ms) */
const STILL_FOR_MS = 250;
/** 센서 읽는 주기 (ms) */
const SAMPLE_MS = 100;

/**
 * 휴대폰이 멈춰 있는지 (자이로 센서) — ai/README.md 프론트 체크리스트 '화면이 멈췄을 때만 판정을 보낸다'
 * 흔들리는 동안 찍은 사진은 판정이 나쁘고 GPU만 쓴다. 손·작업물의 움직임은 서버가 판단한다.
 * 센서가 없는 기기·웹에서는 항상 멈춘 것으로 본다 (예전처럼 주기마다 보낸다).
 * (웹의 expo-sensors Gyroscope는 회전 속도가 아니라 중력 포함 가속도를 줘서 쓰지 않는다)
 *
 * isStill(): 지금 보내도 되는가 · stillSince(): 멈춘 시각(움직이는 중이면 0) — 요청 사이에 움직였는지 비교용
 */
export function useDeviceStill(active: boolean) {
  const since = useRef(0);
  const available = useRef(false);

  useEffect(() => {
    if (!active || Platform.OS === 'web') return;
    let sub: { remove: () => void } | null = null;
    let cancelled = false;
    since.current = Date.now();
    Gyroscope.isAvailableAsync()
      .then((ok) => {
        available.current = ok;
        if (!ok || cancelled) return;
        Gyroscope.setUpdateInterval(SAMPLE_MS);
        sub = Gyroscope.addListener(({ x, y, z }) => {
          const moving = Math.sqrt(x * x + y * y + z * z) > MOVING_RAD_PER_SEC;
          if (moving) since.current = 0;
          else if (!since.current) since.current = Date.now();
        });
      })
      .catch(() => {
        available.current = false;
      });
    return () => {
      cancelled = true;
      sub?.remove();
    };
  }, [active]);

  const isStill = useCallback(() => {
    if (!available.current) return true;
    return since.current > 0 && Date.now() - since.current >= STILL_FOR_MS;
  }, []);
  const stillSince = useCallback(() => (available.current ? since.current : 1), []);

  // 같은 객체를 돌려줘야 쓰는 쪽의 effect가 매번 다시 돌지 않는다
  return useMemo(() => ({ isStill, stillSince }), [isStill, stillSince]);
}
