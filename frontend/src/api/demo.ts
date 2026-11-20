// 시연용 실제 사진·영상을 목업에 연결하는 곳.
// 서버나 AI가 시연 당일 불안해도, 목업 모드(EXPO_PUBLIC_USE_MOCK=true)로 실제 장비 장면을 보여 줄 수 있다.
//
// 사용법
// 1. 사진·영상을 frontend/assets/demo/ 에 넣는다 (예: filament.mp4, step2-before.jpg, step2-after.jpg)
// 2. 아래 예시 줄의 주석(//)을 풀고 파일 이름을 맞춘다
// 3. npx expo start -c 로 다시 시작
//
// 주의: require() 안의 파일이 실제로 없으면 앱이 시작되지 않는다. 파일을 넣은 줄만 주석을 푼다.
import { Image } from 'react-native';

/** 앱에 포함한 파일(require 결과)을 이미지·영상 컴포넌트가 읽을 수 있는 주소로 바꾼다 */
export const assetUri = (mod: number): string | null => Image.resolveAssetSource(mod)?.uri ?? null;

type StepMedia = {
  before?: string | null; // 시작 전 사진 (배우기의 사진 대체)
  after?: string | null; // 완료 장면 사진 (배우기 + 결과 시트 '전수자 완료 장면')
  clip?: { startSec: number; endSec: number }; // 전체 영상에서 이 단계 구간
};

export const DEMO_MEDIA: {
  /** '필라멘트 교체' 전수자 전체 영상. 각 단계의 clip 구간만 잘라 재생한다 */
  filamentVideo: string | null;
  filamentSteps: Record<number, StepMedia>;
} = {
  filamentVideo: null,
  // filamentVideo: assetUri(require('../../assets/demo/filament.mp4')),

  filamentSteps: {
    // 1: { clip: { startSec: 0, endSec: 12 } },
    // 2: {
    //   before: assetUri(require('../../assets/demo/step2-before.jpg')),
    //   after: assetUri(require('../../assets/demo/step2-after.jpg')),
    //   clip: { startSec: 12, endSec: 20 },
    // },
  },
};
