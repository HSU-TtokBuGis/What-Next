import { router } from 'expo-router';
import type { Equipment } from '../api/types';

/** QR 스캔 화면에서 고른 장비를 새 작업 화면(전수자)으로 넘기기 위한 한 번짜리 저장소 */
let pending: Equipment | null = null;

export const equipmentSelection = {
  set(e: Equipment) {
    pending = e;
  },
  /** 읽고 나면 비운다 */
  take() {
    const e = pending;
    pending = null;
    return e;
  },
};

/**
 * 장비 인식 · QR 스캔으로 장비를 정한 뒤 이동 (두 화면 공용).
 * 전수자: 새 작업 화면으로 돌아가 그 장비를 고른 상태로 / 수행자: 그 장비의 작업 선택 화면으로
 */
export function goWithEquipment(eq: Equipment, target: 'performer' | 'expert' | undefined) {
  if (target === 'expert') {
    equipmentSelection.set(eq);
    router.back();
  } else {
    router.replace({ pathname: '/performer/skills/[equipmentId]', params: { equipmentId: eq.id } });
  }
}

/**
 * 장비 QR 내용 규칙: `whatnext://equipment/<장비 이름>` (이름은 URL 인코딩해도 된다)
 * 장비 이름만 들어 있는 QR도 허용한다. 장비 이름은 AI 서버 작업의 equipment 값이다.
 */
export function parseEquipmentQr(data: string, list: Equipment[]): Equipment | null {
  const raw = data.trim();
  const m = raw.match(/^whatnext:\/\/equipment\/(.+)$/i);
  let key = (m ? m[1] : raw).trim();
  try {
    key = decodeURIComponent(key);
  } catch {
    // 인코딩되지 않은 이름 그대로
  }
  key = key.toLowerCase();
  return list.find((e) => e.id.toLowerCase() === key || e.name.toLowerCase() === key) ?? null;
}
