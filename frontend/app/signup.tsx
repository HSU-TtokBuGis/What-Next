import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { ApiError, isNetworkError } from '../src/api';
import type { Role } from '../src/api/types';
import { Button } from '../src/components/Button';
import { Chip } from '../src/components/Chip';
import { InlineBanner } from '../src/components/Feedback';
import { Icon } from '../src/components/Icon';
import { AppBar, Screen } from '../src/components/Layout';
import { FIELD_ICON_INSET, FieldIconButton, TextField } from '../src/components/TextField';
import { TextLink } from '../src/components/TextLink';
import { Txt } from '../src/components/Txt';
import { isOnline } from '../src/hooks/useNetwork';
import { useAuth } from '../src/store/auth';
import { colors, iconSize, radius, space, themedStyles, type } from '../src/theme/tokens';
import { useTheme } from '../src/theme/theme';

const ROLE_LABEL: Record<Role, string> = { EXPERT: '업무 전수자', PERFORMER: '업무 수행자' };
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const MIN_PASSWORD = 8;

/**
 * 회원가입에 적던 내용: 로그인 화면으로 돌아갔다가 다시 와도 이어서 쓰게 한다.
 * 같은 역할 · 조직으로 다시 들어왔을 때만 채우고, 가입하면 지운다.
 * 앱이 켜져 있는 동안 메모리에만 두고 휴대폰 저장소에는 쓰지 않는다 (비밀번호가 기기에 남지 않게)
 */
type SignupDraft = { key: string; name: string; email: string; password: string; confirm: string; agreed: boolean };
let draft: SignupDraft | null = null;

/**
 * 회원가입 (로그인 2단계의 [회원가입]에서 진입)
 * 역할·소속 조직은 로그인 1단계에서 고른 값을 그대로 쓰고, 이름·이메일·비밀번호만 받는다. 가입하면 바로 로그인된다.
 */
export default function SignupScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const p = useLocalSearchParams<{ role: Role; organizationId: string; organizationName: string }>();
  const { signUp } = useAuth();
  const draftKey = `${p.role}:${p.organizationId}`;
  const saved = draft?.key === draftKey ? draft : null;
  const [name, setName] = useState(saved?.name ?? '');
  const [email, setEmail] = useState(saved?.email ?? '');
  const [password, setPassword] = useState(saved?.password ?? '');
  const [confirm, setConfirm] = useState(saved?.confirm ?? '');
  const [showPw, setShowPw] = useState(false);
  const [agreed, setAgreed] = useState(saved?.agreed ?? false);
  // 적을 때마다 이어 쓰기용으로 기억한다
  useEffect(() => {
    draft = { key: draftKey, name, email, password, confirm, agreed };
  }, [draftKey, name, email, password, confirm, agreed]);
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const [emailTaken, setEmailTaken] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const touch = (k: string) => setTouched((t) => ({ ...t, [k]: true }));
  const errors = {
    name: !name.trim() ? '이름을 입력해 주세요.' : null,
    email: !EMAIL_RE.test(email.trim()) ? '이메일 주소를 확인해 주세요.' : emailTaken ? '이미 가입된 이메일이에요.' : null,
    password: password.length < MIN_PASSWORD ? `비밀번호는 ${MIN_PASSWORD}자 이상이어야 해요.` : null,
    confirm: confirm !== password ? '비밀번호가 서로 달라요.' : null,
  };
  const valid = !errors.name && !errors.email && !errors.password && !errors.confirm && agreed;
  const show = (k: keyof typeof errors) => (touched[k] ? errors[k] : null);

  const submit = async () => {
    setTouched({ name: true, email: true, password: true, confirm: true });
    if (!valid || submitting) return;
    setSubmitting(true);
    setFailure(null);
    try {
      await signUp({ name: name.trim(), email: email.trim(), password, role: p.role, organizationId: p.organizationId });
      draft = null;
      // 로그인 전 화면(로그인 · 회원가입)을 기록에서 지운 뒤 홈으로 → 홈에서 뒤로 가도 로그인 화면이 나오지 않게
      if (router.canDismiss()) router.dismissAll();
      router.replace('/');
    } catch (e) {
      if (e instanceof ApiError && e.code === 'EMAIL_TAKEN') setEmailTaken(true);
      else
        setFailure(
          // 휴대폰이 오프라인일 때만 연결 확인 안내, 서버 문제는 잠시 후 다시
          isNetworkError(e) && !(await isOnline())
            ? '네트워크 연결이 필요해요. 연결을 확인한 뒤 다시 시도해 주세요.'
            : '가입하지 못했어요. 잠시 후 다시 시도해 주세요.',
        );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Screen
      header={<AppBar title="회원가입" />}
      contentStyle={styles.content}
      gap={space.lg}
      footerStyle={styles.bottom}
      footer={
        <>
          <Button label="가입하고 시작하기" loading={submitting} loadingLabel="가입 중" disabled={!agreed} onPress={submit} />
          <View style={styles.loginRow}>
            <Txt variant="caption" color={colors.textSecondary}>
              이미 계정이 있나요?
            </Txt>
            <TextLink label="로그인" onPress={() => router.back()} />
          </View>
        </>
      }
    >
      <View style={styles.intro}>
        {p.role && p.organizationName ? <Chip label={`${ROLE_LABEL[p.role]} · ${p.organizationName}`} icon="check" tone="source" /> : null}
        <Txt variant="title">계정을 만들어요</Txt>
        <Txt variant="body" color={colors.textSecondary}>
          가입하면 바로 {p.role ? ROLE_LABEL[p.role] : ''}로 시작할 수 있어요.
        </Txt>
      </View>

      <View style={styles.fields}>
        <TextField
          label="이름"
          placeholder="이름을 입력해 주세요"
          value={name}
          onChangeText={setName}
          onBlur={() => touch('name')}
          autoComplete="name"
          status={show('name') ? 'error' : 'default'}
          helper={show('name') ?? undefined}
        />
        <TextField
          label="이메일"
          placeholder="이메일 주소를 입력해 주세요"
          keyboardType="email-address"
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="email"
          value={email}
          onChangeText={(t) => {
            setEmail(t);
            setEmailTaken(false);
          }}
          onBlur={() => touch('email')}
          status={show('email') ? 'error' : 'default'}
          helper={show('email') ?? undefined}
        />
        <TextField
          label="비밀번호"
          placeholder={`${MIN_PASSWORD}자 이상 입력해 주세요`}
          secureTextEntry={!showPw}
          autoComplete="new-password"
          value={password}
          onChangeText={setPassword}
          onBlur={() => touch('password')}
          status={show('password') ? 'error' : 'default'}
          helper={show('password') ?? `${MIN_PASSWORD}자 이상`}
          boxStyle={styles.pwBox}
          right={
            <FieldIconButton
              icon={showPw ? 'eye-off' : 'eye'}
              label={showPw ? '비밀번호 숨기기' : '비밀번호 보기'}
              onPress={() => setShowPw((v) => !v)}
            />
          }
        />
        <TextField
          label="비밀번호 확인"
          placeholder="비밀번호를 한 번 더 입력해 주세요"
          secureTextEntry={!showPw}
          autoComplete="new-password"
          value={confirm}
          onChangeText={setConfirm}
          onBlur={() => touch('confirm')}
          onSubmitEditing={submit}
          status={show('confirm') ? 'error' : confirm && !errors.confirm ? 'success' : 'default'}
          helper={show('confirm') ?? undefined}
        />
      </View>

      {/* 약관 동의: 체크 상자 24 + Body-S (상태는 체크 표시로도 보여 준다) */}
      <Pressable
        accessibilityRole="checkbox"
        accessibilityState={{ checked: agreed }}
        onPress={() => setAgreed((v) => !v)}
        style={styles.agree}
      >
        <View style={[styles.box, agreed && styles.boxOn]}>
          {agreed ? <Icon name="check" size={iconSize.inline} color={colors.onGraphite} /> : null}
        </View>
        <Txt variant="bodyS" style={styles.flex}>
          [필수] 이용약관 및 개인정보 처리방침에 동의해요.
        </Txt>
      </Pressable>

      {failure ? <InlineBanner tone={failure.startsWith('네트워크') ? 'offline' : 'error'} title={failure} /> : null}
    </Screen>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    flex: { flex: 1 },
    // 로그인과 같은 '기존 24 예외' 화면: 좌우 24
    content: { paddingHorizontal: space.lg, paddingTop: space.lg },
    bottom: { borderTopWidth: 1, borderTopColor: colors.line, paddingHorizontal: space.lg, paddingTop: space.md, gap: space.sm },
    intro: { gap: space.sm },
    fields: { gap: space.md },
    pwBox: { paddingRight: FIELD_ICON_INSET },
    // 체크 줄: 체크 상자를 글자 첫 줄(20) 높이에 맞춘다
    agree: { flexDirection: 'row', alignItems: 'flex-start', gap: space.sm, minHeight: 48, paddingVertical: space.sm },
    box: {
      width: 24,
      height: 24,
      marginTop: (type.bodyS.lineHeight - 24) / 2,
      borderRadius: radius.input / 2,
      borderWidth: 1,
      borderColor: colors.gray400,
      backgroundColor: colors.surface,
      alignItems: 'center',
      justifyContent: 'center',
    },
    boxOn: { borderColor: colors.graphite, backgroundColor: colors.graphite },
    loginRow: { flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: space.xs },
  }),
);
