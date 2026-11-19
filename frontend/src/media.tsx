// 전수자 시연·근거 영상 (expo-video). 서버가 Range를 지원해 iPhone에서도 재생된다.
import React, { useEffect, useState } from "react";
import { Image, Pressable, StyleProp, Text, View, ViewStyle } from "react-native";
import { useEvent } from "expo";
import { useVideoPlayer, VideoView } from "expo-video";
import { abs, userHeaders } from "./api";
import { C, F } from "./theme";
import { Chip } from "./ui";

/** 레슨 '배우기' 시연 카드: 자동 재생(소리 끔), 다시 보기, 소리 켜기. 재생 실패 시 onError → 사진 대체 */
export function DemoClip({ url, onError, style }: { url: string; onError?: () => void; style?: StyleProp<ViewStyle> }) {
  const player = useVideoPlayer({ uri: abs(url), headers: userHeaders() }, p => { p.muted = true; p.loop = false; p.play(); });
  const { status } = useEvent(player, "statusChange", { status: player.status });
  const [muted, setMuted] = useState(true);
  useEffect(() => { if (status === "error" && onError) onError(); }, [status, onError]);
  return (
    <View style={[{ height: 218, borderRadius: 14, overflow: "hidden", backgroundColor: C.dark }, style]} testID="demo-clip">
      <VideoView player={player} style={{ flex: 1 }} contentFit="contain" nativeControls={false} surfaceType="textureView" />
      <Chip label="전수자 시연" tone="soft" style={{ position: "absolute", left: 12, top: 12 }} />
      <Pressable testID="clip-replay" onPress={() => { player.currentTime = 0; player.play(); }} // eslint-disable-line react-hooks/immutability
        style={{ position: "absolute", left: 12, bottom: 10 }} hitSlop={8}>
        <Text style={{ color: "#fff", fontFamily: F.medium, fontSize: 14 }}>↻ 다시 보기</Text>
      </Pressable>
      <Pressable testID="clip-sound" onPress={() => { player.muted = !muted; setMuted(!muted); player.play(); }} // eslint-disable-line react-hooks/immutability
        style={{ position: "absolute", right: 12, bottom: 10 }} hitSlop={8}>
        <Text style={{ color: "#fff", fontFamily: F.medium, fontSize: 14 }}>{muted ? "소리 켜기" : "소리 끄기"}</Text>
      </Pressable>
    </View>
  );
}

/** 근거 구간 (질문 답·전수자 촬영 확인): 재생 컨트롤 표시 */
export function PlainClip({ uri, height = 200, autoPlay = true }: { uri: string; height?: number; autoPlay?: boolean }) {
  const player = useVideoPlayer({ uri: abs(uri), headers: userHeaders() }, p => { p.loop = false; if (autoPlay) p.play(); });
  return (
    <View style={{ height, borderRadius: 12, overflow: "hidden", backgroundColor: C.dark }}>
      <VideoView player={player} style={{ flex: 1 }} contentFit="contain" nativeControls surfaceType="textureView" />
    </View>
  );
}

/** 클립이 없을 때: '시작 전 → 완료' 사진 두 장 (Figma '배우기 · 사진 대체') */
export function BeforeAfter({ before, after }: { before?: string | null; after?: string | null }) {
  const items = [[before, "시작 전"], [after, "완료"]].filter(([u]) => !!u) as [string, string][];
  if (!items.length) return null;
  return (
    <View testID="before-after">
      <Text style={{ fontFamily: F.regular, fontSize: 13, color: C.muted, marginBottom: 8 }}>시연 영상이 없어요 · 사진을 보고 따라 해요</Text>
      <View style={{ flexDirection: "row", gap: 12 }}>
        {items.map(([u, cap]) => (
          <View key={cap} style={{ flex: 1, height: 170, borderRadius: 12, overflow: "hidden", backgroundColor: C.limeSoft }}>
            <Image source={{ uri: abs(u), headers: userHeaders() }} style={{ flex: 1 }} resizeMode="cover" />
            <Chip label={cap} tone="soft" style={{ position: "absolute", top: 10, alignSelf: "center" }} />
          </View>
        ))}
      </View>
      {items.length === 2 ? <Text style={{ fontFamily: F.medium, fontSize: 13, color: C.ink, marginTop: 8 }}>시작 전 → 완료</Text> : null}
    </View>
  );
}

export function Thumb({ uri, size = 56, radius = 8, style }: { uri?: string | null; size?: number; radius?: number; style?: StyleProp<ViewStyle> }) {
  return (
    <View style={[{ width: size, height: size, borderRadius: radius, overflow: "hidden", backgroundColor: C.limeSoft }, style]}>
      {uri ? <Image source={{ uri: abs(uri), headers: userHeaders() }} style={{ width: "100%", height: "100%" }} resizeMode="cover" /> : null}
    </View>
  );
}
