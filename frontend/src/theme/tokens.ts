// What-Next Design System (Figma: Design System / 고정 규칙)
// Lime + Graphite · 1px border · No shadow

// ── 색: 라이트 / 다크 두 벌 (Figma Design System: 배경·글자·표면·V 마크·테두리·성공 역할을 테마에 따라 전환) ──
// 다크 기준값: 배경 Gray 950 #1C1F23 · 보조 표면 Gray 800 #2F343B · V 마크 Lime 200. 나머지는 글자 대비 4.5:1 이상으로 정함.
// 카메라 화면처럼 테마와 상관없이 어두운 곳은 고정 색(camera · gray950 · gray800 · ink · inkSoft · inkMuted · white)을 쓴다.
const LIGHT = {
  // Primary
  lime: '#C6F45E', // 형광 라임: 어두운 표면 위 강조, 인식 프레임, 어두운 버튼 위 라벨 (고정)
  limePressed: '#B3E347', // (고정)
  lime25: '#F9FBF2', // 라이트 기본 배경
  lime50: '#F3F8E3', // 비활성 · 은은한 표면
  lime100: '#E8F1C9', // Pressed 보조 표면
  lime200: '#D6E89A', // 강조 배경
  lime600: '#5E6E2B', // 성공 채움 (진행 막대 · 성공 칩 바탕, 고정)
  lime800: '#3D4A17', // 강한 강조 글자

  // Text & Background
  graphite: '#23272D', // 기본 텍스트 · 채운 선택 표시 (다크에서는 밝은 글자색으로 바뀜)
  background: '#F9FBF2',
  surface: '#FFFFFF', // 카드 · 입력창 · 다이얼로그 표면
  camera: '#1C1F23', // 다크 카메라 배경 (고정)

  // 테마와 상관없이 어두운 표면 (카메라 위 · 영상 바탕 · 단계 번호 원)
  ink: '#23272D',
  inkSoft: '#4A515B',
  inkMuted: '#A3A9B1',

  // Gray
  gray950: '#1C1F23', // (고정)
  gray800: '#2F343B', // (고정)
  gray700: '#4A515B', // 보조 본문 글자
  gray600: '#6B727C',
  gray400: '#A3A9B1', // 비활성 라벨
  gray200: '#CDD1D8', // 중립 구분선
  border: '#E3E8D2',
  line: '#E3E8D2', // Figma line · 카드/탭 구분선
  gray300: '#CDD1D8', // 시트 손잡이 · 카메라 위 보조 글자 (고정)
  textSecondary: '#6B727C', // Figma text/secondary · graphite/500
  chipText: '#3D4A17', // Figma chip/text
  white: '#FFFFFF', // 어두운·색 바탕 위 흰 글자 (고정)

  // Semantic
  success: '#5E6E2B', // 성공 글자 · 아이콘
  error: '#B54A40',
  errorSurface: '#FBEDEB',
  placeholder: '#6B727C',

  // 역할 색
  brandV: '#5E6E2B', // 로고 V · 'What' 글자
  onGraphite: '#FFFFFF', // graphite로 채운 선택 표시 위 체크
  onError: '#FFFFFF', // 오류 색 바탕 위 글자 (배지)
  onErrorChip: '#E3E8D2', // 오류 칩 바탕 위 글자
  onSuccess: '#E3E8D2', // 성공 칩 바탕 위 글자 (고정)
  mutedChip: '#CDD1D8', // '전수자에게 전달됨' 칩 바탕
  inverseSurface: '#23272D', // 토스트 바탕
  pressedOverlay: 'rgba(35, 39, 45, 0.08)', // 테두리 없는 아이콘 버튼 눌림
  primaryBg: '#23272D', // Primary 버튼 바탕
  primaryFg: '#C6F45E', // Primary 버튼 글자
  primaryPressed: '#3D4A17',
  // 레슨 해보기 카메라 위 대상 표시 (위치 상자 · 이름 칩 · 방향 화살표)
  targetFill: '#C6F45E', // 칩 · 화살표 바탕
  targetFg: '#23272D', // 칩 글자 · 화살표 아이콘
  targetEdge: '#C6F45E', // 상자 · 칩 테두리

  overlay: 'rgba(35, 39, 45, 0.55)', // Figma 딤 처리: graphite 800 · 55%
  overlayLight: 'rgba(35, 39, 45, 0.45)', // 레슨 위 질문 시트 딤
};

export type ColorName = keyof typeof LIGHT;

const DARK: Record<ColorName, string> = {
  ...LIGHT,
  lime25: '#1C1F23',
  lime50: '#28301F',
  lime100: '#34401F',
  lime200: '#4B5B24',
  lime800: '#D6E89A',

  graphite: '#EEF1E6',
  background: '#1C1F23',
  surface: '#2F343B',

  gray700: '#C5CAD1',
  gray600: '#A3A9B1',
  gray400: '#6B727C',
  gray200: '#4A515B',
  border: '#3B4249',
  line: '#3B4249',
  textSecondary: '#A3A9B1',
  chipText: '#D6E89A',

  success: '#B9D872',
  error: '#EE8075',
  errorSurface: '#3D2623',
  placeholder: '#979EA8',

  brandV: '#D6E89A',
  onGraphite: '#1C1F23',
  onError: '#1C1F23',
  onErrorChip: '#1C1F23',
  mutedChip: '#4A515B',
  inverseSurface: '#3B4249',
  pressedOverlay: 'rgba(255, 255, 255, 0.08)',
  // 다크에서는 어두운 바탕에 묻히지 않게 형광 라임 버튼 + 어두운 글자
  primaryBg: '#C6F45E',
  primaryFg: '#1C1F23',
  primaryPressed: '#B3E347',
  // 다크: 형광 라임 면이 눈부시지 않게, 어두운 반투명 바탕 + 라임 글자 + 흐린 라임 테두리
  targetFill: 'rgba(28, 31, 35, 0.82)',
  targetFg: '#C6F45E',
  targetEdge: 'rgba(198, 244, 94, 0.55)',

  overlay: 'rgba(0, 0, 0, 0.6)',
  overlayLight: 'rgba(0, 0, 0, 0.5)',
};

export type ColorScheme = 'light' | 'dark';

/** 지금 화면에 쓰는 테마. ThemeModeProvider(src/theme/theme.tsx)가 정한다 */
let current: ColorScheme = 'light';
export function setColorScheme(scheme: ColorScheme) {
  current = scheme;
}
export function getColorScheme() {
  return current;
}

/** 화면에서 쓰는 색. 읽는 순간의 테마 값을 돌려준다 (colors.graphite → 라이트 #23272D / 다크 #EEF1E6) */
export const colors = {} as { readonly [K in ColorName]: string };
for (const name of Object.keys(LIGHT) as ColorName[]) {
  Object.defineProperty(colors, name, { enumerable: true, get: () => (current === 'dark' ? DARK : LIGHT)[name] });
}

/**
 * 테마에 따라 바뀌는 StyleSheet: themedStyles(() => StyleSheet.create({...})).
 * 테마마다 한 번만 만들어 두고, 지금 테마의 스타일을 꺼내 준다.
 */
export function themedStyles<T extends object>(factory: () => T): T {
  const cache: Partial<Record<ColorScheme, T>> = {};
  return new Proxy({} as T, {
    get(_target, key) {
      const sheet = (cache[current] ??= factory());
      return (sheet as Record<string | symbol, unknown>)[key];
    },
  });
}

export const fonts = {
  regular: 'NotoSansKR_400Regular',
  medium: 'NotoSansKR_500Medium',
  bold: 'NotoSansKR_700Bold',
} as const;

export const type = {
  display: { fontSize: 28, lineHeight: 36, fontFamily: fonts.bold },
  title: { fontSize: 22, lineHeight: 30, fontFamily: fonts.bold },
  heading: { fontSize: 18, lineHeight: 26, fontFamily: fonts.bold },
  body: { fontSize: 16, lineHeight: 24, fontFamily: fonts.regular },
  bodyMedium: { fontSize: 16, lineHeight: 24, fontFamily: fonts.medium },
  bodyStrong: { fontSize: 16, lineHeight: 24, fontFamily: fonts.bold }, // Figma Body-Strong (버튼 라벨 · 카드 제목)
  bodyS: { fontSize: 14, lineHeight: 20, fontFamily: fonts.regular },
  bodySMedium: { fontSize: 14, lineHeight: 20, fontFamily: fonts.medium },
  caption: { fontSize: 12, lineHeight: 16, fontFamily: fonts.medium },
  camera: { fontSize: 20, lineHeight: 28, fontFamily: fonts.bold },
} as const;

export const space = {
  xxs: 4,
  xs: 8,
  sm: 12,
  md: 16,
  screen: 20, // 화면 좌우 기준
  lg: 24,
  xl: 32,
  xxl: 48,
} as const;

export const radius = {
  pill: 999, // 버튼 · 칩
  input: 10,
  card: 12, // Figma radius/card
  dialog: 16, // Figma radius/dialog
  sheet: 24, // 바텀 시트 상단 모서리
} as const;

export const size = {
  button: 56,
  appBar: 56, // Figma 화면 헤더 H56 (상태 표시줄 아래)
  chip: 24,
  chipTall: 28, // 출처 칩 · 질문 추천 칩
  input: 52,
  iconButton: 56,
  touch: 48,
} as const;

/**
 * 아이콘 크기 (Design System Icons · Outline 20 / 24 + 글자 옆 16).
 * 글자 옆 아이콘은 그 글자의 줄 높이를 넘지 않게 맞춘다: Caption(16) → 16 · Body-S(20) 이상 → 20 · 단독 → 24
 */
export const iconSize = {
  inline: 16,
  sm: 20,
  md: 24,
  hero: 48,
} as const;
