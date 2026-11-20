import { StyleSheet, View } from 'react-native';
import { SvgXml } from 'react-native-svg';
import { LOCKUP_LIGHT, MARK_DARK, MARK_LIGHT, SPLASH_LOGO } from './brandAssets';
import { colors, getColorScheme, space, themedStyles } from '../theme/tokens';
import { Txt } from './Txt';

type MarkProps = { size?: number; theme?: 'light' | 'dark' };

/**
 * 다크 테마용 로고: Figma Brand Mark Dark와 같은 규칙으로 색만 바꾼다
 * 바탕(#F9FBF2) → 다크 배경 #1C1F23 · V(Lime 600) → Lime 200 · 글자(Graphite) → 밝은 글자
 */
const toDark = (xml: string) =>
  xml
    .replace(/#F9FBF2/g, '#1C1F23')
    .replace(/#5E6E2B/g, '#D6E89A')
    .replace(/#23272D/g, '#EEF1E6');
const LOCKUP_DARK = toDark(LOCKUP_LIGHT);
const SPLASH_LOGO_DARK = toDark(SPLASH_LOGO);
const isDark = () => getColorScheme() === 'dark';

/** 브랜드 마크 (Figma What-Next / Brand / Mark · Light·Dark) — 원본 SVG 156×104 비율 그대로 */
export function BrandMark({ size = 28, theme = isDark() ? 'dark' : 'light' }: MarkProps) {
  return <SvgXml xml={theme === 'light' ? MARK_LIGHT : MARK_DARK} width={(size * 156) / 104} height={size} />;
}

/** 탭 화면 우상단 로크업 — Figma 화면의 What-Next / Brand / Lockup 인스턴스(90×30) 원본 SVG */
export function BrandLockup() {
  return (
    <View accessibilityLabel="왓넥스트" accessible>
      <SvgXml xml={isDark() ? LOCKUP_DARK : LOCKUP_LIGHT} width={90} height={30} />
    </View>
  );
}

/** 로그인 상단 워드마크: what + next(라임 하이라이트) + . */
export function Wordmark() {
  // Figma: what + next(lime200 · 모서리 12 · 좌우 3) + . — Bold 22/30
  return (
    <View style={styles.wordmark} accessibilityLabel="what next">
      <Txt variant="title" style={styles.tight}>
        what
      </Txt>
      <View style={styles.highlight}>
        <Txt variant="title" style={styles.tight}>
          next
        </Txt>
      </View>
      <Txt variant="title">.</Txt>
    </View>
  );
}

/** 앱 시작 화면의 큰 로고: 왓넥스트 로고 144×96(원본 SVG) + 'WhatNext'(What lime600 · Next 형광 라임, Display 28/36) · 간격 16 */
export function SplashLogo() {
  return (
    <View style={styles.splash}>
      <SvgXml xml={isDark() ? SPLASH_LOGO_DARK : SPLASH_LOGO} width={144} height={96} />
      <Txt variant="display">
        <Txt variant="display" color={colors.brandV}>
          What
        </Txt>
        <Txt variant="display" color={colors.lime}>
          Next
        </Txt>
      </Txt>
    </View>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    wordmark: { flexDirection: 'row', alignItems: 'center' },
    tight: { letterSpacing: -0.3 },
    highlight: { backgroundColor: colors.lime200, paddingHorizontal: 3, borderRadius: 12 },
    splash: { alignItems: 'center', gap: space.md },
  }),
);
