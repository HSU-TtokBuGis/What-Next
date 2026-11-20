import { ReactNode, useEffect, useState } from 'react';
import { Platform, Pressable, StyleSheet, View } from 'react-native';
import { errorMessage } from '../api';
import { colors, radius, size, space, themedStyles } from '../theme/tokens';
import { Button } from './Button';
import { Sheet } from './Feedback';
import { IconLabel, IconName } from './Icon';
import { IconButton } from './Layout';
import { TextField } from './TextField';
import { Txt } from './Txt';

/**
 * 카드·앱 바 오른쪽 '더보기' 아이콘 버튼 (터치 48 · 아이콘 24) — 누르면 ActionSheet.
 * 앱 바 오른쪽에 둘 때는 오른쪽을 12 당겨 아이콘 바깥 끝을 화면 여백 20에 맞춘다.
 */
export function MoreButton({ onPress, label = '더보기', color }: { onPress: () => void; label?: string; color?: string }) {
  return <IconButton icon="more-vertical" label={label} onPress={onPress} color={color} />;
}

export function AppBarMore(props: { onPress: () => void; label?: string; color?: string }) {
  return (
    <View style={{ marginRight: -(size.touch - 24) / 2 }}>
      <MoreButton {...props} />
    </View>
  );
}

export type MenuAction = {
  label: string;
  icon: IconName;
  onPress: () => void;
  /** 삭제처럼 되돌릴 수 없는 동작: 빨간 글자 */
  destructive?: boolean;
};

/**
 * 더보기 메뉴 (공통 바텀시트): 제목 Heading → 동작 행(H56 · 아이콘 20 + Body) → [닫기].
 * 동작을 고르면 시트를 닫고 실행한다. 되돌릴 수 없는 동작은 실행 쪽에서 ConfirmDialog로 한 번 더 묻는다.
 */
export function ActionSheet({
  visible,
  title,
  actions,
  onClose,
}: {
  visible: boolean;
  title?: string;
  actions: MenuAction[];
  onClose: () => void;
}) {
  return (
    <Sheet visible={visible} onClose={onClose}>
      {title ? (
        <Txt variant="heading" numberOfLines={2}>
          {title}
        </Txt>
      ) : null}
      <View style={styles.list}>
        {actions.map((a) => (
          <Pressable
            key={a.label}
            accessibilityRole="button"
            accessibilityLabel={a.label}
            onPress={() => {
              onClose();
              // iOS는 시트(모달)가 닫히는 중에 다음 모달(확인 창·수정 시트)을 띄우면 무시한다 → 닫힘 애니메이션 뒤에 실행
              setTimeout(a.onPress, Platform.OS === 'ios' ? 350 : 0);
            }}
            style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.lime50 }]}
          >
            <IconLabel icon={a.icon} label={a.label} variant="body" color={a.destructive ? colors.error : colors.graphite} />
          </Pressable>
        ))}
      </View>
      <Button label="닫기" type="ghost" onPress={onClose} />
    </Sheet>
  );
}

/**
 * 글 한 칸을 고치는 바텀시트 (작업 이름 · 답변 · 질문 · 메모 공용)
 * 제목 Heading → 설명 Caption → 입력창 → [저장하기] [취소]
 */
export function EditTextSheet({
  visible,
  title,
  description,
  label,
  initial,
  placeholder,
  multiline,
  required = true,
  maxLength,
  saveLabel = '저장하기',
  onSave,
  onClose,
}: {
  visible: boolean;
  title: string;
  description?: string;
  label: string;
  initial: string;
  placeholder?: string;
  multiline?: boolean;
  /** 비워 두고 저장할 수 없음 (메모는 false: 비우면 메모 삭제) */
  required?: boolean;
  maxLength?: number;
  saveLabel?: string;
  /** 실패하면 throw → 시트에 오류 문구를 보여 준다 */
  onSave: (value: string) => Promise<void>;
  onClose: () => void;
}) {
  const [value, setValue] = useState(initial);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (visible) {
      setValue(initial);
      setError(null);
    }
  }, [visible, initial]);

  const trimmed = value.trim();
  const unchanged = trimmed === initial.trim();
  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      await onSave(trimmed);
      onClose();
    } catch (e) {
      setError(errorMessage(e, '저장하지 못했어요. 다시 시도해 주세요.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Sheet visible={visible} onClose={saving ? undefined : onClose} dismissable={!saving}>
      <View style={styles.head}>
        <Txt variant="heading">{title}</Txt>
        {description ? (
          <Txt variant="bodyS" color={colors.gray700}>
            {description}
          </Txt>
        ) : null}
      </View>
      <TextField
        label={label}
        value={value}
        onChangeText={setValue}
        placeholder={placeholder}
        multiline={multiline}
        maxLength={maxLength}
        autoFocus
        status={error ? 'error' : 'default'}
        helper={error ?? undefined}
      />
      <View style={styles.actions}>
        <Button label={saveLabel} loading={saving} disabled={unchanged || (required && !trimmed)} onPress={save} />
        <Button label="취소" type="secondary" disabled={saving} onPress={onClose} />
      </View>
    </Sheet>
  );
}

const styles = StyleSheet.create({
  list: { marginHorizontal: -space.screen },
  row: { minHeight: size.button, justifyContent: 'center', paddingHorizontal: space.screen },
  head: { gap: space.xs },
  actions: { gap: space.xs, marginTop: space.xs },
});

/**
 * 카드 머리: 제목 묶음 + 오른쪽 더보기 버튼.
 * 버튼(48)의 아이콘(24) 바깥 끝이 카드 안쪽 여백(16)과 맞도록 위·아래·오른쪽을 12씩 당긴다 → 카드 높이는 그대로.
 */
export function CardHeader({ children, onMore, moreLabel }: { children: ReactNode; onMore?: () => void; moreLabel?: string }) {
  return (
    <View style={headStyles.row}>
      <View style={headStyles.body}>{children}</View>
      {/* 메뉴가 없는 카드(예: 분석 중)는 더보기 버튼을 숨긴다 */}
      {onMore ? (
        <View style={headStyles.more}>
          <MoreButton onPress={onMore} label={moreLabel} />
        </View>
      ) : null}
    </View>
  );
}

const headStyles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'flex-start', gap: space.xs },
  body: { flex: 1, gap: space.xs },
  more: { marginVertical: -(size.touch - 24) / 2, marginRight: -(size.touch - 24) / 2 },
});

/** 내 메모 (보관함 · 질문·답변 상세): lime50 상자 · 메모 아이콘 + Caption lime800 */
export function Memo({ text }: { text: string }) {
  return (
    <View style={memoStyles.box}>
      <IconLabel icon="edit-3" label={text} color={colors.lime800} flex />
    </View>
  );
}

const memoStyles = themedStyles(() =>
  StyleSheet.create({
    box: { backgroundColor: colors.lime50, borderRadius: radius.card, padding: space.sm },
  }),
);
