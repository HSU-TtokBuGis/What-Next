import { File } from 'expo-file-system';

/**
 * 카메라가 찍은 사진 파일 지우기.
 * expo-camera는 사진을 찍을 때마다 휴대폰 임시 폴더(cache/Camera)에 JPEG 파일로 저장한다.
 * 레슨 자동 확인은 0.5초마다 찍으므로, 서버로 보낸 뒤 바로 지우지 않으면 레슨 한 번에 수십 MB가 쌓인다.
 * 웹(data: URL)이나 이미 없는 파일은 그냥 넘어간다. 실패해도 앱 동작에는 지장이 없다.
 */
export function discardFrame(uri: string | null | undefined) {
  if (!uri || !uri.startsWith('file:')) return;
  try {
    const file = new File(uri);
    if (file.exists) file.delete();
  } catch {
    // 지우지 못하면 휴대폰이 나중에 임시 폴더를 비울 때 함께 지워진다
  }
}

/** 카메라 사진의 base64. 웹은 base64 칸 없이 uri 자체가 data URL로 온다 */
export function pictureBase64(pic: { uri?: string; base64?: string } | null | undefined): string | null {
  return pic?.base64 ?? (pic?.uri?.startsWith('data:') ? pic.uri : null);
}
