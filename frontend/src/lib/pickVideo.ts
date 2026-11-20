import * as ImagePicker from 'expo-image-picker';

export type PickedVideo = { uri: string; durationSec: number };

/** 갤러리에서 미리 촬영한 작업 영상 1개 선택. 권한 거부면 'denied', 취소면 null */
export async function pickVideoFromGallery(): Promise<PickedVideo | 'denied' | null> {
  const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
  if (!perm.granted) return 'denied';
  const res = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['videos'], quality: 1, videoMaxDuration: 300 });
  if (res.canceled || !res.assets?.[0]) return null;
  const asset = res.assets[0];
  return { uri: asset.uri, durationSec: Math.round((asset.duration ?? 0) / 1000) };
}
