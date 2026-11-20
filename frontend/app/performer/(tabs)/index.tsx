import { useCallback, useState } from 'react';
import { FlatList, StyleSheet, View } from 'react-native';
import { router, useFocusEffect } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api, isNetworkError } from '../../../src/api';
import { Button } from '../../../src/components/Button';
import { InlineBanner, Loading } from '../../../src/components/Feedback';
import { HomeHeader } from '../../../src/components/HomeHeader';
import { Card, IconButton } from '../../../src/components/Layout';
import { TextLink } from '../../../src/components/TextLink';
import { Txt } from '../../../src/components/Txt';
import { useAsync } from '../../../src/hooks/useAsync';
import { useOnline } from '../../../src/hooks/useNetwork';
import { lessonProgress, LessonProgressRecord } from '../../../src/store/local';
import { colors, space, themedStyles } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

/** S-20 장비 선택 (수행자 홈): 장비를 고르면 승인된 작업 목록으로 */
export default function EquipmentSelectScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const online = useOnline();
  const { data, error, loading, reload } = useAsync(() => api.listEquipments(), []);

  // 이어서 하기: 마지막으로 하던 레슨 (2단계 이상 진행했을 때만, UI 설계 2.2 앱 전환 후 복귀)
  const [recent, setRecent] = useState<LessonProgressRecord | null>(null);
  useFocusEffect(
    useCallback(() => {
      lessonProgress.latest().then((r) => setRecent(r && r.stepOrder > 1 ? r : null));
    }, []),
  );
  const resume = (r: LessonProgressRecord) =>
    router.push({
      pathname: '/performer/lesson/[skillId]',
      params: { skillId: r.skillId, startStep: String(r.stepOrder), resumeTitle: r.stepTitle },
    });
  const forget = async (r: LessonProgressRecord) => {
    await lessonProgress.clear(r.skillId);
    setRecent(null);
  };

  return (
    <SafeAreaView style={styles.flex} edges={['top']}>
      <HomeHeader title="장비 선택" isHome />
      <FlatList
        data={data ?? []}
        keyExtractor={(e) => e.id}
        ListEmptyComponent={
          data && !error ? (
            <Txt variant="bodyS" color={colors.textSecondary} center>
              아직 승인된 작업이 있는 장비가 없어요.
            </Txt>
          ) : undefined
        }
        contentContainerStyle={styles.list}
        ListHeaderComponent={
          <View style={styles.head}>
            <View style={{ gap: space.xs }}>
              <Txt variant="title">어떤 장비로 작업하나요?</Txt>
              <Txt variant="bodyS" color={colors.gray700}>
                장비를 고르면 전수자가 등록한 작업을 레슨으로 따라 할 수 있어요.
              </Txt>
            </View>
            {recent ? (
              // 이어서 하기 카드: 작업 이름 · 장비 · 몇 단계 · 단계 제목 + [이어 하기], 오른쪽 위 × 로 지우기
              <Card>
                <View style={styles.resumeHead}>
                  <View style={{ flex: 1, gap: space.xxs }}>
                    <Txt variant="caption" color={colors.lime800}>
                      이어서 하던 레슨
                    </Txt>
                    <Txt variant="bodyStrong" numberOfLines={1}>
                      {recent.skillTitle}
                    </Txt>
                  </View>
                  <View style={styles.resumeClose}>
                    <IconButton icon="x" label="이어서 하기 지우기" onPress={() => forget(recent)} />
                  </View>
                </View>
                <Txt variant="caption" color={colors.textSecondary} numberOfLines={2}>
                  {recent.equipmentName} · {recent.stepOrder}/{recent.totalSteps}단계 · {recent.stepTitle}
                </Txt>
                <Button label={`${recent.stepOrder}단계부터 이어 하기`} icon="play" onPress={() => resume(recent)} />
              </Card>
            ) : null}
            {/* 장비 찾기: 카메라 AI 인식이 기본, QR은 보조 수단 */}
            <View style={{ gap: space.xs }}>
              <Button
                label="카메라로 장비 인식"
                type="secondary"
                onPress={() => router.push({ pathname: '/identify', params: { for: 'performer' } })}
              />
              <Button
                label="QR 코드로 찾기"
                type="ghost"
                onPress={() => router.push({ pathname: '/scan', params: { for: 'performer' } })}
              />
            </View>
            {!online ? (
              <InlineBanner
                tone="offline"
                title="오프라인 · 새 작업을 불러올 수 없어요"
                description="저장한 질문·답변은 보관함에서 볼 수 있어요."
                action={<Button label="보관함 열기" type="secondary" onPress={() => router.navigate('/performer/saved')} />}
              />
            ) : null}
            {loading && !data ? <Loading /> : null}
            {error && !data ? (
              <InlineBanner
                title={isNetworkError(error) ? '네트워크 연결이 필요합니다' : '장비 목록을 불러오지 못했어요'}
                action={<Button label="다시 시도" type="secondary" onPress={reload} />}
              />
            ) : null}
          </View>
        }
        renderItem={({ item }) => (
          // 표준 카드: 제목 Body-Strong · 보조 Caption text/secondary (간격 8)
          <Card onPress={() => router.push({ pathname: '/performer/skills/[equipmentId]', params: { equipmentId: item.id } })}>
            <Txt variant="bodyStrong">{item.name}</Txt>
            <View style={styles.cardRow}>
              <Txt variant="caption" color={colors.textSecondary} style={{ flex: 1 }}>
                따라 할 수 있는 작업 {item.skillCount}개
              </Txt>
              <TextLink label="작업 보기" color={colors.textSecondary} />
            </View>
          </Card>
        )}
      />
    </SafeAreaView>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    flex: { flex: 1, backgroundColor: colors.background },
    // 화면 골격: 헤더 아래 32 · 좌우 20 · 섹션 간격 24 · 카드 간격 16
    list: { paddingHorizontal: space.screen, paddingTop: space.xl, paddingBottom: space.lg, gap: space.md },
    head: { gap: space.lg, paddingBottom: space.xs },
    cardRow: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
    resumeHead: { flexDirection: 'row', alignItems: 'flex-start', gap: space.xs },
    // 아이콘 버튼(48)의 바깥 끝을 카드 안쪽 여백에 맞춘다
    resumeClose: { marginTop: -space.sm, marginRight: -space.sm },
  }),
);
