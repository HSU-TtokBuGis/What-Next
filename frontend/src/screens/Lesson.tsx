// 레슨 (Figma: 레슨 · 배우기 / 레슨 · 해보기 / 결과 바텀시트 / 레슨 중 질문 시트 / 레슨 그만두기 모달)
// 판정·통과 확정·안내는 서버 값만 쓴다 (confirmed, hint, assist, target_locate). 흐름은 learn.html과 같다.
import React, { useCallback, useEffect, useRef, useState } from "react";
import { Image, LayoutChangeEvent, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { CameraView, useCameraPermissions } from "expo-camera";
import * as Speech from "expo-speech";
import * as Haptics from "expo-haptics";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { abs, api, userHeaders } from "../api";
import { captureFrame, Frame, pickPictureSize } from "../camera";
import * as L from "../logic/lesson";
import { coverRect, nextOverlay, shiftedBox } from "../logic/overlay";
import { meanDiff, updateStillness } from "../logic/frames";
import { BeforeAfter, DemoClip, Thumb } from "../media";
import { useNav } from "../nav";
import { C, F, T } from "../theme";
import { Bar, Btn, Chip, Dialog, Screen, Sheet, Spinner, StepBanner, useToast } from "../ui";
import { QaSheet } from "./QaSheet";
// 기존 추적 코드 (server/whatnext/static/motion_estimator.js 복사본)
// eslint-disable-next-line @typescript-eslint/no-require-imports
const Motion = require("../logic/motion_estimator.js");

type Rec = { step_id: string; instruction: string; kind: "ai" | "self"; capture?: string | null };
type Outcome = ReturnType<typeof L.claimOutcome>;

export default function Lesson() {
  const nav = useNav();
  const toast = useToast();
  const { skillId, startStepId, title } = nav.route.params || {};
  const [view, setView] = useState<any>(null);
  const [phase, setPhase] = useState<"learn" | "try">("learn");
  const [err, setErr] = useState<string | null>(null);
  const [quit, setQuit] = useState(false);
  const [qa, setQa] = useState(false);
  const [tts, setTts] = useState(false);
  const [marks, setMarks] = useState<Record<string, string>>({});
  const [pass, setPass] = useState<null | { kind: "ai" | "self" }>(null);
  const [check, setCheck] = useState<null | { out: Outcome; mine?: string | null }>(null);
  const records = useRef<Rec[]>([]);
  const startedAt = useRef(0);
  const lastCapture = useRef<string | null>(null);
  const sid = view?.session_id as string | undefined;
  const st = view?.step;

  const event = useCallback((e: Record<string, unknown>) => {
    if (sid) api("POST", `/api/sessions/${sid}/events`, { type: "user_action", client_ts: Date.now(), ...e }).catch(() => {});
  }, [sid]);

  useEffect(() => {
    nav.setBackHandler(() => { setQuit(true); return true; });
    (async () => {
      try {
        const v = await api("POST", "/api/v1/sessions", { skill_id: skillId, start_step_id: startStepId });
        setView(v); startedAt.current = Date.now();
      } catch (e: any) { setErr(e.message); }
      try {
        const bm: any[] = await api("GET", "/api/v1/me/bookmarks");
        setMarks(Object.fromEntries(bm.filter(b => b.skill_id === skillId).map(b => [b.step_id, b.id])));
      } catch { /* 북마크 없음 */ }
    })();
    return () => { Speech.stop(); };
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { if (st && tts && phase === "learn") { Speech.stop(); Speech.speak(st.instruction, { language: "ko-KR", rate: 1.0 }); } }, [st?.step_id, tts, phase]);  // eslint-disable-line react-hooks/exhaustive-deps

  const toggleMark = async () => {
    if (!st) return;
    const id = marks[st.step_id];
    try {
      if (id) { await api("DELETE", `/api/v1/me/bookmarks/${id}`); const m = { ...marks }; delete m[st.step_id]; setMarks(m); toast("북마크를 해제했어요"); }
      else {
        const b = await api("POST", "/api/v1/me/bookmarks", { skill_id: skillId, step_id: st.step_id, step_index: view.step_index, instruction: st.instruction, skill_title: view.skill_title });
        setMarks({ ...marks, [st.step_id]: b.id }); toast("☆ 북마크했어요 · 보관함에서 다시 볼 수 있어요");
      }
    } catch (e: any) { toast(e.message); }
  };

  const onPass = useCallback((kind: "ai" | "self", r?: any) => {
    if (!st) return;
    records.current.push({ step_id: st.step_id, instruction: st.instruction, kind, capture: lastCapture.current });
    setCheck(null); setPass({ kind });
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {});
    if (tts) Speech.speak(kind === "ai" ? "좋아요! 정확하게 했어요" : "좋아요", { language: "ko-KR" });
    event({ action: "lesson_pass", step_id: st.step_id, kind, rule: r?.evidence?.rule });
  }, [st, tts, event]);

  const goNext = useCallback(async () => {
    setPass(null);
    if (view.is_last) {
      const recs = records.current;
      api("POST", "/api/v1/me/lesson-runs", { skill_id: skillId, skill_title: view.skill_title, session_id: sid,
        duration_sec: (Date.now() - startedAt.current) / 1000, records: recs }).catch(() => {});
      nav.replace("LessonDone", { view, records: recs, startedAt: startedAt.current, endedAt: Date.now(), skillId });
      return;
    }
    try { setView(await api("POST", `/api/sessions/${sid}/next`)); setPhase("learn"); }
    catch (e: any) { toast("다음 단계로 가지 못했어요: " + e.message); }
  }, [view, sid, skillId, nav, toast]);

  if (err) {
    return (
      <Screen>
        <View style={{ flex: 1, justifyContent: "center", padding: 24, gap: 16 }}>
          <Text style={[T.h2, { textAlign: "center" }]}>레슨을 시작하지 못했어요</Text>
          <Text style={[T.small, { textAlign: "center" }]}>{err}</Text>
          <Btn title="돌아가기" onPress={nav.pop} />
        </View>
      </Screen>
    );
  }
  if (!view || !st) return <Screen><View style={{ flex: 1, alignItems: "center", justifyContent: "center", gap: 12 }}><Spinner size="large" /><Text style={T.small}>레슨을 준비하고 있어요</Text></View></Screen>;

  const banner = `${view.equipment || view.skill_title || title || ""} · Step ${view.step_index + 1}/${view.n_steps}`;
  const segs = L.progressSegments(view.n_steps, view.step_index, phase);
  const sheetText = pass ? L.passSheet(view, pass.kind, null) : null;
  const common = { st, banner, segs, marked: !!marks[st.step_id], onMark: toggleMark, onQuit: () => setQuit(true) };

  return (
    <>
      {phase === "learn" ? (
        <LearnView {...common} view={view} tts={tts} onTts={() => { const t = !tts; setTts(t); if (!t) Speech.stop(); }}
          onTry={() => { event({ action: "lesson_try", step_id: st.step_id }); setPhase("try"); }} onAsk={() => setQa(true)} />
      ) : (
        <TryView {...common} sid={sid!} paused={!!pass || !!check || qa || quit}
          onBack={() => { event({ action: "lesson_back_to_learn" }); setPhase("learn"); }} onAsk={() => setQa(true)}
          onCapture={(c: string) => { lastCapture.current = c; }} onPass={onPass}
          onClaimResult={(out: Outcome, mine: string | null) => { lastCapture.current = mine || lastCapture.current; if (out.kind === "pass") onPass("ai"); else setCheck({ out, mine }); }}
          event={event} />
      )}

      {/* 통과 바텀시트 (AI / 직접 / 마지막) */}
      <Sheet visible={!!pass} dismissable={false} testID="pass-sheet">
        {sheetText ? <PassBody text={sheetText} onNext={goNext} /> : null}
      </Sheet>

      {/* 다시 확인 바텀시트 (미확인 / 시작 전 / 직접) */}
      <Sheet visible={!!check} onClose={() => setCheck(null)} testID="check-sheet">
        {check ? (
          <View>
            <Text style={[T.h2, { marginBottom: 8 }]} testID="check-title">{check.out.kind === "pass" ? "" : check.out.title}</Text>
            {check.out.kind !== "pass" && check.out.variant === "direct" && check.out.aiSimilar ? <Chip label="AI도 완료 장면과 비슷하다고 봐요" style={{ alignSelf: "stretch", marginBottom: 8 }} /> : null}
            <Text style={[T.body, { color: C.muted, marginBottom: 14 }]} testID="check-msg">{check.out.kind === "pass" ? "" : check.out.message}</Text>
            <View style={{ flexDirection: "row", gap: 12, marginBottom: 16 }}>
              {[["내 화면", check.mine], ["전수자 완료 장면", st.reference_image_url]].filter(([, u]) => !!u).map(([cap, u]) => (
                <View key={cap as string} style={{ flex: 1 }}>
                  <Text style={[T.label, { color: C.ink, marginBottom: 6 }]}>{cap}</Text>
                  <Image source={{ uri: abs(u as string), headers: userHeaders() }} style={{ height: 120, borderRadius: 10, backgroundColor: C.limeSoft }} resizeMode="cover" />
                </View>
              ))}
            </View>
            <Btn title="다시 해볼게요" testID="check-retry" onPress={() => { setCheck(null); event({ action: "lesson_retry", step_id: st.step_id }); }} />
            {st.manual_allowed !== false && check.out.kind !== "pass" ? (
              <Btn kind="outline" style={{ marginTop: 10 }} title={check.out.selfLabel} testID="check-self" onPress={async () => {
                try { await api("POST", `/api/sessions/${sid}/manual_confirm`, {}); onPass("self"); } catch (e: any) { toast(e.message); }
              }} />
            ) : null}
            <Text style={[T.tiny, { marginTop: 14 }]}>AI 판단은 참고예요. 안전을 먼저 확인해요.</Text>
          </View>
        ) : null}
      </Sheet>

      <QaSheet visible={qa} onClose={() => setQa(false)} sid={sid!} view={view} skillId={skillId} tts={tts} />

      <Dialog visible={quit} title="레슨을 그만둘까요?" body="진행 상황은 저장되지 않아요." cancel="계속할게요" confirm="그만두기"
        onCancel={() => setQuit(false)} onConfirm={() => { setQuit(false); event({ action: "lesson_quit" }); Speech.stop(); nav.pop(); }} />
    </>
  );
}

/* ---------- 공통 머리 (✕ 제목 ☆북마크 + 진행 막대 + Step 띠) ---------- */
function LessonHead({ title, dark, segs, banner, marked, onMark, onQuit, extra }:
  { title: string; dark?: boolean; segs: number[]; banner: string; marked: boolean; onMark: () => void; onQuit: () => void; extra?: React.ReactNode }) {
  const col = dark ? "#fff" : C.ink;
  return (
    <View>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: 20, height: 52, gap: 14 }}>
        <Pressable onPress={onQuit} hitSlop={12} testID="lesson-quit" accessibilityLabel="레슨 그만두기"><Text style={{ fontSize: 22, color: col }}>✕</Text></Pressable>
        <Text style={[T.h2, { color: col, flex: 1 }]}>{title}</Text>
        <Pressable onPress={onMark} hitSlop={10} testID="bookmark"><Text style={{ fontFamily: F.medium, fontSize: 14, color: col }}>{marked ? "★ 북마크" : "☆ 북마크"}</Text></Pressable>
      </View>
      {extra}
      <View style={{ flexDirection: "row", gap: 4, paddingHorizontal: 20, marginTop: 6, marginBottom: 12 }} testID="progress">
        {segs.map((v, i) => (
          <View key={i} style={{ flex: 1, height: 7, borderRadius: 4, backgroundColor: dark ? "rgba(255,255,255,0.85)" : C.limeSoft, overflow: "hidden" }}>
            <View style={{ width: `${Math.round(v * 100)}%`, height: 7, backgroundColor: C.olive }} />
          </View>
        ))}
      </View>
      <StepBanner text={banner} />
    </View>
  );
}

/* ---------- 배우기 ---------- */
function LearnView({ st, view, banner, segs, marked, onMark, onQuit, tts, onTts, onTry, onAsk }: any) {
  const [failedStep, setFailedStep] = useState<string | null>(null);
  const clipFailed = failedStep === st.step_id;
  const notes = L.learnNotes(st);
  const ins = useSafeAreaInsets();
  return (
    <Screen>
      <LessonHead title="레슨 · 배우기" segs={segs} banner={banner} marked={marked} onMark={onMark} onQuit={onQuit}
        extra={<Pressable onPress={onTts} testID="tts" style={{ alignSelf: "flex-end", marginRight: 20, marginTop: -4 }}><Text style={{ fontFamily: F.medium, fontSize: 13, color: C.ink }}>{tts ? "🔊 읽는 중" : "읽어 주기"}</Text></Pressable>} />
      <ScrollView contentContainerStyle={{ padding: 20, paddingTop: 14, gap: 14 }}>
        {st.lesson_clip && !clipFailed
          ? <DemoClip key={st.step_id} url={st.lesson_clip.url} onError={() => setFailedStep(st.step_id)} />
          : <BeforeAfter before={st.reference_before_url} after={st.reference_image_url} />}
        <View>
          <Text style={[T.small, { color: C.ink }]} testID="learn-no">{view.step_index + 1} / {view.n_steps}단계</Text>
          <Text style={[T.h1, { marginTop: 6 }]} testID="learn-instr">{st.instruction}</Text>
        </View>
        {st.reference_image_url ? (
          <View style={styles.goal} testID="learn-goal">
            <Thumb uri={st.reference_image_url} size={62} />
            <View style={{ flex: 1 }}>
              <Text style={[T.title, { marginBottom: 4 }]}>이렇게 되면 완료</Text>
              <Text style={T.small}>{(st.completion_criteria || [])[0] || "전수자 완료 장면과 같아지면 완료"}</Text>
            </View>
          </View>
        ) : null}
        {notes.filter(n => n.kind === "caution").map((n, i) => (
          <View key={"c" + i} style={styles.note}><Text style={[T.label, { color: C.ink }]}>{n.label}</Text><Text style={T.body}>{n.text}</Text></View>
        ))}
        {notes.filter(n => n.kind !== "caution").map((n, i) => (
          <View key={"n" + i}><Text style={[T.label, { color: C.ink }]}>{n.label}</Text><Text style={T.body}>{n.text}</Text></View>
        ))}
      </ScrollView>
      <View style={{ flexDirection: "row", gap: 12, paddingHorizontal: 20, paddingBottom: Math.max(ins.bottom, 14), paddingTop: 8 }}>
        <Btn kind="outline" title="질문" onPress={onAsk} style={{ flex: 1 }} testID="learn-ask" />
        <Btn title="해볼게요" onPress={onTry} style={{ flex: 1.8 }} testID="learn-go" />
      </View>
    </Screen>
  );
}

/* ---------- 해보기 (카메라) ---------- */
// 실기기 속도 기록 (서버 실험 로그): 찍기에 걸린 시간 · 찍은 뒤 보내기까지 지난 시간
const frameMeta = (f: Frame) => ({ client_ts: Date.now(), frame_age_ms: Date.now() - f.at, frame_w: f.w, frame_h: f.h, capture_ms: f.captureMs });

function TryView({ st, sid, banner, segs, marked, onMark, onQuit, onBack, onAsk, onPass, onClaimResult, onCapture, paused, event }: any) {
  const [perm, requestPerm] = useCameraPermissions();
  const cam = useRef<CameraView>(null);
  const [size, setSize] = useState<string | undefined>(undefined);
  const [meter, setMeter] = useState<{ text: string; level: number; tone: string; sub?: string }>(L.initialMeter(st, "camera"));
  const [busyDot, setBusyDot] = useState(false);
  const [claiming, setClaiming] = useState(false);
  const [overlay, setOverlay] = useState<any>(null);
  const [frameWH, setFrameWH] = useState<[number, number]>([720, 1280]);
  const [layout, setLayout] = useState<[number, number]>([360, 800]);
  const ins = useSafeAreaInsets();
  const S = useRef({ alive: true, ready: false, stableSince: 0, prev: null as any, checkBusy: false, lastCheck: 0, locBusy: false, lastLoc: 0,
    loc: { overlay: null as any, lastBox: null as any, miss: 0 }, track: null as any, buffer: [] as string[], consec: 0, latest: null as Frame | null, paused: false, claiming: false, capFail: 0 });
  useEffect(() => { S.current.paused = paused; S.current.claiming = claiming; }, [paused, claiming]);
  const canAI = L.checkable(st) || L.assistable(st);

  useEffect(() => { if (perm && !perm.granted && perm.canAskAgain) requestPerm(); }, [perm, requestPerm]);

  const runLocate = async (f: Frame) => {
    const s = S.current; s.locBusy = true; s.lastLoc = Date.now(); const stableAt = s.stableSince;
    try {
      const r = await api("POST", `/api/sessions/${sid}/locate`, { image_base64: f.b64, meta: { step_id: st.step_id, ...frameMeta(f) } });
      if (!s.alive || s.stableSince !== stableAt) return;           // 찾는 동안 화면이 움직였으면 버린다
      const nx = nextOverlay(r, s.loc); s.loc = nx;
      if (nx.overlay && nx.fresh && f.small) s.track = { box: nx.overlay, g: f.small.g, w: f.small.w, h: f.small.h, center: [0, 0] };
      else if (!nx.overlay) s.track = null;
      setOverlay(nx.overlay);
    } catch { /* 표시만 — 실패하면 그대로 */ } finally { s.locBusy = false; }
  };

  const runCheck = async (f: Frame) => {
    const s = S.current; s.checkBusy = true; s.lastCheck = Date.now(); setBusyDot(true);
    const body = st.check_input === "window" ? (s.buffer.length >= 4 ? { frames: s.buffer.slice() } : null) : { image_base64: f.b64 };
    let r: any = null;
    try {
      if (body) r = await api("POST", `/api/sessions/${sid}/check`, { ...body, meta: { step_id: st.step_id, check_mode: "LESSON_AUTO", trigger_reason: "stream", ...frameMeta(f) } });
    } catch { /* 다음 차례에 다시 */ } finally { s.checkBusy = false; setBusyDot(false); }
    if (!r || !s.alive || s.paused || s.claiming) return;
    s.consec = r.status === "COMPLETE" ? s.consec + 1 : 0;
    if (L.isConfirmed(r, { claim: false, consec: s.consec })) { onCapture(f.b64); onPass("ai", r); return; }
    if (s.loc.miss >= L.LOC_MISS_WARN && st.target && st.target.locatable) setMeter({ text: "대상이 화면에 보이게 해 주세요", level: 0.1, tone: "warn" });
    else setMeter(L.meterFromResult(r));
  };

  // 카메라 루프: 찍기 → 멈춤 판단·상자 추적 → (멈췄으면) 자동 확인·"여기" 찾기
  const loop = useCallback(async () => {
    const s = S.current;
    await new Promise(res => setTimeout(res, 700));
    let first = true;
    while (s.alive) {
      if (s.paused || s.claiming) { await new Promise(res => setTimeout(res, 150)); continue; }
      let f: Frame | null = null;
      try { f = await captureFrame(cam.current); s.capFail = 0; }
      catch (e: any) {
        f = null; s.capFail += 1;
        if (s.capFail === 1 || s.capFail % 20 === 0) console.warn("카메라 프레임 실패", e?.message || e);
        if (s.capFail === 3) setMeter({ text: "카메라 화면을 가져오지 못했어요 · [다 했어요]로 직접 확인", level: 0, tone: "warn" });
      }
      if (!s.alive) return;
      if (!f) { await new Promise(res => setTimeout(res, 300)); continue; }
      s.latest = f; setFrameWH([f.w, f.h]);
      if (first) {                                                   // [해볼게요] 직후 = 이 수행자 시점의 '작업 전' (E27)
        first = false;
        if (L.needsBaseline(st)) { try { await api("POST", `/api/sessions/${sid}/baseline`, { image_base64: f.b64 }); } catch { /* 기준 없이 d1만 */ } }
        s.ready = true; setMeter(L.initialMeter(st, "ready"));
      }
      const now = Date.now();
      s.stableSince = updateStillness(s.stableSince, s.prev ? meanDiff(s.prev, f.small) : 1, now);
      s.prev = f.small;
      if (s.track && f.small && s.track.w === f.small.w && s.track.h === f.small.h) {    // "여기" 상자 따라가기 (E30)
        const r = Motion.estimateShift(s.track.g, f.small.g, f.small.w, f.small.h, { center: s.track.center, coarseSearch: 6 });
        if (r.edge || r.residual > 0.1) { s.track = null; s.loc = { ...s.loc, overlay: null, lastBox: null }; setOverlay(null); }
        else { s.track.center = [r.dx, r.dy]; const b = shiftedBox(s.track.box, r.sx, r.sy, f.small.w, f.small.h); s.loc = { ...s.loc, overlay: b }; setOverlay(b); }
      }
      if (st.check_input === "window") { s.buffer.push(f.b64); if (s.buffer.length > L.windowFrames(st)) s.buffer.shift(); }
      // 멈춤 판정: 연속 두 장이 비슷하면 (사진 간격 ≈ 0.3~0.6 s라 learn.html의 0.25 s 멈춤과 같은 뜻)
      const still = !!s.stableSince && s.stableSince < now;           // 앞 장부터 비슷했다 = 최소 두 장 연속
      if (still) {
        if (canAI && s.ready && !s.checkBusy && now - s.lastCheck >= 500) runCheck(f);
        if (st.target && st.target.locatable && !s.locBusy && now - s.lastLoc >= 900) runLocate(f);
      }
    }
  }, [st, sid, canAI]);  // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => () => { S.current.alive = false; }, []);

  const started = useRef(false);
  const onReady = async () => {
    if (started.current) return;                  // 사진 크기를 바꾸면 카메라가 다시 준비될 수 있다 → 루프는 하나만
    started.current = true;
    const sz = await pickPictureSize(cam.current);
    if (sz) setSize(sz);
    setMeter(L.initialMeter(st, "aim"));
    loop();
  };

  const claim = async () => {
    const s = S.current;
    if (claiming) return;
    event({ action: "lesson_claim", step_id: st.step_id });
    setClaiming(true); setMeter({ text: "AI가 확인하는 중", level: meter.level, tone: "live" });
    let f: Frame | null = null;
    try { f = await captureFrame(cam.current, { withSmall: false }); } catch { f = s.latest; }
    const img = (f && f.b64) || (s.latest && s.latest.b64) || null;
    if (!img || !canAI) { setClaiming(false); onClaimResult(L.claimOutcome(st, null), img); return; }
    let r: any = null, e: any = null;
    try {
      let body: any = { image_base64: img };
      if (st.check_input === "window") {                // 시간 상태 Step: 최근 몇 초를 묶어 보낸다
        const need = L.windowFrames(st); const t0 = Date.now();
        while (s.buffer.length < need && Date.now() - t0 < 8000) { const g = await captureFrame(cam.current, { withSmall: false }); if (g) s.buffer.push(g.b64); }
        body = { frames: s.buffer.slice() };
      }
      r = await api("POST", `/api/sessions/${sid}/check`, { ...body, meta: { step_id: st.step_id, check_mode: "LESSON_CLAIM", trigger_reason: "user_claim" } }, 20000);
    } catch (x) { e = x; }
    setClaiming(false);
    if (!s.alive) return;
    if (r && !r.confirmed) setMeter(L.meterFromResult(r));
    onClaimResult(L.claimOutcome(st, r, e), img);
  };

  const onLayout = (e: LayoutChangeEvent) => setLayout([e.nativeEvent.layout.width, e.nativeEvent.layout.height]);
  const shown: { text: string; level: number; tone: string; sub?: string } = perm && !perm.granted && !perm.canAskAgain ? L.initialMeter(st, "nocamera") : meter;
  const box = overlay ? coverRect(overlay, frameWH[0], frameWH[1], layout[0], layout[1]) : null;

  return (
    <View style={{ flex: 1, backgroundColor: "#000" }} onLayout={onLayout} testID="try-view">
      {perm?.granted ? (
        <CameraView ref={cam} style={StyleSheet.absoluteFill} facing="back" animateShutter={false} pictureSize={size} onCameraReady={onReady}
          onMountError={() => setMeter(L.initialMeter(st, "nocamera"))} />
      ) : (
        <View style={[StyleSheet.absoluteFill, { alignItems: "center", justifyContent: "center", padding: 32 }]}>
          <Text style={{ color: "#fff", fontFamily: F.bold, fontSize: 17, textAlign: "center", marginBottom: 8 }}>카메라 권한이 필요해요</Text>
          <Text style={{ color: "#ccc", fontFamily: F.regular, fontSize: 13, textAlign: "center", marginBottom: 16 }}>권한이 없어도 [다 했어요]로 직접 확인할 수 있어요.</Text>
          {perm && perm.canAskAgain ? <Btn title="카메라 권한 허용" onPress={requestPerm} /> : null}
        </View>
      )}
      {box ? (
        <View pointerEvents="none" testID="target-box" style={{ position: "absolute", left: box.left, top: box.top, width: box.width, height: box.height, borderWidth: 2.5, borderColor: C.lime, borderRadius: 16 }}>
          <View style={{ position: "absolute", top: -34, left: 0, backgroundColor: C.lime, borderRadius: 14, paddingHorizontal: 12, paddingVertical: 4 }}>
            <Text style={{ fontFamily: F.bold, fontSize: 13, color: C.dark }}>여기</Text>
          </View>
        </View>
      ) : null}
      <View style={{ paddingTop: ins.top, backgroundColor: "rgba(0,0,0,0.25)" }}>
        <LessonHead title="레슨 · 해보기" dark segs={segs} banner={banner} marked={marked} onMark={onMark} onQuit={onQuit} />
        <View style={styles.instrCard}>
          <Text style={[T.h2, { flex: 1 }]} testID="try-instr">{st.instruction}</Text>
          {st.reference_image_url ? <Thumb uri={st.reference_image_url} size={66} /> : null}
        </View>
      </View>
      <View style={{ flex: 1 }} />
      <View style={[styles.pill]} testID="status-pill">
        <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
          <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: busyDot || claiming ? C.limeText : shown.tone === "warn" ? C.danger : shown.tone === "live" ? C.olive : "#9AA0A6" }} />
          <Text style={{ color: "#fff", fontFamily: F.medium, fontSize: 14, flex: 1 }} testID="status-text">{busyDot && !claiming ? "AI가 확인하는 중" : shown.text}</Text>
        </View>
        <View style={{ flexDirection: "row", justifyContent: "space-between", marginTop: 6 }}>
          <Text style={{ color: "#fff", fontFamily: F.regular, fontSize: 13 }}>{shown.sub || "완료까지"}</Text>
          <Text style={{ color: "#fff", fontFamily: F.regular, fontSize: 13 }}>{Math.round(shown.level * 100)}%</Text>
        </View>
        <View style={{ marginTop: 6 }}><Bar value={shown.level} track="rgba(255,255,255,0.18)" fill={C.lime} height={4} /></View>
      </View>
      <View style={[styles.dock, { marginBottom: Math.max(ins.bottom, 10) }]}>
        <Pressable onPress={onBack} style={styles.dockSide} testID="try-back"><Text style={styles.dockIcon}>↻</Text><Text style={styles.dockText}>다시 보기</Text></Pressable>
        <Pressable onPress={claim} disabled={claiming} style={styles.doneBtn} testID="try-done" accessibilityLabel="다 했어요">
          {claiming ? <><Spinner color={C.lime} /><Text style={[styles.doneText, { marginTop: 4 }]}>확인 중</Text></> : <Text style={styles.doneText}>다 했어요</Text>}
        </Pressable>
        <Pressable onPress={onAsk} style={styles.dockSide} testID="try-ask"><Text style={styles.dockIcon}>⋯</Text><Text style={styles.dockText}>질문</Text></Pressable>
      </View>
    </View>
  );
}

function PassBody({ text, onNext }: { text: ReturnType<typeof L.passSheet>; onNext: () => void }) {
  const [p, setP] = useState(0);
  useEffect(() => {
    const t0 = Date.now();
    const iv = setInterval(() => { const v = (Date.now() - t0) / L.PASS_AUTO_MS; setP(Math.min(1, v)); if (v >= 1) { clearInterval(iv); onNext(); } }, 50);
    return () => clearInterval(iv);
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <View testID="pass-body">
      <View style={{ width: 48, height: 48, borderRadius: 24, backgroundColor: C.olive, alignItems: "center", justifyContent: "center", marginBottom: 14 }}>
        <Text style={{ color: "#fff", fontSize: 24, fontFamily: F.bold }}>✓</Text>
      </View>
      <Text style={[T.h2, { marginBottom: 8 }]} testID="pass-title">{text.title}</Text>
      <Chip label={text.badge} tone="soft" style={{ marginBottom: 12 }} />
      <Text style={[T.small, { color: C.ink, marginBottom: 10 }]}>{text.next}</Text>
      <Bar value={p} />
      <Btn title={text.button} onPress={onNext} style={{ marginTop: 16 }} testID="pass-next" />
    </View>
  );
}

const styles = StyleSheet.create({
  goal: { flexDirection: "row", gap: 14, alignItems: "center", backgroundColor: C.limeSoft, borderRadius: 14, padding: 12 },
  note: { backgroundColor: C.card, borderRadius: 12, padding: 12, gap: 2 },
  instrCard: { flexDirection: "row", alignItems: "center", gap: 12, backgroundColor: C.card, borderRadius: 14, padding: 16, marginHorizontal: 20, marginTop: 14, marginBottom: 10 },
  pill: { marginHorizontal: 20, marginBottom: 12, backgroundColor: C.camCard, borderRadius: 16, paddingHorizontal: 16, paddingVertical: 12 },
  dock: { marginHorizontal: 12, backgroundColor: C.camCard, borderRadius: 24, flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingHorizontal: 20, height: 110 },
  dockSide: { alignItems: "center", width: 70, gap: 6 },
  dockIcon: { color: "#fff", fontSize: 24 },
  dockText: { color: "#fff", fontFamily: F.regular, fontSize: 13 },
  doneBtn: { width: 104, height: 104, borderRadius: 52, backgroundColor: C.charcoal, borderWidth: 4, borderColor: "#E9F3C9", alignItems: "center", justifyContent: "center", marginTop: -26 },
  doneText: { color: C.limeText, fontFamily: F.bold, fontSize: 17 },
});
