// 앱 시작 · 준비 중 → (첫 실행) 역할 선택 → 역할별 홈.  설정: 서버 주소·역할 바꾸기
import React, { useEffect, useState } from "react";
import { Pressable, ScrollView, Text, TextInput, View } from "react-native";
import Svg, { Path } from "react-native-svg";
import { api, getBase, getUser, loadConfig, Role, setBase, setUser } from "../api";
import { useNav } from "../nav";
import { C, F, T } from "../theme";
import { Btn, Card, Foot, Header, Logo, Screen, Warn, useToast } from "../ui";

const home = (r: Role) => (r === "expert" ? "ExpertHome" : "PerformerHome");

export function Splash() {
  const nav = useNav();
  const [dot, setDot] = useState(0);
  const [fail, setFail] = useState<string | null>(null);
  useEffect(() => { const iv = setInterval(() => setDot(d => (d + 1) % 3), 400); return () => clearInterval(iv); }, []);
  const boot = async () => {
    await loadConfig();
    try {
      const h = await api("GET", "/api/v1/health", undefined, 6000);
      if (!h.ai) { setFail("AI 서버가 꺼져 있어요. 판정·질문은 AI 서버가 켜진 뒤에 돼요."); }
      const u = getUser();
      if (u) {
        try { const me = await api("GET", "/api/v1/me"); await setUser(me); setTimeout(() => nav.reset(home(me.role)), 500); return; }
        catch { await setUser(null); }
      }
      setTimeout(() => nav.reset("RoleSelect"), 500);
    } catch { setFail(`서버에 연결하지 못했어요 (${getBase()})`); }
  };
  useEffect(() => { boot(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps, react-hooks/set-state-in-effect
  return (
    <Screen>
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", paddingHorizontal: 24 }}>
        <Svg width={130} height={90} viewBox="0 0 26 18">
          <Path d="M3 2 L8 16" stroke={C.olive} strokeWidth={4} strokeLinecap="round" />
          <Path d="M9.5 16 L13 5 L17.5 16 L23 2" stroke={C.lime} strokeWidth={4} strokeLinecap="round" strokeLinejoin="round" fill="none" />
        </Svg>
        <Text style={{ fontFamily: F.bold, fontSize: 30, marginTop: 6 }}><Text style={{ color: C.olive }}>What</Text><Text style={{ color: C.lime }}>Next</Text></Text>
        <Text style={[T.body, { marginTop: 18 }]}>작업을 함께 해결해요</Text>
        <View style={{ flexDirection: "row", gap: 8, marginTop: 22 }}>
          {[0, 1, 2].map(i => <View key={i} style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: i === dot ? C.limeMid : C.limeSoft }} />)}
        </View>
        <Text style={[T.small, { marginTop: 12 }]}>앱을 준비하고 있어요</Text>
        {fail ? (
          <View style={{ alignSelf: "stretch", marginTop: 30, gap: 10 }} testID="splash-fail">
            <Warn text={fail} />
            <Btn title="다시 연결" onPress={() => { setFail(null); boot(); }} />
            <Btn kind="outline" title="서버 주소 설정" onPress={() => nav.push("Settings")} />
          </View>
        ) : null}
      </View>
    </Screen>
  );
}

export function RoleSelect() {
  const nav = useNav();
  const toast = useToast();
  const [role, setRole] = useState<Role | null>(null);
  const [busy, setBusy] = useState(false);
  const go = async () => {
    if (!role) return;
    setBusy(true);
    try { const u = await api("POST", "/api/v1/users", { role }); await setUser(u); nav.reset(home(role)); }
    catch (e: any) { toast(e.message); } finally { setBusy(false); }
  };
  const cards: [Role, string, string][] = [["expert", "전수자", "작업을 촬영해 단계별로 가르쳐요"], ["performer", "수행자", "장비를 비추고 단계를 따라 배워요"]];
  return (
    <Screen>
      <View style={{ paddingHorizontal: 20, paddingTop: 14 }}><Logo /></View>
      <ScrollView contentContainerStyle={{ padding: 20, gap: 14 }}>
        <Text style={[T.h1, { marginTop: 10 }]}>역할을 선택해 주세요</Text>
        <Text style={[T.small, { marginBottom: 10 }]}>역할에 따라 보이는 화면이 달라요. 설정에서 바꿀 수 있어요.</Text>
        {cards.map(([k, name, desc]) => {
          const on = role === k;
          return (
            <Pressable key={k} onPress={() => setRole(k)} testID={`role-${k}`}
              style={{ borderRadius: 16, padding: 20, backgroundColor: on ? C.dark : C.card, borderWidth: 1, borderColor: on ? C.dark : C.line, flexDirection: "row", alignItems: "center" }}>
              <View style={{ flex: 1 }}>
                <Text style={{ fontFamily: F.bold, fontSize: 19, color: on ? "#fff" : C.ink }}>{name}</Text>
                <Text style={{ fontFamily: F.regular, fontSize: 14, color: on ? "#C9CDC2" : C.muted, marginTop: 4 }}>{desc}</Text>
              </View>
              <View style={{ width: 28, height: 28, borderRadius: 14, backgroundColor: on ? C.lime : "transparent", borderWidth: on ? 0 : 1.5, borderColor: C.line, alignItems: "center", justifyContent: "center" }}>
                {on ? <Text style={{ color: C.dark, fontFamily: F.bold }}>✓</Text> : null}
              </View>
            </Pressable>
          );
        })}
      </ScrollView>
      <Foot><Btn title="시작하기" disabled={!role} loading={busy} onPress={go} testID="role-start" /></Foot>
    </Screen>
  );
}

export function Settings() {
  const nav = useNav();
  const toast = useToast();
  const [url, setUrl] = useState(getBase());
  const [state, setState] = useState<string | null>(null);
  const u = getUser();
  const test = async () => {
    await setBase(url);
    try { const h = await api("GET", "/api/v1/health", undefined, 6000); setState(h.ai ? "연결됨 · AI 서버 켜짐" : "백엔드 연결됨 · AI 서버 꺼짐"); }
    catch (e: any) { setState("연결 실패 · " + e.message); }
  };
  const switchRole = async () => {
    if (!u) return nav.reset("RoleSelect");
    const role: Role = u.role === "expert" ? "performer" : "expert";
    try { const me = await api("PATCH", "/api/v1/me", { role }); await setUser(me); toast(`${role === "expert" ? "전수자" : "수행자"}로 바꿨어요`); nav.reset(home(role)); }
    catch (e: any) { toast(e.message); }
  };
  return (
    <Screen>
      <Header title="설정" onBack={nav.canPop ? nav.pop : () => nav.reset("Splash")} />
      <ScrollView contentContainerStyle={{ padding: 20, gap: 12 }} keyboardShouldPersistTaps="handled">
        <Text style={T.label}>서버 주소 (백엔드)</Text>
        <TextInput value={url} onChangeText={setUrl} autoCapitalize="none" autoCorrect={false} keyboardType="url" testID="settings-url"
          style={{ height: 50, borderWidth: 1, borderColor: C.line, borderRadius: 12, paddingHorizontal: 14, backgroundColor: C.card, fontFamily: F.regular, fontSize: 15, color: C.ink }} />
        <Text style={T.tiny}>예: http://192.168.0.10:8900 또는 터널 https 주소</Text>
        <Btn title="저장하고 연결 확인" onPress={test} testID="settings-test" />
        {state ? <Text style={[T.small, { color: state.startsWith("연결됨") ? C.oliveText : C.danger }]}>{state}</Text> : null}
        <Card style={{ marginTop: 20 }}>
          <Text style={T.label}>현재 역할</Text>
          <Text style={[T.title, { marginTop: 4, marginBottom: 12 }]}>{u ? (u.role === "expert" ? "전수자" : "수행자") : "선택 안 함"}</Text>
          <Btn kind="outline" title={u ? `${u.role === "expert" ? "수행자" : "전수자"}로 바꾸기` : "역할 선택"} onPress={switchRole} testID="settings-role" />
        </Card>
        <Btn kind="ghost" title="처음 화면으로" onPress={() => nav.reset("Splash")} />
      </ScrollView>
    </Screen>
  );
}
