// 레슨 중 질문 시트 (Figma: 전수자 영상 / 전수자 답변 / 설명서 / 전수자에게 전달됨) + 기존 AI 질문·답변의 [저장하기] [도움 요청]
import React, { useEffect, useRef, useState } from "react";
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import * as Speech from "expo-speech";
import { api } from "../api";
import * as L from "../logic/lesson";
import { PlainClip } from "../media";
import { C, F, T } from "../theme";
import { Btn, Chip, Sheet, Spinner, useToast } from "../ui";

type Item = { q: string; r?: any; err?: string; clipOpen?: boolean; saved?: boolean; escalated?: boolean; expert?: boolean };

export function QaSheet({ visible, onClose, sid, view, skillId, tts }: { visible: boolean; onClose: () => void; sid: string; view: any; skillId: string; tts: boolean }) {
  const toast = useToast();
  const [items, setItems] = useState<Item[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const seen = useRef(new Set<string>());
  const waiting = items.some(i => i.r && i.r.status === "NEEDS_EXPERT") || items.some(i => i.escalated);
  const scroll = useRef<any>(null);

  // 전수자 답변 알림 (지금은 주기 확인 — 푸시는 백엔드 확장 B4)
  useEffect(() => {
    if (!waiting || !sid) return;
    const iv = setInterval(async () => {
      try {
        const r = await api("GET", `/api/sessions/${sid}/answers`);
        for (const a of r.answers || []) {
          if (seen.current.has(a.request_id)) continue;
          seen.current.add(a.request_id);
          toast("전수자가 답했어요: " + a.answer, 5000);
          setItems(xs => [...xs, { q: a.question, r: { status: "ANSWERED", source: "expert_qna", answer: a.answer, question: a.question, skill_id: skillId, step_id: a.step_id }, expert: true }]);
          if (tts) Speech.speak(a.answer, { language: "ko-KR" });
        }
      } catch { /* 다음에 */ }
    }, 4000);
    return () => clearInterval(iv);
  }, [waiting, sid, skillId, tts, toast]);

  const ask = async (q: string) => {
    q = q.trim(); if (!q || busy) return;
    setText(""); setBusy(true);
    setItems(xs => [...xs, { q }]);
    try {
      const r = await api("POST", `/api/sessions/${sid}/ask`, { question: q }, 45000);
      setItems(xs => xs.map((x, i) => (i === xs.length - 1 ? { ...x, r } : x)));
      if (tts && r.answer) Speech.speak(r.answer, { language: "ko-KR" });
    } catch (e: any) {
      setItems(xs => xs.map((x, i) => (i === xs.length - 1 ? { ...x, err: "지금은 답할 수 없어요: " + e.message } : x)));
    } finally { setBusy(false); setTimeout(() => scroll.current?.scrollToEnd({ animated: true }), 100); }
  };

  const save = async (idx: number) => {
    const it = items[idx]; if (!it.r) return;
    try {
      await api("POST", "/api/v1/me/saved-answers", { skill_id: skillId, step_id: it.r.step_id, skill_title: view.skill_title, question: it.q, answer: it.r.answer,
        source: it.r.source, clip_url: L.answerClip(it.r)?.url || null });
      setItems(xs => xs.map((x, i) => (i === idx ? { ...x, saved: true } : x)));
      toast("보관함에 저장했어요");
    } catch (e: any) { toast(e.message); }
  };
  const escalate = async (idx: number) => {
    const it = items[idx];
    try {
      const r = await api("POST", `/api/sessions/${sid}/escalate`, { question: it.q });
      setItems(xs => xs.map((x, i) => (i === idx ? { ...x, escalated: true } : x)).concat([{ q: it.q, r }]));
      toast("전수자에게 도움을 요청했어요");
    } catch (e: any) { toast(e.message); }
  };

  return (
    <Sheet visible={visible} onClose={onClose} testID="qa-sheet">
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <View style={{ flexDirection: "row", alignItems: "center", marginBottom: 12 }}>
          <Text style={[T.h2, { flex: 1 }]}>AI에게 질문</Text>
          <Pressable onPress={onClose} hitSlop={12} testID="qa-close"><Text style={{ fontSize: 22, color: C.ink }}>✕</Text></Pressable>
        </View>
        <ScrollView ref={scroll} style={{ maxHeight: 440 }} keyboardShouldPersistTaps="handled">
          <View style={{ gap: 8, marginBottom: 14 }}>
            {L.SUGGESTED_QUESTIONS.map(q => (
              <Pressable key={q} onPress={() => ask(q)} style={{ backgroundColor: C.limeSoft, borderRadius: 14, paddingVertical: 7, alignItems: "center" }} testID="qa-suggest">
                <Text style={{ fontFamily: F.medium, fontSize: 14, color: C.ink }}>{q}</Text>
              </Pressable>
            ))}
          </View>
          {items.map((it, idx) => {
            const chip = L.sourceChip(it.r);
            const clip = L.answerClip(it.r);
            return (
              <View key={idx} style={{ backgroundColor: "#F6F8EE", borderRadius: 14, padding: 14, marginBottom: 12 }} testID="qa-answer">
                {!it.r && !it.err ? (
                  <View>
                    <View style={{ flexDirection: "row", gap: 8, alignItems: "center", marginBottom: 6 }}><Spinner /><Text style={T.title}>AI 답변 생성 중..</Text></View>
                    <Text style={T.small}>승인된 작업 설명에서 근거를 찾고 있어요.</Text>
                    <Text style={[T.small, { marginTop: 8 }]}>질문: {it.q}</Text>
                  </View>
                ) : it.err ? (
                  <Text style={[T.small, { color: C.danger }]}>{it.err}</Text>
                ) : (
                  <View>
                    {chip ? <Chip label={it.expert ? "전수자 답변" : chip.label} tone={chip.tone === "wait" ? "wait" : "soft"} style={{ marginBottom: 10, paddingHorizontal: 18 }} /> : null}
                    <Text style={T.body} testID="qa-answer-text">{it.r.answer}</Text>
                    {it.r.related && it.r.status === "NEEDS_EXPERT" ? <Text style={[T.small, { marginTop: 6 }]}>참고 (확실하지 않음): {it.r.related.text}</Text> : null}
                    {it.r.reference_info ? <Text style={[T.small, { marginTop: 6 }]}>참고 · {it.r.reference_info.label}: {it.r.reference_info.text}</Text> : null}
                    <Text style={[T.small, { marginTop: 10 }]}>질문: {it.q}</Text>
                    {it.r.status === "NEEDS_EXPERT" ? <Text style={[T.small, { marginTop: 4 }]}>답변을 기다리는 동안 시연을 다시 봐요.</Text> : null}
                    {clip ? (it.clipOpen ? <View style={{ marginTop: 10 }}><PlainClip uri={clip.url} /></View>
                      : <Btn kind="outline" title={clip.label} style={{ marginTop: 12 }} onPress={() => setItems(xs => xs.map((x, i) => (i === idx ? { ...x, clipOpen: true } : x)))} testID="qa-clip" />) : null}
                    {it.r.status === "ANSWERED" && !it.expert ? (
                      <View style={{ flexDirection: "row", gap: 10, marginTop: 12 }}>
                        <Btn small kind="outline" title={it.saved ? "저장됨" : "저장하기"} disabled={it.saved} style={{ flex: 1 }} onPress={() => save(idx)} testID="qa-save" />
                        <Btn small kind="outline" title={it.escalated ? "요청함" : "도움 요청"} disabled={it.escalated} style={{ flex: 1 }} onPress={() => escalate(idx)} testID="qa-escalate" />
                      </View>
                    ) : null}
                  </View>
                )}
              </View>
            );
          })}
        </ScrollView>
        <View style={{ flexDirection: "row", gap: 10, alignItems: "center", marginTop: 4 }}>
          <TextInput value={text} onChangeText={setText} placeholder="질문을 입력해 주세요" placeholderTextColor={C.faint} onSubmitEditing={() => ask(text)} returnKeyType="send"
            style={{ flex: 1, height: 48, borderWidth: 1, borderColor: C.line, borderRadius: 12, paddingHorizontal: 14, fontFamily: F.regular, fontSize: 15, color: C.ink, backgroundColor: C.card }} testID="qa-input" />
          <Btn title="보내기" small onPress={() => ask(text)} disabled={!text.trim() || busy} style={{ minHeight: 48, borderRadius: 24 }} testID="qa-send" />
        </View>
        <Text style={[T.tiny, { marginTop: 10 }]}>현재 단계는 유지돼요. 닫으면 레슨으로 돌아가요.</Text>
      </KeyboardAvoidingView>
    </Sheet>
  );
}
