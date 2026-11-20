import { useState } from 'react';
import { Image, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { Button } from '../../src/components/Button';
import { Chip } from '../../src/components/Chip';
import { AppBar, Screen } from '../../src/components/Layout';
import { Icon } from '../../src/components/Icon';
import { TextLink } from '../../src/components/TextLink';
import { Txt } from '../../src/components/Txt';
import { colors, radius, size, space, themedStyles } from '../../src/theme/tokens';
import { useTheme } from '../../src/theme/theme';

type StepLog = { order: number; title: string; thumb?: string | null; by: 'AI' | 'MANUAL' | null };

const PREVIEW = 3;

/** S-26 레슨 완료: 인수인계 완료 · 단계 수 · AI 확인 수 · 걸린 시간 · 단계별 기록 */
export default function CompleteScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const p = useLocalSearchParams<{
    skillId: string;
    title: string;
    equipmentName: string;
    total: string;
    aiCount: string;
    doneCount: string;
    durationSec: string;
    steps: string;
  }>();
  const [showAll, setShowAll] = useState(false);
  let steps: StepLog[] = [];
  try {
    steps = JSON.parse(p.steps ?? '[]');
  } catch {
    steps = [];
  }

  return (
    <Screen
      // 뒤로가기: 출발한 화면(S-22 작업 선택 · S-27 보관함)으로. 끝난 레슨으로는 돌아가지 않는다 (UI 설계 2.4 S-26)
      header={<AppBar title="레슨 완료" onBack={() => (router.canGoBack() ? router.back() : router.dismissAll())} />}
      footer={
        <>
          <Button
            label="다시 하기"
            type="secondary"
            icon="rotate-ccw"
            onPress={() => router.replace({ pathname: '/performer/lesson/[skillId]', params: { skillId: p.skillId, startStep: '1' } })}
          />
          <Button label="처음으로" onPress={() => router.dismissAll()} />
        </>
      }
    >
      {/* 레슨 완료: 결과 묶음(간격 16) → 통계 3열 → 단계별 기록 — 섹션 간격 32 */}
      <View style={styles.hero}>
        <Chip label={`${p.title} · ${p.equipmentName}`} tone="source" block />
        <View style={styles.ok}>
          <Icon name="check" color={colors.white} />
        </View>
        <View style={styles.heroText}>
          <Txt variant="display">인수인계 완료!</Txt>
          <Txt variant="bodyS" color={colors.gray700}>
            {p.total}단계를 차근차근 해냈어요.
          </Txt>
        </View>
      </View>

      <View style={styles.stats}>
        <Stat value={`${p.doneCount}/${p.total}`} label="단계 완료" />
        <Stat value={`${p.aiCount}/${p.total}`} label="AI 확인" />
        <Stat value={clock(Number(p.durationSec ?? 0))} label="걸린 시간" />
      </View>

      <View style={styles.section}>
        <Txt variant="heading">단계별 기록</Txt>
        {(showAll ? steps : steps.slice(0, PREVIEW)).map((s) => (
          <View key={s.order} style={styles.log}>
            <View style={styles.logThumb}>
              {s.thumb ? <Image source={{ uri: s.thumb }} style={StyleSheet.absoluteFill} resizeMode="cover" /> : null}
            </View>
            <View style={styles.logText}>
              <Txt variant="bodyS" numberOfLines={1}>
                {`${String(s.order).padStart(2, '0')}  ${s.title}`}
              </Txt>
              {s.by ? (
                <Chip label={s.by === 'AI' ? 'AI 확인' : '직접 확인'} icon="check" tone="source" />
              ) : (
                <Txt variant="caption" color={colors.textSecondary}>
                  건너뜀
                </Txt>
              )}
            </View>
          </View>
        ))}
        {steps.length > PREVIEW ? (
          <TextLink
            label={showAll ? '기록 접기' : `나머지 ${steps.length - PREVIEW}단계 기록 보기`}
            icon={showAll ? 'chevron-up' : 'chevron-down'}
            color={colors.lime800}
            onPress={() => setShowAll((v) => !v)}
          />
        ) : null}
      </View>
    </Screen>
  );
}

/** 걸린 시간: 4:08 (분:초) */
function clock(sec: number) {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, '0')}`;
}

/** 통계 칸: 표준 카드 · 값 Title lime800 · 라벨 Caption text/secondary (간격 8) */
function Stat({ value, label }: { value: string; label: string }) {
  return (
    <View style={styles.stat}>
      <Txt variant="title" color={colors.lime800} center>
        {value}
      </Txt>
      <Txt variant="caption" color={colors.textSecondary} center>
        {label}
      </Txt>
    </View>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    hero: { gap: space.md },
    heroText: { gap: space.xs },
    ok: {
      width: size.iconButton,
      height: size.iconButton,
      borderRadius: size.iconButton / 2,
      backgroundColor: colors.lime600,
      alignItems: 'center',
      justifyContent: 'center',
    },
    stats: { flexDirection: 'row', gap: space.xs },
    stat: {
      flex: 1,
      paddingVertical: space.md,
      gap: space.xs,
      backgroundColor: colors.surface,
      borderRadius: radius.card,
      borderWidth: 1,
      borderColor: colors.line,
    },
    section: { gap: space.sm },
    // 기록 행: 표준 카드 · 썸네일 48 · 제목 Body-S · 확인 칩 (간격 8)
    log: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: space.md,
      padding: space.md,
      backgroundColor: colors.surface,
      borderRadius: radius.card,
      borderWidth: 1,
      borderColor: colors.line,
    },
    logThumb: { width: 48, height: 48, borderRadius: radius.card, backgroundColor: colors.lime50, overflow: 'hidden' },
    logText: { flex: 1, gap: space.xs },
  }),
);
