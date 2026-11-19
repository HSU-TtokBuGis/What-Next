// 카메라 프레임 → 작은 회색 화면 (멈춤 판단·"여기" 추적용). 기기에서 JPEG를 직접 풀어 쓴다 (jpeg-js, 순수 JS).
import jpeg from "jpeg-js";

const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
const LUT = new Int16Array(256).fill(-1);
for (let i = 0; i < B64.length; i++) LUT[B64.charCodeAt(i)] = i;
LUT["-".charCodeAt(0)] = 62; LUT["_".charCodeAt(0)] = 63;

/** base64 (data URI 머리말 허용) → Uint8Array */
export function b64ToBytes(s) {
  const i = s.indexOf(",");
  if (s.startsWith("data:") && i >= 0) s = s.slice(i + 1);
  const out = new Uint8Array(Math.floor((s.length * 3) / 4));
  let n = 0, buf = 0, bits = 0;
  for (let k = 0; k < s.length; k++) {
    const v = LUT[s.charCodeAt(k)];
    if (v < 0) continue;
    buf = (buf << 6) | v; bits += 6;
    if (bits >= 8) { bits -= 8; out[n++] = (buf >> bits) & 0xff; }
  }
  return out.subarray(0, n);
}

/** 작은 JPEG(base64) → 회색 Float32Array (0~255) */
export function grayFromJpeg(b64) {
  const img = jpeg.decode(b64ToBytes(b64), { useTArray: true, formatAsRGBA: true });
  const g = new Float32Array(img.width * img.height);
  for (let i = 0; i < g.length; i++) g[i] = (img.data[i * 4] + img.data[i * 4 + 1] + img.data[i * 4 + 2]) / 3;
  return { g, w: img.width, h: img.height };
}

/** 두 회색 화면의 평균 차이 (0~1). 크기가 다르면 1 */
export function meanDiff(a, b) {
  if (!a || !b || a.g.length !== b.g.length) return 1;
  let s = 0;
  for (let i = 0; i < a.g.length; i++) s += Math.abs(a.g[i] - b.g[i]);
  return s / a.g.length / 255;
}

/** 멈춤 판단 (learn.html: 32×24 평균 차이 0.035 이하). 프레임 간격이 길어 기준을 조금 넓게 둔다 */
export const STILL_DIFF = 0.035;
export function updateStillness(prevStableSince, diff, now, thr = STILL_DIFF) {
  if (diff > thr) return 0;
  return prevStableSince || now;
}
