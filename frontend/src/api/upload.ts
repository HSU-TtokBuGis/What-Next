// 전수자 영상 업로드 (ai/AI_API_GUIDE.md §8-1 한 번에 올리기 · §8-1-1 나눠 올리기)
//
// 시연 때는 AI 담당이 연 공용 AI 서버에 무료 터널(Cloudflare)로 붙는다 (ai/README.md §2-2).
// 터널은 요청 하나에 약 500 MB까지만 통과시키므로, 큰 영상은 50 MB 조각으로 나눠 올리고 서버가 붙인다.
// 백엔드는 두 방식 모두 그대로 중계하고, 끝나면 '내 작업'을 기록한다 (백엔드 PR #19 · #21).
//
// 휴대폰(iOS·Android)은 파일을 메모리에 다 읽지 않고 디스크에서 바로 보낸다 (expo-file-system 업로드).
// 웹(개발용 Expo 웹)은 Blob을 XMLHttpRequest로 보낸다.

import { Platform } from 'react-native';
import { File, FileMode, Paths, UploadType } from 'expo-file-system';
import type { AiJob } from './ai';
import { API_BASE_URL, TIMEOUT } from './config';
import { ApiError } from './errors';
import { authHeaders, failedResponse, postBlob, request, seg } from './http';

/** 이보다 큰 영상은 나눠 올린다 (AI 가이드: 400 MB를 넘을 수 있으면 나눠 올리기) */
export const CHUNKED_UPLOAD_OVER = 400 * 1024 * 1024;
/** 서버가 조각 크기를 알려 주지 않을 때 (AI 서버 기본 50 MB) */
const DEFAULT_PART_SIZE = 50 * 1024 * 1024;
/** 조각 하나가 끊기면 다시 보내는 횟수 (같은 번호를 다시 보내면 서버가 덮어쓴다) */
const PART_ATTEMPTS = 3;

export type VideoUploadInput = { skillId: string; title: string; equipmentName: string; uri: string; contentType: string };

/** 올릴 영상 파일: 크기와 '처음부터 n bytes를 path로 보내기' */
type Source = {
  size: number;
  /** [start, end) 구간을 보낸다. 전체를 보낼 때는 start=0, end=size */
  send<T>(path: string, start: number, end: number, contentType: string, onSent: (bytes: number) => void, signal?: AbortSignal): Promise<T>;
  close(): void;
};

/**
 * 영상을 올리고 분석 작업(job)을 받는다.
 * onProgress: 0~100 (나눠 올릴 때도 전체 기준) · signal: 화면의 [업로드 멈추기] → CANCELLED
 */
export async function uploadVideo(input: VideoUploadInput, onProgress?: (pct: number) => void, signal?: AbortSignal): Promise<AiJob> {
  if (signal?.aborted) throw new ApiError('CANCELLED', '업로드를 멈췄어요.');
  const source = Platform.OS === 'web' ? await webSource(input.uri) : nativeSource(input.uri);
  try {
    const report = (bytes: number) => onProgress?.(source.size ? Math.min(100, Math.round((bytes / source.size) * 100)) : 0);
    if (source.size > CHUNKED_UPLOAD_OVER) return await uploadInParts(source, input, report, signal);
    const path = `/api/expert/videos?skill_id=${enc(input.skillId)}&title=${enc(input.title)}&equipment=${enc(input.equipmentName)}`;
    return await source.send<AiJob>(path, 0, source.size, input.contentType, report, signal);
  } finally {
    source.close();
  }
}

/** §8-1-1 나눠 올리기: 시작 → 조각들 → 완료 */
async function uploadInParts(source: Source, input: VideoUploadInput, report: (bytes: number) => void, signal?: AbortSignal) {
  const started = await request<{ upload_id: string; part_size?: number; max_part_size?: number }>('POST', '/api/expert/uploads', {
    body: { skill_id: input.skillId, title: input.title, equipment: input.equipmentName, content_type: input.contentType },
    signal,
  });
  const partSize = Math.min(started.part_size || DEFAULT_PART_SIZE, started.max_part_size || Infinity);
  const parts = Math.ceil(source.size / partSize);
  let sent = 0;
  for (let n = 0; n < parts; n++) {
    const start = n * partSize;
    const end = Math.min(start + partSize, source.size);
    for (let attempt = 1; ; attempt++) {
      try {
        await source.send(
          `/api/expert/uploads/${seg(started.upload_id)}/parts/${n}`,
          start,
          end,
          'application/octet-stream',
          (bytes) => report(sent + bytes),
          signal,
        );
        break;
      } catch (e) {
        // 끊김 · 시간 초과 · 서버 일시 오류만 그 조각을 다시 보낸다 (취소 · 잘못된 요청은 바로 끝)
        if (attempt >= PART_ATTEMPTS || !retryable(e)) throw e;
        await wait(1000 * attempt, signal);
      }
    }
    sent = end;
    report(sent);
  }
  // 서버가 조각을 붙여 분석을 시작한다 (2 GB면 붙이는 데 시간이 걸린다)
  return request<AiJob>('POST', `/api/expert/uploads/${seg(started.upload_id)}/complete`, {
    body: { parts },
    timeout: TIMEOUT.upload,
    signal,
  });
}

function retryable(e: unknown) {
  if (!(e instanceof ApiError)) return true;
  return e.code === 'NETWORK' || e.code === 'TIMEOUT' || e.code === 'AI_UNAVAILABLE' || e.status >= 500;
}

function wait(ms: number, signal?: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    const t = setTimeout(resolve, ms);
    signal?.addEventListener('abort', () => {
      clearTimeout(t);
      reject(new ApiError('CANCELLED', '업로드를 멈췄어요.'));
    });
  });
}

const enc = encodeURIComponent;

// ── 휴대폰: 디스크에서 바로 보내기 ──

function nativeSource(uri: string): Source {
  let file: File;
  let size: number;
  try {
    file = new File(uri);
    size = file.size;
  } catch {
    throw new ApiError('FILE', '영상 파일을 열지 못했어요.');
  }
  if (!size) throw new ApiError('FILE', '영상 파일을 열지 못했어요.');
  // 조각을 잠깐 써 둘 임시 파일 (보낸 뒤 바로 지운다)
  const temps = new Set<File>();
  return {
    size,
    async send(path, start, end, contentType, onSent, signal) {
      if (start === 0 && end === size) return nativeUpload(file, path, contentType, onSent, signal);
      // 조각: 그 구간만 읽어 임시 파일로 쓴 뒤 보낸다 (한 번에 조각 하나, 약 50 MB만 메모리에)
      const part = new File(Paths.cache, `wn-upload-${Date.now()}-${start}.part`);
      temps.add(part);
      try {
        const handle = file.open(FileMode.ReadOnly);
        try {
          handle.offset = start;
          part.create({ overwrite: true });
          await part.write(await handle.readBytes(end - start));
        } finally {
          handle.close();
        }
        return await nativeUpload(part, path, contentType, onSent, signal);
      } catch (e) {
        if (e instanceof ApiError) throw e;
        throw new ApiError('FILE', '영상 파일을 읽지 못했어요.');
      } finally {
        removeTemp(part);
        temps.delete(part);
      }
    },
    close() {
      temps.forEach(removeTemp);
    },
  };
}

async function nativeUpload<T>(
  file: File,
  path: string,
  contentType: string,
  onSent: (bytes: number) => void,
  signal?: AbortSignal,
): Promise<T> {
  if (signal?.aborted) throw new ApiError('CANCELLED', '업로드를 멈췄어요.');
  let res;
  try {
    res = await file.upload(`${API_BASE_URL}${path}`, {
      httpMethod: 'POST',
      uploadType: UploadType.BINARY_CONTENT,
      mimeType: contentType,
      headers: { Accept: 'application/json', 'Content-Type': contentType, ...authHeaders() },
      // 아이폰은 보낸 바이트 수를 BigInt로 넘겨준다 (타입은 number) → 숫자로 바꿔야 진행률 계산에서 오류가 나지 않는다
      onProgress: ({ bytesSent }) => onSent(Number(bytesSent)),
      signal,
    });
  } catch {
    if (signal?.aborted) throw new ApiError('CANCELLED', '업로드를 멈췄어요.');
    throw new ApiError('NETWORK', '네트워크 오류');
  }
  if (res.status < 200 || res.status >= 300) throw failedResponse(res.status, res.body);
  try {
    return (res.body ? JSON.parse(res.body) : undefined) as T;
  } catch {
    return undefined as T;
  }
}

function removeTemp(f: File) {
  try {
    if (f.exists) f.delete();
  } catch {
    // 임시 폴더라 휴대폰이 나중에 비운다
  }
}

// ── 웹(개발용): Blob ──

async function webSource(uri: string): Promise<Source> {
  let blob: Blob;
  try {
    blob = await (await fetch(uri)).blob();
  } catch {
    throw new ApiError('FILE', '영상 파일을 열지 못했어요.');
  }
  return {
    size: blob.size,
    send: (path, start, end, contentType, onSent, signal) =>
      postBlob(path, start === 0 && end === blob.size ? blob : blob.slice(start, end), contentType, onSent, signal),
    close() {},
  };
}
