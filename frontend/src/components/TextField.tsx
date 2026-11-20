import { ReactNode, useState } from 'react';
import { StyleSheet, TextInput, TextInputProps, View, ViewStyle } from 'react-native';
import { colors, getColorScheme, iconSize, radius, size, space, themedStyles, type } from '../theme/tokens';
import { Icon } from './Icon';
import { IconButton, IconButtonProps, useKeyboardScope } from './Layout';
import { Txt } from './Txt';

/**
 * 입력칸 안 오른쪽 아이콘 버튼: 터치 48 · 아이콘 20 (버튼 안 여백 14).
 * 이 버튼을 쓰면 입력칸 오른쪽 안쪽 여백을 FIELD_ICON_INSET(2)으로 줄여, 아이콘 바깥 끝을 왼쪽 글자 여백 16과 맞춘다.
 */
export function FieldIconButton(props: Omit<IconButtonProps, 'size' | 'large'>) {
  return <IconButton {...props} size={iconSize.sm} />;
}
export const FIELD_ICON_INSET = space.md - (size.touch - iconSize.sm) / 2;

type Props = TextInputProps & {
  label?: string;
  helper?: string;
  /** error: 빨간 테두리 + 경고 아이콘 + 칸 아래 문구 / success: 올리브 테두리 + 체크 */
  status?: 'default' | 'error' | 'success';
  right?: ReactNode;
  boxStyle?: ViewStyle;
};

/** 입력창 H52 · 모서리 10 · 1px 테두리 · 안쪽 16 · 값 Body-S 14/20 · 라벨 Caption (간격 8) · 상태 아이콘 20 */
export function TextField({ label, helper, status = 'default', right, style, multiline, boxStyle, ...rest }: Props) {
  const [focused, setFocused] = useState(false);
  // 감싼 화면(Screen)에 포커스를 알려 키보드 위로 보이게 스크롤
  const keyboardScope = useKeyboardScope();
  const filled = typeof rest.value === 'string' && rest.value.length > 0;
  // Figma: 기본 line · 입력됨 border/filled(lime600) · 포커스 graphite · 오류 red
  const borderColor =
    status === 'error'
      ? colors.error
      : status === 'success' || (filled && !focused)
        ? colors.lime600
        : focused
          ? colors.graphite
          : colors.line;

  return (
    <View style={styles.wrap}>
      {label ? <Txt variant="caption">{label}</Txt> : null}
      <View style={[styles.box, { borderColor }, multiline && styles.multi, boxStyle]}>
        <TextInput
          {...rest}
          multiline={multiline}
          placeholderTextColor={colors.placeholder}
          // 다크 모드에서는 키보드도 어둡게 (iOS)
          keyboardAppearance={getColorScheme()}
          onFocus={(e) => {
            setFocused(true);
            keyboardScope?.focus();
            rest.onFocus?.(e);
          }}
          onBlur={(e) => {
            setFocused(false);
            keyboardScope?.blur();
            rest.onBlur?.(e);
          }}
          style={[styles.input, multiline && styles.inputMulti, style]}
        />
        {status === 'error' ? <Icon name="alert-circle" size={iconSize.sm} color={colors.error} /> : null}
        {status === 'success' ? <Icon name="check" size={iconSize.sm} color={colors.success} /> : null}
        {right}
      </View>
      {helper ? (
        <Txt variant="caption" color={status === 'error' ? colors.error : colors.gray600}>
          {helper}
        </Txt>
      ) : null}
    </View>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    wrap: { gap: space.xs },
    box: {
      minHeight: size.input,
      borderRadius: radius.input,
      backgroundColor: colors.surface,
      borderWidth: 1,
      paddingHorizontal: space.md,
      flexDirection: 'row',
      alignItems: 'center',
      gap: space.xs,
    },
    multi: { alignItems: 'flex-start', paddingVertical: space.sm },
    input: { flex: 1, ...type.bodyS, color: colors.graphite, paddingVertical: 0 },
    inputMulti: { minHeight: 72, textAlignVertical: 'top' },
  }),
);
