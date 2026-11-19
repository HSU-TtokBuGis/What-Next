// Figma 'What-Next' 디자인 시스템 (피그마_UI구성 화면에서 추출). 새 색을 만들지 않는다.
export const C = {
  bg: "#F9FBF2",          // 크림 배경
  card: "#FFFFFF",
  ink: "#1F2328",         // 본문
  charcoal: "#23272D",    // 주요 버튼·카메라 도크
  dark: "#121417",
  lime: "#C6F45E",        // 브랜드 라임 (차콜 위 글씨·'여기' 상자)
  limeText: "#D4F06A",
  limeSoft: "#E8F1C9",    // 칩·선택 카드
  limeChip: "#DFE9BF",
  limeMid: "#CFE093",
  limeLine: "#D6E89A",    // 탭 밑줄
  olive: "#5E6E2B",       // 승인·진행·통과
  oliveText: "#4E5B22",
  muted: "#6B7068",
  faint: "#9A9F94",
  line: "#E4E8D8",
  danger: "#C2453A",
  dangerSoft: "#F8E7E3",
  waitChip: "#D3D6DB",
  overlay: "rgba(18,20,23,0.55)",
  camCard: "rgba(35,39,45,0.94)",
  disabled: "#EEF3DA",
  disabledText: "#A9B08F",
};

export const F = {
  regular: "NotoSansKR_400Regular",
  medium: "NotoSansKR_500Medium",
  bold: "NotoSansKR_700Bold",
};

export const T = {
  h1: { fontFamily: F.bold, fontSize: 24, color: C.ink, letterSpacing: -0.4 },
  h2: { fontFamily: F.bold, fontSize: 20, color: C.ink, letterSpacing: -0.3 },
  title: { fontFamily: F.bold, fontSize: 17, color: C.ink },
  body: { fontFamily: F.regular, fontSize: 15, color: C.ink, lineHeight: 22 },
  small: { fontFamily: F.regular, fontSize: 13, color: C.muted, lineHeight: 19 },
  tiny: { fontFamily: F.regular, fontSize: 11, color: C.muted },
  label: { fontFamily: F.medium, fontSize: 13, color: C.muted },
} as const;

export const R = { card: 14, button: 28, chip: 14, sheet: 24 };
