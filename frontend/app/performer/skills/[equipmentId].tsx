import { useCallback, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { api, isNetworkError } from '../../../src/api';
import { Button } from '../../../src/components/Button';
import { Chip } from '../../../src/components/Chip';
import { EmptyState, InlineBanner, Loading } from '../../../src/components/Feedback';
import { AppBar, Card, Screen } from '../../../src/components/Layout';
import { Txt } from '../../../src/components/Txt';
import { useAsync } from '../../../src/hooks/useAsync';
import { Bookmark, bookmarks, lessonProgress, LessonProgressRecord } from '../../../src/store/local';
import { colors, space } from '../../../src/theme/tokens';
import { useTheme } from '../../../src/theme/theme';

/**
 * S-22 작업 선택: 찾은 장비 이름 + 승인된 작업 + 시작 방식(처음부터 / 북마크한 단계부터)
 * FR-10: 장비 식별에 성공하면 장비 이름과 등록된 작업 목록을 함께 보여 준다.
 */
export default function SkillSelectScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const { equipmentId } = useLocalSearchParams<{ equipmentId: string }>();
  const { data, error, loading, reload } = useAsync(() => api.listApprovedSkills(equipmentId), [equipmentId]);
  const equipments = useAsync(() => api.listEquipments(), []);
  const equipment = equipments.data?.find((e) => e.id === equipmentId) ?? data?.[0]?.equipment ?? null;
  const [marks, setMarks] = useState<Bookmark[]>([]);
  const [progress, setProgress] = useState<Record<string, LessonProgressRecord>>({});

  // 레슨에서 돌아오면 북마크·이어 하기 기록을 다시 읽는다
  useFocusEffect(
    useCallback(() => {
      bookmarks.list().then(setMarks);
      lessonProgress.all().then(setProgress);
    }, []),
  );

  const start = (skillId: string, mark?: Bookmark) =>
    router.push({
      pathname: '/performer/lesson/[skillId]',
      params: mark ? { skillId, startStep: String(mark.stepOrder), bookmarkTitle: mark.stepTitle } : { skillId, startStep: '1' },
    });
  const resume = (p: LessonProgressRecord) =>
    router.push({
      pathname: '/performer/lesson/[skillId]',
      params: { skillId: p.skillId, startStep: String(p.stepOrder), resumeTitle: p.stepTitle },
    });

  return (
    <Screen header={<AppBar title="장비 작업" />}>
      {/* 찾은 장비: 이름 Title + 종류·장비번호 */}
      {equipment ? (
        <View style={styles.group}>
          <Chip label="찾은 장비" icon="check" tone="source" />
          <Txt variant="title">{equipment.name}</Txt>
          <Txt variant="caption" color={colors.textSecondary}>
            {equipment.typeLabel} · 장비번호 {equipment.code}
          </Txt>
        </View>
      ) : null}

      {loading && !data ? <Loading label="작업을 불러오고 있어요" /> : null}
      {error && !data ? (
        <InlineBanner
          title={isNetworkError(error) ? '네트워크 연결이 필요합니다' : '작업을 불러오지 못했어요'}
          action={<Button label="다시 시도" type="secondary" onPress={reload} />}
        />
      ) : null}
      {data && data.length === 0 ? (
        <EmptyState
          offset={64}
          title="이 장비에 등록된 작업이 없어요"
          description={'이 장비에는 아직 승인된 작업이 없어요.\n다른 장비를 선택해 작업을 확인해 보세요.'}
          action={<Button label="돌아가기" onPress={() => router.back()} />}
        />
      ) : null}
      {data && data.length > 0 ? (
        <View style={styles.list}>
          <Txt variant="heading">따라 할 작업을 골라 주세요</Txt>
          {data.map((s) => {
            const mark = marks.find((m) => m.skillId === s.id);
            // 2단계 이상까지 갔던 작업만 '이어 하기' (1단계면 처음부터와 같다)
            const resumeAt = progress[s.id] && progress[s.id].stepOrder > 1 ? progress[s.id] : null;
            return (
              // 표준 카드: 제목 Body-Strong · 단계 수 Caption · 시작 버튼 (간격 8)
              <Card key={s.id}>
                <View style={styles.row}>
                  <Txt variant="bodyStrong" style={{ flex: 1 }}>
                    {s.title}
                  </Txt>
                  <Txt variant="caption" color={colors.textSecondary}>
                    {s.stepCount}단계
                  </Txt>
                </View>
                <Txt variant="caption" color={colors.textSecondary}>
                  배우기 → 해보기 → 통과 순서로 한 단계씩 따라 해요.
                </Txt>
                <View style={styles.actions}>
                  {resumeAt ? (
                    <Button label={`${resumeAt.stepOrder}단계부터 이어 하기`} icon="play" onPress={() => resume(resumeAt)} />
                  ) : null}
                  <Button label="처음부터 시작" type={resumeAt ? 'secondary' : 'primary'} onPress={() => start(s.id)} />
                  {mark ? (
                    <Button
                      label={`북마크한 ${mark.stepOrder}단계부터`}
                      icon="bookmark"
                      type="secondary"
                      onPress={() => start(s.id, mark)}
                    />
                  ) : null}
                </View>
              </Card>
            );
          })}
        </View>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  group: { gap: space.xs },
  list: { gap: space.md },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  actions: { gap: space.xs, marginTop: space.xs },
});
