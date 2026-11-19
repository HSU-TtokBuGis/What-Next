// 전수자: 하단 탭(내 작업 · 새 작업 · 도움 요청) + 작업 촬영 + 촬영 확인·등록(업로드) + AI 초안 검토
import React, { useEffect, useRef, useState } from "react";
import { Linking, Platform, Pressable, RefreshControl, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { CameraView, useCameraPermissions, useMicrophonePermissions } from "expo-camera";
import * as ImagePicker from "expo-image-picker";
import { File, UploadType } from "expo-file-system";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { api, getBase, userHeaders } from "../api";
import { lintLines, makeSkillId, mmss, reviewFooter, workChip, worksSummary } from "../logic/works";
import { PlainClip, Thumb } from "../media";
import { useNav } from "../nav";
import { C, F, T } from "../theme";
import { Bar, Btn, Card, Chip, Dialog, Empty, Foot, Header, Screen, Sheet, Spinner, StepBanner, StepNo, Tabs, Warn, useToast } from "../ui";
import { LogoRow, useLoad } from "./Performer";

/* ================= 하단 탭 ================= */
export default function ExpertHome() {
  const nav = useNav();
  const [tab, setTab] = useState<"works" | "new" | "help">(nav.route.params?.tab || "works");
  return (
    <Screen>
      <LogoRow />
      <View style={{ flex: 1 }}>{tab === "works" ? <WorksTab onNew={() => setTab("new")} /> : tab === "new" ? <NewTab /> : <HelpTab />}</View>
      <Tabs tabs={[{ key: "works", label: "내 작업" }, { key: "new", label: "새 작업" }, { key: "help", label: "도움 요청" }]} active={tab} onChange={setTab} />
    </Screen>
  );
}

function WorksTab({ onNew }: { onNew: () => void }) {
  const nav = useNav();
  const toast = useToast();
  const { data, err, loading, reload } = useLoad<any[]>(() => api("GET", "/api/v1/works"));
  const analyzing = (data || []).some(w => w.status === "analyzing");
  useEffect(() => { if (!analyzing) return; const iv = setInterval(reload, 3000); return () => clearInterval(iv); }, [analyzing, reload]);
  const items = (data || []).filter(w => !w.legacy);
  const open = async (w: any) => {
    if (w.status === "failed") {
      try { await api("POST", `/api/v1/works/${w.job_id}/retry`, {}); toast("다시 분석을 시작했어요"); reload(); } catch (e: any) { toast(e.message); }
    } else if (w.status === "analyzing") toast(w.stage_message || "분석 중이에요");
    else nav.push("DraftReview", { skillId: w.skill_id });
  };
  return (
    <View style={{ flex: 1 }}>
      <Text style={[T.h1, { paddingHorizontal: 20, marginTop: 14 }]}>내 작업</Text>
      {items.length ? <Text style={[T.small, { paddingHorizontal: 20, marginTop: 6 }]}>{worksSummary(items)}</Text> : null}
      {err ? <Warn text={err} style={{ margin: 20 }} /> : null}
      {!loading && !err && !items.length ? (
        <Empty title="아직 등록한 작업이 없어요" body={"새 작업을 시작해 작업을 등록하면\n이곳에서 확인할 수 있어요."} action={<Btn title="새 작업 시작" onPress={onNew} />} />
      ) : (
        <ScrollView contentContainerStyle={{ padding: 20, gap: 12 }} refreshControl={<RefreshControl refreshing={loading && !data} onRefresh={reload} />}>
          {items.map(w => {
            const c = workChip(w);
            return (
              <Card key={(w.job_id || "") + w.skill_id} onPress={() => open(w)} testID="work-card">
                <Text style={[T.title, { marginBottom: 10 }]}>{w.title}</Text>
                <View style={{ flexDirection: "row", alignItems: "center" }}>
                  <Chip label={c.label} tone={c.tone as any} style={{ minWidth: 90 }} />
                  <View style={{ flex: 1 }} />
                  <Text style={T.small}>{c.right}</Text>
                </View>
                {w.status === "analyzing" ? <View style={{ marginTop: 10 }}><Bar value={(w.progress || 0) / 100} /><Text style={[T.tiny, { marginTop: 6 }]}>{w.stage_message}</Text></View> : null}
                {w.status === "failed" && w.error ? <Text style={[T.tiny, { marginTop: 8, color: C.danger }]} numberOfLines={2}>{w.error}</Text> : null}
                {w.open_requests ? <Text style={[T.tiny, { marginTop: 8, color: C.oliveText }]}>받은 도움 요청 {w.open_requests}개</Text> : null}
              </Card>
            );
          })}
          {analyzing ? <Text style={[T.small, { textAlign: "center", marginTop: 20 }]}>작업 절차를 생성하고 있어요{"\n"}분석이 끝나면 검토 대기로 바뀌어요.</Text> : null}
        </ScrollView>
      )}
    </View>
  );
}

/* 새 작업: 작업 이름·대상 장비 → [촬영 시작] 또는 갤러리 영상 */
function NewTab() {
  const nav = useNav();
  const [title, setTitle] = useState("");
  const [equip, setEquip] = useState("");
  const [cam, reqCam] = useCameraPermissions();
  const [mic, reqMic] = useMicrophonePermissions();
  const [micSheet, setMicSheet] = useState(false);
  const [galleryDenied, setGalleryDenied] = useState(false);
  const [camDenied, setCamDenied] = useState(false);
  const ok = title.trim().length > 0 && equip.trim().length > 0;
  const meta = { title: title.trim(), equipment: equip.trim() };

  const record = async () => {
    const c = cam?.granted ? cam : await reqCam();
    if (!c.granted) { setCamDenied(true); return; }
    const m = mic?.granted ? mic : null;
    if (!m) { setMicSheet(true); return; }
    nav.push("Record", meta);
  };
  const gallery = async () => {
    const p = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!p.granted) { setGalleryDenied(true); return; }
    const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["videos"] });
    if (!r.canceled && r.assets?.[0]) nav.push("RecordReview", { ...meta, uri: r.assets[0].uri, duration: (r.assets[0].duration || 0) / 1000, mime: r.assets[0].mimeType, fromGallery: true });
  };

  if (camDenied) {
    return (
      <View style={{ flex: 1 }}>
        <View style={{ flex: 1, backgroundColor: C.charcoal, alignItems: "center", justifyContent: "center", padding: 24, marginTop: 10 }}>
          <View style={{ width: 34, height: 34, borderRadius: 17, borderWidth: 2, borderColor: C.danger, alignItems: "center", justifyContent: "center", marginBottom: 16 }}><Text style={{ color: C.danger, fontFamily: F.bold }}>!</Text></View>
          <Text style={{ color: "#fff", fontFamily: F.bold, fontSize: 17, marginBottom: 8 }}>촬영하려면 카메라와 마이크가 필요해요</Text>
          <Text style={{ color: "#A9AEA4", fontFamily: F.regular, fontSize: 13 }}>작업 모습과 음성 설명을 함께 기록하기 때문이에요.</Text>
        </View>
        <Foot>
          <Btn title="설정에서 권한 허용" onPress={() => Linking.openSettings().catch(() => {})} />
          <Btn kind="outline" title="갤러리 영상 올리기" onPress={() => { setCamDenied(false); gallery(); }} />
        </Foot>
      </View>
    );
  }
  return (
    <View style={{ flex: 1 }}>
      <ScrollView contentContainerStyle={{ padding: 20, gap: 8 }} keyboardShouldPersistTaps="handled">
        <Text style={[T.h1, { marginBottom: 20 }]}>새 작업</Text>
        <Text style={T.label}>작업 이름</Text>
        <TextInput value={title} onChangeText={setTitle} placeholder="예: 노즐 교체" placeholderTextColor={C.faint} style={styles.input} testID="new-title" />
        <Text style={[T.label, { marginTop: 14 }]}>대상 장비</Text>
        <TextInput value={equip} onChangeText={setEquip} placeholder="예: Ender-3 3D 프린터" placeholderTextColor={C.faint} style={styles.input} testID="new-equip" />
        <Text style={[T.tiny, { marginTop: 4 }]}>장비 이름은 수행자의 장비 선택 목록에 그대로 보여요.</Text>
        {galleryDenied ? (
          <Card style={{ marginTop: 24 }}>
            <Warn text="갤러리 접근 권한이 꺼져 있어요" />
            <Text style={[T.small, { marginTop: 6 }]}>설정에서 권한을 허용하거나{"\n"}카메라로 직접 촬영하세요.</Text>
          </Card>
        ) : (
          <Card style={{ marginTop: 24, backgroundColor: C.limeSoft, borderColor: C.limeSoft }}>
            <Text style={[T.small, { color: C.ink }]}>작업 과정을 처음부터 끝까지 한 번 촬영하고, 하면서 말로 설명해 주세요.{"\n"}AI가 영상과 음성으로 단계 초안을 만들어요.</Text>
          </Card>
        )}
      </ScrollView>
      <Foot>
        <View style={styles.segment}>
          <Pressable style={[styles.segBtn, { backgroundColor: C.card }]} onPress={galleryDenied ? () => Linking.openSettings().catch(() => {}) : gallery} disabled={!ok} testID="new-gallery">
            <Text style={{ fontFamily: F.medium, color: ok ? C.ink : C.disabledText }}>{galleryDenied ? "설정 열기" : "갤러리 영상"}</Text>
          </Pressable>
          <Pressable style={styles.segBtn} onPress={record} disabled={!ok} testID="new-record">
            <Text style={{ fontFamily: F.medium, color: ok ? C.limeText : C.disabledText }}>촬영 시작</Text>
          </Pressable>
        </View>
      </Foot>
      <Sheet visible={micSheet} onClose={() => setMicSheet(false)}>
        <Warn text="마이크 사용 안내" />
        <Text style={[T.body, { marginTop: 10 }]}>작업 과정을 음성으로 설명하면{"\n"}AI가 단계별 작업을 만드는 데 활용해요.</Text>
        <Text style={[T.body, { marginTop: 10, marginBottom: 16 }]}>거부하면 갤러리 영상만 등록할 수 있어요.</Text>
        <Btn title="마이크 권한 허용" onPress={async () => { const m = await reqMic(); setMicSheet(false); if (m.granted) nav.push("Record", meta); else setCamDenied(true); }} />
        <Btn kind="outline" title="나중에" style={{ marginTop: 10 }} onPress={() => setMicSheet(false)} />
      </Sheet>
    </View>
  );
}

/* 작업 촬영 */
export function Record() {
  const nav = useNav();
  const cam = useRef<CameraView>(null);
  const [rec, setRec] = useState(false);
  const [sec, setSec] = useState(0);
  const [ready, setReady] = useState(false);
  const t0 = useRef(0);
  const ins = useSafeAreaInsets();
  useEffect(() => { if (!rec) return; const iv = setInterval(() => setSec((Date.now() - t0.current) / 1000), 250); return () => clearInterval(iv); }, [rec]);
  const start = async () => {
    if (!cam.current) return;
    setRec(true); t0.current = Date.now(); setSec(0);
    try {
      const r = await cam.current.recordAsync({ maxDuration: 600 });
      const dur = (Date.now() - t0.current) / 1000;
      setRec(false);
      if (r?.uri) nav.replace("RecordReview", { ...nav.route.params, uri: r.uri, duration: dur });
    } catch { setRec(false); }
  };
  const stop = () => { try { cam.current?.stopRecording(); } catch { /* 이미 멈춤 */ } };
  return (
    <View style={{ flex: 1, backgroundColor: C.dark }}>
      <CameraView ref={cam} style={StyleSheet.absoluteFill} facing="back" mode="video" videoQuality="720p" onCameraReady={() => setReady(true)} />
      <View style={{ paddingTop: ins.top, backgroundColor: C.bg }}><Header title="작업 촬영" onBack={() => { if (rec) stop(); else nav.pop(); }} /></View>
      <View style={{ flex: 1, margin: 24 }} pointerEvents="none">
        {rec ? <Chip label={`REC ${mmss(sec)}`} tone="lime" style={{ marginBottom: 10 }} /> : null}
        <View style={{ flex: 1 }}>
          {[0, 1, 2, 3].map(i => <View key={i} style={[styles.bracket, i === 0 && { top: 0, left: 0, borderTopWidth: 2, borderLeftWidth: 2 }, i === 1 && { top: 0, right: 0, borderTopWidth: 2, borderRightWidth: 2 }, i === 2 && { bottom: 0, left: 0, borderBottomWidth: 2, borderLeftWidth: 2 }, i === 3 && { bottom: 0, right: 0, borderBottomWidth: 2, borderRightWidth: 2 }]} />)}
        </View>
      </View>
      <View style={{ alignItems: "center", paddingBottom: Math.max(ins.bottom, 16) + 8, gap: 10 }}>
        <Text style={{ color: C.limeText, fontFamily: F.regular, fontSize: 13 }}>{rec ? "마이크 켜짐 · 작업 과정 녹화 중" : "작업 전 장비 전체를 먼저 비추고 시작해 주세요"}</Text>
        <Pressable onPress={rec ? stop : start} disabled={!ready} style={styles.recOuter} testID="record-toggle">
          <View style={[styles.recInner, rec && { borderRadius: 8, width: 34, height: 34 }]} />
        </Pressable>
        <Text style={{ color: "#fff", fontFamily: F.regular, fontSize: 13 }}>{rec ? "녹화 종료" : "녹화 시작"}</Text>
      </View>
    </View>
  );
}

/* 촬영 확인·등록 → 업로드 → AI 분석 시작 */
export function RecordReview() {
  const nav = useNav();
  const toast = useToast();
  const { uri, duration, title, equipment, mime, fromGallery } = nav.route.params;
  const [pct, setPct] = useState<number | null>(null);
  const [fail, setFail] = useState<string | null>(null);
  const [leave, setLeave] = useState(false);
  useEffect(() => { nav.setBackHandler(() => { setLeave(true); return true; }); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const skillId = useRef(makeSkillId()).current;

  const upload = async () => {
    setFail(null); setPct(0);
    const qs = `skill_id=${skillId}&title=${encodeURIComponent(title)}&equipment=${encodeURIComponent(equipment)}`;
    const url = `${getBase()}/api/expert/videos?${qs}`;
    const ctype = mime || (String(uri).toLowerCase().endsWith(".mov") ? "video/quicktime" : "video/mp4");
    try {
      let status = 0, body = "";
      if (Platform.OS === "web") {
        const blob = await (await fetch(uri)).blob();
        ({ status, body } = await new Promise<{ status: number; body: string }>((res, rej) => {
          const x = new XMLHttpRequest(); x.open("POST", url);
          x.setRequestHeader("Content-Type", blob.type || ctype);
          Object.entries(userHeaders()).forEach(([k, v]) => x.setRequestHeader(k, v as string));
          x.upload.onprogress = e => e.lengthComputable && setPct(Math.round((e.loaded / e.total) * 100));
          x.onload = () => res({ status: x.status, body: x.responseText }); x.onerror = () => rej(new Error("네트워크 연결 없음"));
          x.send(blob);
        }));
      } else {
        const task = new File(uri).createUploadTask(url, { httpMethod: "POST", uploadType: UploadType.BINARY_CONTENT, headers: { "Content-Type": ctype, ...userHeaders() } as Record<string, string>,
          onProgress: ({ bytesSent, totalBytes }) => totalBytes && setPct(Math.round((bytesSent / totalBytes) * 100)) });
        const r: any = await task.uploadAsync();
        status = r?.status || 0; body = r?.body || "";
      }
      if (status < 200 || status >= 300) { let m = `오류 ${status}`; try { m = JSON.parse(body).error || m; } catch { /* 본문 */ } throw new Error(m); }
      setPct(100);
      toast("등록했어요 · AI 분석을 시작했어요");
      nav.reset("ExpertHome", { tab: "works" });
    } catch (e: any) { setFail(e.message || "업로드 실패"); }
  };

  const uploading = pct != null && !fail;
  return (
    <Screen>
      <Header title="촬영 확인·등록" onBack={() => setLeave(true)} />
      <ScrollView contentContainerStyle={{ padding: 20, gap: 8 }}>
        <View>
          <PlainClip uri={uri} height={230} autoPlay={false} />
          {duration ? <Chip label={mmss(duration)} style={{ position: "absolute", right: 12, bottom: 12 }} /> : null}
        </View>
        <Text style={[T.label, { marginTop: 16 }]}>작업 이름</Text>
        <Text style={T.title}>{title}</Text>
        <Text style={[T.label, { marginTop: 14 }]}>대상 장비</Text>
        <Text style={T.title}>{equipment}</Text>
        <Card style={{ marginTop: 16 }}>
          {fail ? (
            <>
              <Text style={[T.small, { color: C.oliveText }]}>업로드 일시 중단 · {pct || 0}%</Text>
              <View style={{ marginVertical: 8 }}><Bar value={(pct || 0) / 100} /></View>
              <Text style={T.tiny}>{fail} · 영상은 기기에 보관 중</Text>
            </>
          ) : uploading ? (
            <>
              <Text style={[T.small, { color: C.oliveText }]} testID="upload-pct">영상 업로드 중 · {pct}%</Text>
              <View style={{ marginVertical: 8 }}><Bar value={(pct || 0) / 100} /></View>
              <Text style={T.tiny}>업로드가 끝나면 AI 분석이 시작돼요.{"\n"}분석을 통해 작업 절차를 만들어요.</Text>
            </>
          ) : <Text style={[T.small, { textAlign: "center", color: C.oliveText }]}>2분 영상 기준 분석에 최대 5분이 걸릴 수 있어요.</Text>}
        </Card>
      </ScrollView>
      <Foot>
        <Btn title={fail ? "다시 업로드" : uploading ? `업로드 중 · ${pct}%` : "등록하고 AI 분석 시작"} disabled={uploading} onPress={upload} testID="upload" />
        <Btn kind="outline" title={fromGallery ? "다른 영상 고르기" : "다시 촬영"} disabled={uploading} onPress={() => (fromGallery ? nav.pop() : nav.replace("Record", { title, equipment }))} />
      </Foot>
      <Dialog visible={leave} title="등록하지 않은 영상" body={"나가면 촬영한 영상이 삭제돼요.\n삭제 후에는 복구할 수 없어요."} cancel="삭제하고 나가기" confirm="취소"
        onCancel={() => { setLeave(false); nav.pop(); }} onConfirm={() => setLeave(false)} />
    </Screen>
  );
}

/* AI 초안 검토 */
export function DraftReview() {
  const nav = useNav();
  const toast = useToast();
  const { skillId } = nav.route.params;
  const { data: rv, err, reload } = useLoad<any>(() => api("GET", `/api/expert/skills/${skillId}/review`), [skillId]);
  const [edit, setEdit] = useState<any>(null);
  const [approving, setApproving] = useState(false);
  const [apprErr, setApprErr] = useState<string | null>(null);
  if (err) return <Screen><Header title="AI 초안 검토" onBack={nav.pop} /><Empty title="초안을 불러오지 못했어요" body={err} action={<Btn title="다시 시도" onPress={reload} />} /></Screen>;
  if (!rv) return <Screen><Header title="AI 초안 검토" onBack={nav.pop} /><View style={{ flex: 1, justifyContent: "center" }}><Spinner size="large" /></View></Screen>;
  const approved = rv.status === "approved";
  const foot = reviewFooter(rv.steps);
  const approve = async () => {
    if (foot.needsFix) { setEdit(rv.steps.find((s: any) => (s.lint || []).length)); return; }
    setApproving(true); setApprErr(null);
    try { await api("POST", `/api/expert/skills/${skillId}/approve`, { criteria_confirmed: true }, 120000); toast("승인했어요 · 수행자가 바로 배울 수 있어요"); nav.pop(); }
    catch (e: any) { setApprErr(e.message); } finally { setApproving(false); }
  };
  return (
    <Screen>
      <Header title={approved ? "작업 단계" : "AI 초안 검토"} onBack={nav.pop} />
      <StepBanner text={`${rv.title}${rv.equipment ? " · " + rv.equipment : ""}`} />
      <ScrollView contentContainerStyle={{ padding: 20, gap: 12 }}>
        <Text style={[T.h1, { marginBottom: 4 }]}>AI가 정리한 작업 단계</Text>
        {approved ? <Chip label="승인됨" tone="olive" /> : null}
        {rv.steps.map((s: any, i: number) => {
          const lint = lintLines(s);
          return (
            <Card key={s.step_id} testID="review-step">
              <View style={{ flexDirection: "row", gap: 10, alignItems: "center", marginBottom: 10 }}>
                <StepNo n={i + 1} /><Text style={[T.title, { flex: 1 }]}>{s.instruction}</Text>
              </View>
              {(s.complete || []).length ? (<><Text style={[T.tiny, { marginBottom: 2 }]}>완료 기준</Text><Text style={T.body}>{s.complete.join(" / ")}</Text></>) : null}
              {lint.length ? (
                <View style={{ backgroundColor: "#F7F6EC", borderRadius: 10, padding: 12, marginTop: 10, gap: 6 }} testID="review-lint">
                  {lint.map((l, k) => <Warn key={k} text={l} />)}
                </View>
              ) : null}
              {(s.mistakes || []).map((m: any, k: number) => <Text key={k} style={[T.small, { color: C.oliveText, marginTop: 6 }]}>주의  {m.description}</Text>)}
              {s.tip ? <Text style={[T.small, { color: C.oliveText, marginTop: 4 }]}>TIP  {s.tip}</Text> : null}
              {!approved ? <Pressable onPress={() => setEdit(s)} style={{ alignSelf: "flex-end", marginTop: 6 }} hitSlop={8} testID="review-edit"><Text style={T.tiny}>수정 ›</Text></Pressable> : null}
            </Card>
          );
        })}
      </ScrollView>
      {!approved ? (
        <Foot>
          <Text style={[T.small, foot.needsFix && { color: C.danger }]} testID="review-foot">{foot.text}</Text>
          {apprErr ? <Warn text={apprErr} /> : null}
          <Btn title={foot.needsFix ? "완료 기준 수정하기" : "승인하기"} loading={approving} onPress={approve} testID="review-approve" />
        </Foot>
      ) : null}
      <EditSheet key={edit ? edit.step_id : "none"} step={edit} skillId={skillId} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); reload(); toast("✓ 수정 내용을 임시 저장했어요."); }} />
    </Screen>
  );
}

function EditSheet({ step, skillId, onClose, onSaved }: { step: any; skillId: string; onClose: () => void; onSaved: () => void }) {
  const [instr, setInstr] = useState<string>(step?.instruction || "");
  const [crit, setCrit] = useState<string>((step?.complete || []).join("\n"));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const save = async () => {
    if (!instr.trim()) { setErr("단계 설명을 입력해 주세요"); return; }
    setBusy(true);
    try {
      await api("POST", `/api/expert/skills/${skillId}/edits`, { steps: { [step.step_id]: { instruction: instr.trim(), complete: crit.split("\n").map(x => x.trim()).filter(Boolean) } } });
      onSaved();
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <Sheet visible={!!step} onClose={onClose} testID="edit-sheet">
      {step ? (
        <ScrollView keyboardShouldPersistTaps="handled">
          <Text style={[T.h2, { marginBottom: 12 }]}>단계 수정</Text>
          <View style={{ flexDirection: "row", gap: 12, marginBottom: 12 }}>
            <Thumb uri={`/api/expert/skills/${skillId}/steps/${step.step_id}/reference.jpg`} size={84} radius={10} />
            <Text style={[T.small, { flex: 1 }]}>AI가 고른 완료 장면이에요.{"\n"}완료 기준은 이 장면에서 <Text style={{ fontFamily: F.bold }}>바뀐 것 하나</Text>만 적어 주세요. {"'화면 왼쪽'"} 같은 촬영 방향 대신 부품 기준으로 적어요.</Text>
          </View>
          <Text style={T.label}>단계 설명</Text>
          <TextInput value={instr} onChangeText={setInstr} style={styles.input} testID="edit-instr" />
          {err && !instr.trim() ? <Warn text="단계 설명을 입력해 주세요" style={{ marginTop: 6 }} /> : null}
          <Text style={[T.label, { marginTop: 12 }]}>완료 기준 (한 줄에 하나)</Text>
          <TextInput value={crit} onChangeText={setCrit} multiline style={[styles.input, { height: 90, textAlignVertical: "top", paddingTop: 10 }]} testID="edit-crit" />
          {(step.lint || []).length ? <View style={{ marginTop: 8, gap: 4 }}>{lintLines(step).map((l, k) => <Warn key={k} text={l} />)}</View> : null}
          {err && instr.trim() ? <Warn text={err} style={{ marginTop: 8 }} /> : null}
          <Btn title="저장" loading={busy} onPress={save} style={{ marginTop: 16 }} testID="edit-save" />
        </ScrollView>
      ) : null}
    </Sheet>
  );
}

/* 받은 도움 요청 → 답변 (답변은 QnA로 쌓여 다음 질문부터 즉답) */
function HelpTab() {
  const toast = useToast();
  const { data, err, loading, reload } = useLoad<any[]>(() => api("GET", "/api/expert/requests"));
  const skills = useLoad<any[]>(() => api("GET", "/api/expert/skills"));
  const titleOf = (sid: string) => (skills.data || []).find(s => s.skill_id === sid)?.title || sid;
  const [cur, setCur] = useState<any>(null);
  const [ans, setAns] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { const iv = setInterval(reload, 8000); return () => clearInterval(iv); }, [reload]);
  const send = async () => {
    if (!ans.trim()) return;
    setBusy(true);
    try { await api("POST", `/api/expert/requests/${cur.request_id}/answer`, { skill_id: cur.skill_id, answer: ans.trim() }); toast("답변을 보냈어요 · 같은 질문은 이제 바로 답해요"); setCur(null); setAns(""); reload(); }
    catch (e: any) { toast(e.message); } finally { setBusy(false); }
  };
  return (
    <View style={{ flex: 1 }}>
      <Text style={[T.h1, { paddingHorizontal: 20, marginTop: 14 }]}>받은 도움 요청</Text>
      {err ? <Warn text={err} style={{ margin: 20 }} /> : null}
      {!loading && !err && !(data || []).length ? (
        <Empty title="아직 들어온 도움 요청이 없어요" body={"수행자가 도움을 요청하면\n도착한 요청을 이곳에서 확인할 수 있어요."} />
      ) : (
        <ScrollView contentContainerStyle={{ padding: 20, gap: 10 }} refreshControl={<RefreshControl refreshing={false} onRefresh={reload} />}>
          {(data || []).map(r => (
            <Card key={r.request_id} onPress={() => { setCur(r); setAns(""); }} testID="help-request">
              <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                <Text style={T.label}>{titleOf(r.skill_id)} · {r.step_id}</Text>
                {r.asked_count > 1 ? <Chip label={`${r.asked_count}명이 물어봄`} /> : null}
              </View>
              <Text style={[T.title, { marginTop: 6 }]}>{r.question}</Text>
              <Text style={[T.tiny, { marginTop: 8, color: C.oliveText }]}>답변하기 ›</Text>
            </Card>
          ))}
        </ScrollView>
      )}
      <Sheet visible={!!cur} onClose={() => setCur(null)} testID="answer-sheet">
        {cur ? (
          <View>
            <Text style={[T.label, { marginBottom: 4 }]}>{titleOf(cur.skill_id)} · {cur.step_id}</Text>
            <Text style={[T.h2, { marginBottom: 12 }]}>{cur.question}</Text>
            <TextInput value={ans} onChangeText={setAns} multiline placeholder="답변을 입력해 주세요" placeholderTextColor={C.faint}
              style={[styles.input, { height: 110, textAlignVertical: "top", paddingTop: 10 }]} testID="answer-input" />
            <Text style={[T.tiny, { marginTop: 6 }]}>답변은 이 작업의 Q&A로 저장돼 다음 수행자 질문에 바로 쓰여요.</Text>
            <Btn title="답변 보내기" loading={busy} disabled={!ans.trim()} onPress={send} style={{ marginTop: 14 }} testID="answer-send" />
          </View>
        ) : null}
      </Sheet>
    </View>
  );
}

const styles = StyleSheet.create({
  input: { height: 50, borderWidth: 1, borderColor: C.line, borderRadius: 12, paddingHorizontal: 14, backgroundColor: C.card, fontFamily: F.regular, fontSize: 15, color: C.ink },
  segment: { flexDirection: "row", backgroundColor: C.charcoal, borderRadius: 30, padding: 4 },
  segBtn: { flex: 1, height: 48, borderRadius: 26, alignItems: "center", justifyContent: "center" },
  bracket: { position: "absolute", width: 26, height: 26, borderColor: C.lime },
  recOuter: { width: 76, height: 76, borderRadius: 38, backgroundColor: "#fff", alignItems: "center", justifyContent: "center" },
  recInner: { width: 52, height: 52, borderRadius: 26, backgroundColor: C.danger },
});
