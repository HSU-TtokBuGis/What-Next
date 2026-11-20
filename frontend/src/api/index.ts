import { USE_MOCK } from './config';
import type { WhatNextApi } from './contract';
import { mockApi } from './mock';
import { remoteApi } from './remote';

/** 화면은 항상 이 api만 쓴다. .env의 EXPO_PUBLIC_USE_MOCK 하나로 목업 ↔ 실제 서버가 바뀐다. */
export const api: WhatNextApi = USE_MOCK ? mockApi : remoteApi;

export * from './types';
export * from './errors';
