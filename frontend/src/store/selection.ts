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
 * 장비 QR 내용 규칙: `whatnext://equipment/<장비 ID>`
 * 장비번호(예: 3DP-01)나 장비 ID만 들어 있는 QR도 허용한다.
 */
export function parseEquipmentQr(data: string, list: Equipment[]): Equipment | null {
  const raw = data.trim();
  const m = raw.match(/^whatnext:\/\/equipment\/(.+)$/i);
  const key = (m ? m[1] : raw).trim().toLowerCase();
  return list.find((e) => e.id.toLowerCase() === key || e.code.toLowerCase() === key) ?? null;
}
