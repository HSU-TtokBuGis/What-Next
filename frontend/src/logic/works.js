// 전수자 '내 작업' · 초안 검토 · 도움 요청 표시 규칙 (백엔드 /api/v1/works 값 → Figma 상태 칩)

/** Figma 칩: AI 분석 중(연라임) · 검토 대기(라임) · 승인됨(올리브) · 분석 실패(빨강) */
export function workChip(w) {
  switch (w.status) {
    case "analyzing": return { label: "AI 분석 중", tone: "soft", right: w.progress != null ? `${w.progress}%` : "" };
    case "review": return { label: "검토 대기", tone: "lime", right: w.n_steps ? `${w.n_steps}단계` : "" };
    case "approved": return { label: "승인됨", tone: "olive", right: w.n_steps ? `${w.n_steps}단계` : "" };
    case "failed": return { label: "분석 실패", tone: "danger", right: "다시 분석 ›" };
    default: return { label: w.status, tone: "soft", right: "" };
  }
}

export function worksSummary(items) {
  const a = items.filter(w => w.status === "analyzing").length;
  return `전체 작업 ${items.length}${a ? ` · 분석 중 ${a}` : ""}`;
}

/** 초안 검토: Step 경고 (서버 lint 코드)
 * @returns {string[]} */
export function lintLines(step) {
  return (step.lint || []).map(l => (l.code === "VIEWPOINT" ? "완료 기준에 촬영 방향 표현이 있어요" : l.code === "MULTI" ? "조건이 여러 개예요 — 변화 하나만 남기세요" : l.message));
}

export function reviewFooter(steps) {
  const bad = steps.filter(s => (s.lint || []).length).length;
  const cautions = steps.reduce((n, s) => n + ((s.mistakes || []).length), 0);
  const tips = steps.filter(s => s.tip).length;
  return { text: bad ? `${steps.length}단계 · 완료 기준 ${bad}개를 수정해 주세요` : `${steps.length}단계 · 주의 ${cautions} · 팁 ${tips}`, needsFix: bad > 0 };
}

/** 영상 업로드용 skill_id (영문 소문자·숫자·_ 2~41자, AI 서버 규칙) */
export function makeSkillId(now = Date.now(), rand = Math.random()) {
  return `job_${now.toString(36)}${Math.floor(rand * 1296).toString(36).padStart(2, "0")}`.slice(0, 41);
}

/** 녹화 시간 표시 01:24 */
export const mmss = sec => `${String(Math.floor(sec / 60)).padStart(2, "0")}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;

/** 장비별로 Skill 묶기 (장비 선택 탭) */
export function groupByEquipment(skills) {
  const m = new Map();
  for (const s of skills) {
    const k = s.equipment || "기타 장비";
    if (!m.has(k)) m.set(k, []);
    m.get(k).push(s);
  }
  return [...m.entries()].map(([equipment, list]) => ({ equipment, skills: list }));
}
