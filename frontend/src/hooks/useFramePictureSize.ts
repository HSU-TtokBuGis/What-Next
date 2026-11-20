import { RefObject, useEffect, useState } from 'react';
import type { CameraView } from 'expo-camera';

/** 서버로 보내는 카메라 프레임의 긴 변 목표 (AI 서버 권장: 긴 변 960px 정도 → 그보다 조금 큰 가장 작은 크기) */
const TARGET_LONG_SIDE = 1024;

/**
 * 기기가 지원하는 사진 크기 중 긴 변이 1024 이상인 가장 작은 크기를 고른다.
 * 1024 이상이 없으면 가장 큰 크기, 숫자 크기가 하나도 없으면 기본값(undefined)을 쓴다.
 */
export function pickFrameSize(sizes: string[]): string | undefined {
  const parsed = sizes
    .map((s) => {
      const m = s.match(/^(\d+)x(\d+)$/);
      if (!m) return null;
      const a = Number(m[1]);
      const b = Number(m[2]);
      return { s, long: Math.max(a, b), short: Math.min(a, b) };
    })
    .filter((x): x is { s: string; long: number; short: number } => !!x);
  if (!parsed.length) return undefined;
  // 긴 변이 같으면 짧은 변이 큰 쪽(4:3)을 먼저 — 화면에 보이는 범위가 넓다
  const enough = parsed.filter((p) => p.long >= TARGET_LONG_SIDE).sort((x, y) => x.long - y.long || y.short - x.short);
  if (enough.length) return enough[0].s;
  return [...parsed].sort((x, y) => y.long - x.long || y.short - x.short)[0].s;
}

/**
 * 카메라 프레임을 원본(수 MB) 대신 작은 크기로 찍게 한다. 새 패키지 없이 카메라의 사진 크기 설정(pictureSize)만 바꾼다.
 * settled: 크기를 정했거나 정하지 못해 기본값을 쓰기로 한 뒤 true → 이때부터 프레임을 찍는다.
 */
export function useFramePictureSize(camera: RefObject<CameraView | null>, cameraReady: boolean) {
  const [pictureSize, setPictureSize] = useState<string | undefined>();
  const [settled, setSettled] = useState(false);

  useEffect(() => {
    if (!cameraReady || settled || !camera.current) return;
    let alive = true;
    camera.current
      .getAvailablePictureSizesAsync()
      .then((sizes) => {
        if (alive) setPictureSize(pickFrameSize(sizes));
      })
      .catch(() => undefined)
      .finally(() => {
        if (alive) setSettled(true);
      });
    return () => {
      alive = false;
    };
  }, [camera, cameraReady, settled]);

  return { pictureSize, settled };
}
