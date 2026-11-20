import type { WhatNextApi } from './contract';
import { remoteApi } from './remote';

/** 화면은 항상 이 api만 쓴다. 서버 주소는 .env의 EXPO_PUBLIC_API_BASE_URL */
export const api: WhatNextApi = remoteApi;

export type { LessonApi } from './contract';
export * from './types';
export * from './errors';
