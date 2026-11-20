import { Text, TextProps, StyleSheet } from 'react-native';
import { colors, type } from '../theme/tokens';

export type TxtVariant = keyof typeof type;

type Props = TextProps & {
  variant?: TxtVariant;
  color?: string;
  center?: boolean;
};

/** 디자인 시스템 Text Style을 적용한 기본 텍스트. 크기는 sp처럼 시스템 글자 크기를 따른다. */
export function Txt({ variant = 'body', color = colors.graphite, center, style, ...rest }: Props) {
  return (
    <Text
      {...rest}
      style={[type[variant], { color }, center && styles.center, style]}
      maxFontSizeMultiplier={1.6}
    />
  );
}

const styles = StyleSheet.create({
  center: { textAlign: 'center' },
});
