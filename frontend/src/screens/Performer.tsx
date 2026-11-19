// 수행자: 하단 탭(장비 선택 · 보관함 · 보낸 도움 요청) + 장비 작업 + 장비 인식 + 레슨 소개 + 레슨 완료
import React, { useCallback, useEffect, useRef, useState } from "react";
import { Image, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from "react-native";
import { CameraView, useCameraPermissions } from "expo-camera";
import { abs, api, userHeaders } from "../api";
import { captureFrame } from "../camera";
import * as L from "../logic/lesson";
import { groupByEquipment } from "../logic/works";
import { Thumb } from "../media";
import { useNav } from "../nav";
import { C, F, T } from "../theme";
import { Btn, Card, Chip, Empty, Foot, Header, Logo, Screen, Spinner, StepBanner, StepNo, Tabs, TopTabs, Warn, useToast } from "../ui";
import { useSafeAreaInsets } from "react-native-safe-area-context";

const refUrl = (sid: string, stepId: string) => `/api/skills/${sid}/steps/${stepId}/reference.jpg`;

export function LogoRow() {
  const nav = useNav();
  return (
    <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: 20, paddingTop: 10 }}>
      <Logo />
      <View style={{ flex: 1 }} />
      <Pressable onPress={() => nav.push("Settings")} hitSlop={12} testID="open-settings" accessibilityLabel="설정"><Text style={{ fontSize: 18, color: C.muted }}>⚙</Text></Pressable>
    </View>
  );
}

function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const load = useCallback(async () => {
    setLoading(true);
    try { setData(await fn()); setErr(null); } catch (e: any) { setErr(e.message); } finally { setLoading(false); }
  }, deps);  // eslint-disable-line react-hooks/exhaustive-deps, react-hooks/use-memo
  useEffect(() => { load(); }, [load]);
  return { data, err, loading, reload: load };
}
export { useLoad };

/* ================= 하단 탭 ================= */
export default function PerformerHome() {
  const nav = useNav();
  const [tab, setTab] = useState<"equip" | "library" | "sent">(nav.route.params?.tab || "equip");
  return (
    <Screen>
      <LogoRow />
      <View style={{ flex: 1 }}>
        {tab === "equip" ? <EquipTab /> : tab === "library" ? <LibraryTab /> : <SentTab />}
      </View>
      <Tabs tabs={[{ key: "equip", label: "장비 선택" }, { key: "library", label: "보관함" }, { key: "sent", label: "보낸 도움 요청" }]} active={tab} onChange={setTab} />
    </Screen>
  );
}

function EquipTab() {
  const nav = useNav();
  const { data, err, loading, reload } = useLoad<any[]>(() => api("GET", "/api/skills"));
  const groups = groupByEquipment(data || []);
  return (
    <ScrollView contentContainerStyle={{ padding: 20, gap: 12 }} refreshControl={<RefreshControl refreshing={loading} onRefresh={reload} />}>
      <Text style={[T.h1, { marginBottom: 6 }]}>장비 선택</Text>
      <Pressable onPress={() => nav.push("Scan")} style={styles.scanCard} testID="open-scan">
        <View style={styles.bracketBox}>
          {[0, 1, 2, 3].map(i => <View key={i} style={[styles.bracket, i === 0 && { top: 0, left: 0, borderTopWidth: 2, borderLeftWidth: 2 }, i === 1 && { top: 0, right: 0, borderTopWidth: 2, borderRightWidth: 2 }, i === 2 && { bottom: 0, left: 0, borderBottomWidth: 2, borderLeftWidth: 2 }, i === 3 && { bottom: 0, right: 0, borderBottomWidth: 2, borderRightWidth: 2 }]} />)}
        </View>
        <View style={{ flex: 1 }}>
          <Text style={{ color: "#fff", fontFamily: F.bold, fontSize: 17 }}>카메라로 장비 찾기</Text>
          <Text style={{ color: "#C9CDC2", fontFamily: F.regular, fontSize: 13, marginTop: 4 }}>장비를 비추면 AI가 알아보고 레슨을 찾아 줘요</Text>
        </View>
      </Pressable>
      {err ? <Warn text={`장비 목록을 불러오지 못했어요 · ${err}`} /> : null}
      {!loading && !err && !groups.length ? <View style={{ height: 300 }}><Empty title="이 장비에 등록된 작업이 없어요" body={"아직 승인된 작업이 없어요.\n전수자가 작업을 승인하면 여기에 보여요."} /></View> : null}
      {groups.length ? <Text style={[T.label, { marginTop: 8 }]}>장비 목록에서 고르기</Text> : null}
      {groups.map(g => (
        <Card key={g.equipment} onPress={() => nav.push("EquipWorks", { equipment: g.equipment, skills: g.skills })} testID="equip-card" style={{ flexDirection: "row", alignItems: "center", gap: 14 }}>
          <Thumb uri={g.skills[0]?.steps?.length ? refUrl(g.skills[0].skill_id, g.skills[0].steps[g.skills[0].steps.length - 1].step_id) : null} size={52} />
          <View style={{ flex: 1 }}>
            <Text style={T.title}>{g.equipment}</Text>
            <Text style={T.small}>작업 {g.skills.length}개</Text>
          </View>
          <Text style={{ color: C.muted, fontSize: 18 }}>›</Text>
        </Card>
      ))}
    </ScrollView>
  );
}

/* 장비 작업 (Figma '장비 작업' — 비어 있으면 [돌아가기]) */
export function EquipWorks() {
  const nav = useNav();
  const { equipment, skills } = nav.route.params || {};
  return (
    <Screen>
      <Header title="장비 작업" onBack={nav.pop} />
      <StepBanner text={equipment} />
      {!skills?.length ? (
        <Empty title="이 장비에 등록된 작업이 없어요" body={"이 장비에는 아직 승인된 작업이 없어요.\n다른 장비를 선택해 작업을 확인해 보세요."} action={<Btn title="돌아가기" onPress={nav.pop} />} />
      ) : (
        <ScrollView contentContainerStyle={{ padding: 20, gap: 12 }}>
          {skills.map((sk: any) => <LessonCard key={sk.skill_id} sk={sk} onPress={() => nav.push("LessonIntro", { skillId: sk.skill_id })} />)}
        </ScrollView>
      )}
    </Screen>
  );
}

function LessonCard({ sk, onPress }: { sk: any; onPress: () => void }) {
  const last = (sk.steps || []).slice(-1)[0];
  return (
    <Card onPress={onPress} testID="lesson-card" style={{ flexDirection: "row", gap: 14, alignItems: "center" }}>
      <Thumb uri={last ? refUrl(sk.skill_id, last.step_id) : null} size={64} radius={10} />
      <View style={{ flex: 1 }}>
        <Text style={T.title}>{sk.title}</Text>
        <Text style={T.small}>{sk.n_steps}단계{sk.equipment ? ` · ${sk.equipment}` : ""}</Text>
      </View>
      <Text style={{ color: C.muted, fontSize: 18 }}>›</Text>
    </Card>
  );
}

/* 장비 인식 (Figma 오류 FR-03 '장비 인식' 흐름) */
export function Scan() {
  const nav = useNav();
  const [perm, requestPerm] = useCameraPermissions();
  const cam = useRef<CameraView>(null);
  const [found, setFound] = useState<any>(null);
  const [failed, setFailed] = useState(false);
  const [msg, setMsg] = useState("장비를 화면 가운데에 비춰 주세요");
  const alive = useRef(true);
  const paused = useRef(false);
  const ins = useSafeAreaInsets();
  useEffect(() => () => { alive.current = false; }, []);
  useEffect(() => { if (perm && !perm.granted && perm.canAskAgain) requestPerm(); }, [perm, requestPerm]);

  const loop = async () => {
    let tries = 0;
    await new Promise(r => setTimeout(r, 600));
    while (alive.current) {
      if (paused.current) { await new Promise(r => setTimeout(r, 300)); continue; }
      const f = await captureFrame(cam.current, { maxEdge: 800, withSmall: false }).catch(() => null);
      if (f) {
        try {
          const r = await api("POST", "/api/recognize", { image_base64: f.b64 });
          if (!alive.current) return;
          if (r.recognized && r.skill_id) { paused.current = true; setFound(r); tries = 0; continue; }
          tries++; setMsg("찾는 중이에요… 장비 전체가 보이게 해 주세요");
        } catch (e: any) {
          tries++;
          if (e.status === 503) { setMsg("인식기를 쓸 수 없어요. 목록에서 골라 주세요."); paused.current = true; setFailed(true); continue; }
        }
        if (tries >= 8) { paused.current = true; setFailed(true); }
      }
      await new Promise(r => setTimeout(r, 900));
    }
  };

  return (
    <View style={{ flex: 1, backgroundColor: C.dark }}>
      {perm?.granted ? <CameraView ref={cam} style={StyleSheet.absoluteFill} facing="back" animateShutter={false} onCameraReady={loop} /> : null}
      <View style={{ paddingTop: ins.top }}><Header title="장비 인식" onBack={nav.pop} dark /></View>
      <View style={{ flex: 1, margin: 28, marginBottom: 120 }} pointerEvents="none">
        {[0, 1, 2, 3].map(i => <View key={i} style={[styles.bigBracket, i === 0 && { top: 0, left: 0, borderTopWidth: 3, borderLeftWidth: 3 }, i === 1 && { top: 0, right: 0, borderTopWidth: 3, borderRightWidth: 3 }, i === 2 && { bottom: 0, left: 0, borderBottomWidth: 3, borderLeftWidth: 3 }, i === 3 && { bottom: 0, right: 0, borderBottomWidth: 3, borderRightWidth: 3 }]} />)}
      </View>
      {!perm?.granted && perm && !perm.canAskAgain ? (
        <View style={[styles.scanSheet, { paddingBottom: Math.max(ins.bottom, 16) }]}>
          <Warn text="카메라 권한이 꺼져 있어요" />
          <Text style={[T.small, { marginVertical: 10 }]}>설정에서 권한을 허용하거나 장비 목록에서 골라 주세요.</Text>
          <Btn title="장비 목록에서 고르기" onPress={nav.pop} />
        </View>
      ) : found ? (
        <View style={[styles.scanSheet, { paddingBottom: Math.max(ins.bottom, 16) }]} testID="scan-found">
          <Text style={T.h2}>{found.title}</Text>
          <Text style={[T.small, { marginTop: 4, marginBottom: 14 }]}>이 장비의 레슨을 시작할까요?</Text>
          <View style={{ flexDirection: "row", gap: 10 }}>
            <Btn kind="outline" title="아니요" style={{ flex: 1 }} onPress={() => { setFound(null); paused.current = false; }} />
            <Btn title="시작" style={{ flex: 2 }} onPress={() => nav.replace("LessonIntro", { skillId: found.skill_id })} testID="scan-start" />
          </View>
        </View>
      ) : failed ? (
        <View style={[styles.scanSheet, { paddingBottom: Math.max(ins.bottom, 16) }]}>
          <Warn text="어떤 장비인지 알아보지 못했어요" />
          <Text style={[T.small, { marginVertical: 10 }]}>{msg.includes("인식기") ? msg : "장비 전체가 화면에 들어오게 비추거나 목록에서 골라 주세요."}</Text>
          <Btn title="다시 인식하기" onPress={() => { setFailed(false); paused.current = false; }} />
          <Btn kind="outline" title="장비 목록에서 고르기" style={{ marginTop: 10 }} onPress={nav.pop} />
        </View>
      ) : (
        <View style={{ position: "absolute", bottom: Math.max(ins.bottom, 16) + 40, left: 0, right: 0, alignItems: "center" }}>
          <Text style={{ color: C.limeText, fontFamily: F.medium, fontSize: 15 }} testID="scan-msg">{msg}</Text>
        </View>
      )}
    </View>
  );
}

/* 레슨 소개 */
export function LessonIntro() {
  const nav = useNav();
  const { skillId } = nav.route.params || {};
  const { data: sk, err } = useLoad<any>(() => api("GET", `/api/skills/${skillId}`), [skillId]);
  if (err) return <Screen><Header title="레슨" onBack={nav.pop} /><Empty title="레슨을 불러오지 못했어요" body={err} action={<Btn title="돌아가기" onPress={nav.pop} />} /></Screen>;
  if (!sk) return <Screen><Header title="레슨" onBack={nav.pop} /><View style={{ flex: 1, justifyContent: "center" }}><Spinner size="large" /></View></Screen>;
  const last = (sk.steps || []).slice(-1)[0];
  return (
    <Screen>
      <Header title="레슨 소개" onBack={nav.pop} />
      <ScrollView contentContainerStyle={{ padding: 20, paddingTop: 4, gap: 14 }}>
        {last ? (
          <View style={{ height: 190, borderRadius: 14, overflow: "hidden", backgroundColor: C.limeSoft }}>
            <Image source={{ uri: abs(refUrl(skillId, last.step_id)), headers: userHeaders() }} style={{ flex: 1 }} resizeMode="cover" />
            <Chip label="완성하면 이렇게 돼요" style={{ position: "absolute", left: 12, top: 12 }} />
          </View>
        ) : null}
        <Text style={T.h1} testID="intro-title">{sk.title}</Text>
        <Text style={T.small}>{sk.n_steps}단계 · 약 {Math.max(2, Math.round(sk.n_steps * 0.7))}분 · 전수자 시연을 보고 따라 해요</Text>
        {(sk.steps || []).map((s: any, i: number) => (
          <Card key={s.step_id} style={{ flexDirection: "row", gap: 12, alignItems: "center" }}>
            <StepNo n={i + 1} />
            <Text style={[T.body, { flex: 1 }]}>{s.title}</Text>
          </Card>
        ))}
      </ScrollView>
      <Foot><Btn title="레슨 시작하기" onPress={() => nav.replace("Lesson", { skillId, title: sk.title })} testID="intro-start" /></Foot>
    </Screen>
  );
}

/* 레슨 완료 (Figma '[NEW] 레슨 완료 · 추가') */
export function LessonDone() {
  const nav = useNav();
  const { view, records, startedAt, endedAt, skillId } = nav.route.params;
  const sum = L.lessonSummary(records, startedAt, endedAt);
  const [all, setAll] = useState(false);
  const shown = all ? records : records.slice(0, 3);
  return (
    <Screen>
      <Header title="레슨 완료" onBack={() => nav.reset("PerformerHome")} />
      <StepBanner text={view.skill_title} />
      <ScrollView contentContainerStyle={{ padding: 20, gap: 14 }}>
        <View style={{ alignSelf: "center", width: 72, height: 72, borderRadius: 36, backgroundColor: C.olive, alignItems: "center", justifyContent: "center" }}>
          <Text style={{ color: "#fff", fontSize: 34, fontFamily: F.bold }}>✓</Text>
        </View>
        <Text style={[T.h1, { fontSize: 28 }]} testID="done-title">인수인계 완료!</Text>
        <Text style={T.small}>{view.skill_title}{"\n"}{sum.done}단계를 차근차근 해냈어요.</Text>
        <View style={{ flexDirection: "row", gap: 10 }}>
          {[[`${sum.done}/${view.n_steps}`, "단계 완료"], [`${sum.ai}/${sum.done}`, "AI 확인"], [sum.clock, "걸린 시간"]].map(([v, l]) => (
            <View key={l} style={styles.stat} testID="done-stat"><Text style={{ fontFamily: F.bold, fontSize: 22, color: C.oliveText }}>{v}</Text><Text style={T.small}>{l}</Text></View>
          ))}
        </View>
        <Text style={T.h2}>단계별 기록</Text>
        {shown.map((r: any, i: number) => (
          <Card key={r.step_id + i} style={{ flexDirection: "row", gap: 10, alignItems: "center", padding: 10 }}>
            <Thumb uri={r.capture} size={44} />
            <View style={{ flex: 1 }}>
              <Text style={T.body} numberOfLines={1}>{String(i + 1).padStart(2, "0")}  {r.instruction}</Text>
              <Text style={{ fontFamily: F.medium, fontSize: 13, color: C.oliveText }}>✓ {r.kind === "ai" ? "AI 확인" : "직접 확인"}</Text>
            </View>
          </Card>
        ))}
        {records.length > 3 && !all ? <Pressable onPress={() => setAll(true)}><Text style={[T.label, { color: C.ink }]}>나머지 {records.length - 3}단계 기록 보기 ›</Text></Pressable> : null}
      </ScrollView>
      <Foot style={{ flexDirection: "row" }}>
        <Btn kind="outline" title="다시 하기" style={{ flex: 1 }} onPress={() => nav.replace("LessonIntro", { skillId })} testID="done-again" />
        <Btn title="처음으로" style={{ flex: 1 }} onPress={() => nav.reset("PerformerHome")} testID="done-home" />
      </Foot>
    </Screen>
  );
}

/* 보관함 (북마크 | 질문·답변) */
function LibraryTab() {
  const nav = useNav();
  const toast = useToast();
  const [t, setT] = useState<"bm" | "qa">("bm");
  const bm = useLoad<any[]>(() => api("GET", "/api/v1/me/bookmarks"));
  const qa = useLoad<any[]>(() => api("GET", "/api/v1/me/saved-answers"));
  const cur = t === "bm" ? bm : qa;
  return (
    <View style={{ flex: 1 }}>
      <Text style={[T.h1, { paddingHorizontal: 20, marginTop: 14, marginBottom: 6 }]}>보관함</Text>
      <View style={{ paddingHorizontal: 20 }}><TopTabs tabs={[{ key: "bm", label: "북마크" }, { key: "qa", label: "질문·답변" }]} active={t} onChange={setT} /></View>
      {cur.err ? <Warn text={cur.err} style={{ margin: 20 }} /> : null}
      {!cur.loading && !cur.err && !(cur.data || []).length ? (
        t === "bm" ? <Empty title="아직 북마크한 단계가 없어요" body={"아직 저장된 단계가 없어요.\n작업 가이드에서 단계를 북마크해 보세요."} />
          : <Empty title="아직 저장한 질문·답변이 없어요" body={"AI 답변을 아직 저장하지 않았어요.\n답변을 저장하면 이곳에 표시돼요."} />
      ) : (
        <ScrollView contentContainerStyle={{ padding: 20, gap: 10 }} refreshControl={<RefreshControl refreshing={cur.loading} onRefresh={cur.reload} />}>
          {t === "bm" ? (bm.data || []).map(b => (
            <Card key={b.id} onPress={() => nav.push("Lesson", { skillId: b.skill_id, startStepId: b.step_id })} testID="bookmark-item">
              <Text style={T.label}>{b.skill_title || b.skill_id} · {b.step_index != null ? `${b.step_index + 1}단계` : b.step_id}</Text>
              <Text style={[T.title, { marginTop: 4 }]}>{b.instruction}</Text>
              <View style={{ flexDirection: "row", justifyContent: "space-between", marginTop: 10 }}>
                <Text style={[T.small, { color: C.oliveText }]}>이 단계부터 이어 하기 ›</Text>
                <Pressable hitSlop={8} onPress={async () => { await api("DELETE", `/api/v1/me/bookmarks/${b.id}`).catch(() => {}); toast("북마크를 해제했어요"); bm.reload(); }}><Text style={T.small}>삭제</Text></Pressable>
              </View>
            </Card>
          )) : (qa.data || []).map(a => (
            <Card key={a.id} testID="saved-answer">
              <Chip label="저장된 답변" style={{ marginBottom: 8 }} />
              <Text style={T.label}>{a.skill_title || a.skill_id}</Text>
              <Text style={[T.title, { marginTop: 4 }]}>{a.question}</Text>
              <Text style={[T.body, { marginTop: 6 }]}>{a.answer}</Text>
              <Pressable hitSlop={8} style={{ alignSelf: "flex-end", marginTop: 8 }} onPress={async () => { await api("DELETE", `/api/v1/me/saved-answers/${a.id}`).catch(() => {}); qa.reload(); }}><Text style={T.small}>삭제</Text></Pressable>
            </Card>
          ))}
        </ScrollView>
      )}
    </View>
  );
}

/* 보낸 도움 요청 */
function SentTab() {
  const { data, err, loading, reload } = useLoad<any[]>(() => api("GET", "/api/v1/me/requests"));
  useEffect(() => { const iv = setInterval(reload, 8000); return () => clearInterval(iv); }, [reload]);
  return (
    <View style={{ flex: 1 }}>
      <Text style={[T.h1, { paddingHorizontal: 20, marginTop: 14 }]}>보낸 도움 요청</Text>
      {err ? <Warn text={err} style={{ margin: 20 }} /> : null}
      {!loading && !err && !(data || []).length ? (
        <Empty title="아직 보낸 도움 요청이 없어요" body={"AI가 답변하지 못할 때 도움을 요청하면\n보낸 요청을 이곳에서 확인할 수 있어요."} />
      ) : (
        <ScrollView contentContainerStyle={{ padding: 20, gap: 10 }} refreshControl={<RefreshControl refreshing={false} onRefresh={reload} />}>
          {(data || []).map(r => (
            <Card key={r.request_id} testID="sent-request">
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                <Text style={T.label}>{r.skill_title || r.skill_id}</Text>
                <Chip label={r.status === "answered" ? "답변 완료" : "답변 대기"} tone={r.status === "answered" ? "olive" : "wait"} />
              </View>
              <Text style={[T.title, { marginTop: 6 }]}>{r.question}</Text>
              {r.answer ? <View style={{ backgroundColor: C.limeSoft, borderRadius: 10, padding: 10, marginTop: 10 }}><Text style={[T.label, { color: C.oliveText }]}>전수자 답변</Text><Text style={T.body}>{r.answer}</Text></View> : null}
            </Card>
          ))}
        </ScrollView>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  scanCard: { flexDirection: "row", alignItems: "center", gap: 16, backgroundColor: C.charcoal, borderRadius: 16, padding: 18 },
  bracketBox: { width: 48, height: 48 },
  bracket: { position: "absolute", width: 14, height: 14, borderColor: C.lime },
  bigBracket: { position: "absolute", width: 34, height: 34, borderColor: C.lime },
  scanSheet: { position: "absolute", left: 0, right: 0, bottom: 0, backgroundColor: C.card, borderTopLeftRadius: 24, borderTopRightRadius: 24, padding: 20 },
  stat: { flex: 1, backgroundColor: C.card, borderRadius: 14, paddingVertical: 16, alignItems: "center", gap: 6 },
});
