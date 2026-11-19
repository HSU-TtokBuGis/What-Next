// 카메라 프레임 → (서버 판정용 JPEG base64, 멈춤·추적용 작은 회색 화면)
// expo-camera는 프레임 스트림 대신 사진을 찍으므로, 찍기를 한 줄로 세워(mutex) 겹치지 않게 한다.
import type { CameraView } from "expo-camera";
import { ImageManipulator, SaveFormat } from "expo-image-manipulator";
import { grayFromJpeg } from "./logic/frames";

export type Gray = { g: Float32Array; w: number; h: number };
export type Frame = { b64: string; w: number; h: number; small: Gray | null; at: number; captureMs: number };

let chain: Promise<unknown> = Promise.resolve();
function serial<T>(fn: () => Promise<T>): Promise<T> {
  const p = chain.then(fn, fn);
  chain = p.catch(() => undefined);
  return p;
}

const asDataUri = (b64?: string | null) => (!b64 ? "" : b64.startsWith("data:") ? b64 : "data:image/jpeg;base64," + b64);

async function resized(uri: string, srcW: number, srcH: number, maxEdge: number, compress: number) {
  const ctx = ImageManipulator.manipulate(uri);
  const s = maxEdge / Math.max(srcW, srcH);
  // 가로·세로 모두 숫자로 (웹 구현은 null을 0으로 계산한다 — expo-image-manipulator ResizeAction.web)
  if (s < 1) ctx.resize({ width: Math.round(srcW * s), height: Math.round(srcH * s) });
  const img = await ctx.renderAsync();
  return img.saveAsync({ base64: true, compress, format: SaveFormat.JPEG });
}

/** 지금 화면 1장. maxEdge = 서버로 보낼 긴 변(px), withSmall = 128px 회색 화면도 만들기 */
export function captureFrame(cam: CameraView | null, { maxEdge = 960, withSmall = true } = {}): Promise<Frame | null> {
  return serial(async () => {
    if (!cam) return null;
    const t0 = Date.now();
    const pic = await cam.takePictureAsync({ quality: 0.7, shutterSound: false, skipProcessing: false });
    if (!pic || !pic.uri) return null;
    const big = await resized(pic.uri, pic.width, pic.height, maxEdge, 0.82);
    let small: Gray | null = null;
    if (withSmall) {
      try {
        const sm = await resized(big.uri, big.width, big.height, 128, 0.9);
        small = sm.base64 ? grayFromJpeg(sm.base64) : null;
      } catch { small = null; }
    }
    return { b64: asDataUri(big.base64), w: big.width, h: big.height, small, at: Date.now(), captureMs: Date.now() - t0 };
  });
}

/** 사진 크기 고르기: 긴 변 1280 이상 중 가장 작은 것 (찍기 속도). 고르지 못하면 undefined (기본값) */
export async function pickPictureSize(cam: CameraView | null): Promise<string | undefined> {
  try {
    const sizes = (await cam?.getAvailablePictureSizesAsync()) || [];
    const parsed = sizes.map(sz => { const m = /^(\d+)x(\d+)$/.exec(sz); return m ? { sz, e: Math.max(+m[1], +m[2]) } : null; }).filter(Boolean) as { sz: string; e: number }[];
    const ok = parsed.filter(p => p.e >= 1280).sort((a, b) => a.e - b.e);
    return (ok[0] || parsed.sort((a, b) => b.e - a.e)[0])?.sz;
  } catch { return undefined; }
}
