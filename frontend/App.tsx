import React from "react";
import { View } from "react-native";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { useFonts } from "expo-font";
// 쓰는 굵기만 (패키지 index는 9개 굵기 × 6MB를 모두 묶는다)
import { NotoSansKR_400Regular } from "@expo-google-fonts/noto-sans-kr/400Regular";
import { NotoSansKR_500Medium } from "@expo-google-fonts/noto-sans-kr/500Medium";
import { NotoSansKR_700Bold } from "@expo-google-fonts/noto-sans-kr/700Bold";
import { NavProvider, Route } from "./src/nav";
import { ToastProvider } from "./src/ui";
import { C } from "./src/theme";
import { RoleSelect, Settings, Splash } from "./src/screens/Start";
import PerformerHome, { EquipWorks, LessonDone, LessonIntro, Scan } from "./src/screens/Performer";
import ExpertHome, { DraftReview, Record, RecordReview } from "./src/screens/Expert";
import Lesson from "./src/screens/Lesson";

const SCREENS: Record<string, React.ComponentType> = {
  Splash, RoleSelect, Settings,
  PerformerHome, EquipWorks, Scan, LessonIntro, Lesson, LessonDone,
  ExpertHome, Record, RecordReview, DraftReview,
};

export default function App() {
  const [loaded, fontError] = useFonts({ NotoSansKR_400Regular, NotoSansKR_500Medium, NotoSansKR_700Bold });
  if (!loaded && !fontError) return <View style={{ flex: 1, backgroundColor: C.bg }} />;   // 글꼴을 못 받으면 시스템 글꼴로 계속
  return (
    <SafeAreaProvider>
      <ToastProvider>
        <StatusBar style="dark" />
        <NavProvider initial="Splash">
          {(r: Route) => { const S = SCREENS[r.name] || Splash; return <S key={r.key} />; }}
        </NavProvider>
      </ToastProvider>
    </SafeAreaProvider>
  );
}
