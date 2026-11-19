// 레슨 화면 규칙 (DOM·React 없음 — node --test로 검증, 웹 learn.html과 같은 규칙).
// 판정은 서버가 한다: 통과 = step_check_result.confirmed, 안내 = hint, 직접 확인 Step 의견 = assist.
// 이 파일은 서버 값 → 화면 표시(문구·막대·시트 종류)만 정한다. (backend_contract.md §2 '레슨 모드')

/** AI가 판정할 수 있는 Step인가 (자동 확인·[다 했어요] 판정) */
export const checkable = st => !!(st && st.visual_check && st.visual_check.available);
/** 직접 확인 Step이지만 AI 참고 의견을 받을 수 있는가 (E32) */
export const assistable = st => !!st && !checkable(st) && st.capability === "ASSISTED_MANUAL" && !!st.reference_image_url;
/** [해볼게요] 직후 작업 전 화면을 등록할 Step */
export const needsBaseline = st => (checkable(st) && st.capability === "AI_ASSIST") || assistable(st);

/** 시간 상태 Step에서 보낼 프레임 수 (4~40, 초당 4장) */
export const windowFrames = st => Math.min(40, Math.max(4, Math.round(((st && st.window && st.window.seconds) || 3) * 4)));

/**
 * 판정 결과 → 상태 알약 (Figma: 점 + 한 줄 + '완료까지' 막대)
 * tone: idle(회색 점) | live(라임 점) | warn(빨강 점)
 * @returns {{text:string, level:number, tone:string, sub?:string}}
 */
export function meterFromResult(r) {
  const ev = (r && r.evidence) || {}, rule = ev.rule || "", sc = ev.selfcal || {};
  if (r && r.assist) {
    return r.assist.similar
      ? { text: "AI가 보기에 완료 장면과 비슷해요", sub: "맞으면 [다 했어요]", level: 0.85, tone: "live" }
      : { text: "AI가 완료 장면과 비교하는 중", level: sc.rule === "selfcal_no_change" ? 0.1 : 0.4, tone: "live" };
  }
  if (rule === "no_target" || rule === "target_outside_zone") return { text: "대상이 화면 안에 보이게 해 주세요", level: 0.1, tone: "warn" };
  if (r && r.status === "COMPLETE") return { text: "거의 됐어요! 그대로 잠깐만요", level: 0.9, tone: "live" };
  if (rule.startsWith("complete_low")) return { text: "거의 됐어요", level: 0.7, tone: "live" };
  if (ev.choice === "in_progress") return { text: "진행 중이에요", level: 0.45, tone: "live" };
  if (sc.rule === "selfcal_no_change") return { text: "아직 시작 전이에요 · 시연대로 해 보세요", level: 0.12, tone: "idle" };
  return { text: "AI가 지켜보고 있어요", level: 0.25, tone: "live" };
}

/** 해보기 화면 첫 상태 (판정 전) */
export function initialMeter(st, phase) {
  if (phase === "camera") return { text: "카메라 준비 중", level: 0, tone: "idle" };
  if (phase === "nocamera") return { text: "카메라를 켤 수 없어요 · [다 했어요]로 직접 확인", level: 0, tone: "warn" };
  if (phase === "aim") return { text: "작업할 곳이 화면에 보이게 해 주세요", level: 0, tone: "idle" };
  if (checkable(st)) return { text: "AI가 지켜보고 있어요", level: 0.25, tone: "live" };
  if (assistable(st)) return { text: "AI가 완료 장면과 비교해 볼게요", level: 0.25, tone: "live" };
  return { text: "끝나면 [다 했어요]를 눌러 주세요", level: 0, tone: "idle" };
}

/** "여기"를 연속으로 못 찾았을 때의 시야 안내 (E32: 4번) */
export const LOC_MISS_WARN = 4;

/**
 * 판정 응답이 통과인가. 서버가 confirmed를 주면 그것만 쓴다 (모바일·웹 같은 규칙).
 * 예전 서버(confirmed 없음): 자동 확인은 연속 COMPLETE 2회, [다 했어요]는 COMPLETE.
 */
export function isConfirmed(r, { claim, consec }) {
  if (!r) return false;
  if (r.confirmed !== undefined) return r.confirmed === true;
  return claim ? r.status === "COMPLETE" : consec >= 2;
}

/**
 * [다 했어요] 결과 → 시트 종류 (Figma '결과 · 다시 확인 바텀시트' 3종)
 * @returns {{kind:'pass'}|{kind:'retry'|'self', variant:'unconfirmed'|'nochange'|'direct', title, message, selfLabel, aiSimilar?:boolean}}
 */
export function claimOutcome(st, r, err) {
  if (r && isConfirmed(r, { claim: true, consec: 0 })) return { kind: "pass" };
  if (err) return { kind: "retry", variant: "unconfirmed", title: "AI가 아직 확인하지 못했어요",
    message: "확인 중 문제가 생겼어요. 두 화면을 비교해 주세요.", selfLabel: "맞게 했어요 (직접 확인)" };
  if (!r || r.status === "MANUAL") {                 // 직접 확인 Step (판정 안 함, 또는 AI 참고 의견만)
    const crit = (st && (st.completion_criteria || [])[0]) || "직접 비교해 확인해 주세요.";
    if (r && r.hint) return { kind: "self", variant: "nochange", title: "아직 바뀐 게 없어 보여요", message: r.hint.message, selfLabel: "네, 같아요" };
    return { kind: "self", variant: "direct", title: "전수자 완료 장면과 같나요?", message: crit, selfLabel: "네, 같아요",
      aiSimilar: !!(r && r.assist && r.assist.similar) };
  }
  if (r && r.hint) {
    return { kind: "retry", variant: "nochange", title: "AI가 아직 확인하지 못했어요", message: r.hint.message, selfLabel: "맞게 했어요 (직접 확인)" };
  }
  return { kind: "retry", variant: "unconfirmed", title: "AI가 아직 확인하지 못했어요",
    message: "완료 장면과 다른 부분이 있어요.\n두 화면을 비교해 주세요.", selfLabel: "맞게 했어요 (직접 확인)" };
}

/** 통과 시트 문구 (Figma '결과 · 통과 바텀시트' AI / 직접 / 마지막) */
export function passSheet(view, kind, nextStepTitle) {
  const last = !!view.is_last;
  return {
    title: last ? "마지막 단계도 해냈어요!" : "좋아요! 정확하게 했어요",
    badge: kind === "ai" ? "✓ AI가 확인했어요" : "✓ 직접 확인",
    next: last ? "모든 단계를 마쳤어요" : `다음: ${view.step_index + 2}단계${nextStepTitle ? " · " + nextStepTitle : ""}`,
    button: last ? "결과 보기" : "다음 단계",
  };
}
export const PASS_AUTO_MS = 1900;

/** 진행 막대 (Figma: 지난 단계 올리브, 현재 단계 배우기 1/3 · 해보기 2/3, 남은 단계 비움) */
export function progressSegments(n, cur, phase) {
  return Array.from({ length: n }, (_, i) => (i < cur ? 1 : i === cur ? (phase === "try" ? 2 / 3 : 1 / 3) : 0));
}

/** 레슨 완료 통계 */
export function lessonSummary(records, startedAt, endedAt) {
  const ai = records.filter(r => r.kind === "ai").length;
  const sec = Math.max(0, Math.round((endedAt - startedAt) / 1000));
  return { done: records.length, ai, self: records.length - ai, seconds: sec, clock: `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}` };
}

/** 질문 답변 출처 칩 (Figma: 전수자 영상 / 전수자 답변 / 설명서 / 전수자에게 전달됨) */
export function sourceChip(r) {
  if (!r) return null;
  if (r.status === "NEEDS_EXPERT") return { label: "전수자에게 전달됨", tone: "wait" };
  if (r.source === "expert_qna") return { label: "전수자 답변", tone: "lime" };
  if (r.source === "fast_path") return { label: ["how", "done", "mistake", "current", "caution"].includes(r.intent) ? "레슨 안내" : "작업 순서 안내", tone: "lime" };
  const kinds = (r.sources || []).map(s => s.kind);
  if (r.source === "expert_video" && kinds.length && kinds.every(k => k === "manual" || k === "external")) return { label: "설명서", tone: "lime" };
  if (r.source === "expert_video") return { label: "전수자 영상", tone: "lime" };
  return { label: r.source || "AI 답변", tone: "lime" };
}

/** 답의 근거 영상 구간 (없으면 null). 관련 원문(related)의 구간도 쓴다 */
export function answerClip(r) {
  const c = (r && (r.clip || (r.related && r.related.clip))) || null;
  return c && c.url ? { ...c, label: `▶ 전수자 영상 보기 (${Math.round(c.start)}~${Math.round(c.end)}초)` } : null;
}

export const SUGGESTED_QUESTIONS = ["이거 어떻게 해요?", "잘못하면 어떻게 돼요?", "다 됐는지 어떻게 알아요?"];

/** 배우기 화면 보조 정보: 주의(설명서 출처 구분), 설명서, 전수자 팁, 전수자 설명 */
export function learnNotes(st) {
  const out = [];
  for (const c of (st && st.cautions) || []) out.push({ kind: "caution", label: c.origin === "manual" ? "주의 · 설명서" : "주의", text: c.text + (c.correction ? ` → ${c.correction}` : "") });
  for (const n of (st && st.manual_notes) || []) out.push({ kind: "manual", label: "설명서", text: n.text });
  if (st && st.expert_tip) out.push({ kind: "tip", label: "전수자 팁", text: st.expert_tip });
  if (st && st.expert_speech) out.push({ kind: "speech", label: "전수자 설명", text: `“${st.expert_speech}”` });
  return out;
}
