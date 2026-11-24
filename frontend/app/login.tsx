import { useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { api, ApiError, isNetworkError } from '../src/api';
import { isOnline } from '../src/hooks/useNetwork';
import type { Organization, Role } from '../src/api/types';
import { Wordmark } from '../src/components/Brand';
import { Button } from '../src/components/Button';
import { Chip } from '../src/components/Chip';
import { IconButton, Screen } from '../src/components/Layout';
import { Icon, IconName } from '../src/components/Icon';
import { FIELD_ICON_INSET, FieldIconButton, TextField } from '../src/components/TextField';
import { TextLink } from '../src/components/TextLink';
import { Txt } from '../src/components/Txt';
import { useAuth } from '../src/store/auth';
import { colors, iconSize, radius, size, space, themedStyles, type } from '../src/theme/tokens';
import { useTheme } from '../src/theme/theme';

const ROLES: { role: Role; title: string; desc: string; icon: IconName }[] = [
  { role: 'EXPERT', title: '업무 전수자', desc: '작업을 기록하고 AI 초안을 검토해요', icon: 'video' },
  { role: 'PERFORMER', title: '업무 수행자', desc: '단계별 가이드를 보며 작업해요', icon: 'maximize' },
];
const ROLE_LABEL: Record<Role, string> = { EXPERT: '업무 전수자', PERFORMER: '업무 수행자' };

/** 로그인 상태 박스: 로딩 · 실패 · 역할 불일치 · 네트워크 · 서버 (없으면 기본 안내) */
type Status =
  { kind: 'loading' } | { kind: 'failed' } | { kind: 'role'; accountRole: string } | { kind: 'network' } | { kind: 'server' } | null;

/**
 * 연결 오류의 원인 구분: 휴대폰이 오프라인이면 'network'(Wi-Fi·데이터 확인),
 * 온라인인데 서버에 닿지 않거나 서버가 오류를 주면 'server'(잠시 후 다시 · 관리자 문의)
 */
async function connectionKind(e: unknown): Promise<'network' | 'server'> {
  if (isNetworkError(e) && !(await isOnline())) return 'network';
  return 'server';
}

/** 로그인(2/2)에서 적던 이메일: 역할 선택으로 돌아갔다가 다시 와도 이어서 쓰게 (앱이 켜져 있는 동안만, 휴대폰에 저장하지 않음) */
let rememberedEmail = '';

type LoginParams = { step?: string; role?: string; orgId?: string; orgName?: string };

/**
 * S-01 역할·소속 선택(1/2) → 로그인(2/2).
 * 로그인(2/2)은 같은 화면을 한 장 더 쌓아(step=2) 연다 → 왼쪽 위 ← 와 아이폰 스와이프 뒤로가기 · 안드로이드 뒤로가기가
 * 모두 역할·소속 선택(1/2)으로 돌아가고, 1단계에서 고른 역할 · 조직 코드는 그대로 남아 있다.
 */
export default function LoginScreen() {
  // 테마(라이트·다크)가 바뀌면 이 화면을 새 색으로 다시 그린다
  useTheme();
  const { signIn } = useAuth();
  const params = useLocalSearchParams<LoginParams>();
  const paramRole = params.role === 'EXPERT' || params.role === 'PERFORMER' ? params.role : null;
  const step: 1 | 2 = params.step === '2' && paramRole && params.orgId ? 2 : 1;

  // 1단계: 역할 · 소속 (2단계 화면은 1단계가 넘겨준 값으로 시작)
  const [role, setRole] = useState<Role | null>(step === 2 ? paramRole : null);
  const [orgCode, setOrgCode] = useState('');
  const [org, setOrg] = useState<Organization | null>(
    step === 2 && params.orgId ? { id: params.orgId, name: params.orgName ?? params.orgId } : null,
  );
  const [orgError, setOrgError] = useState<string | null>(null);
  const [verifying, setVerifying] = useState(false);

  // 2단계: 로그인
  const [email, setEmailState] = useState(rememberedEmail);
  const setEmail = (t: string) => {
    rememberedEmail = t;
    setEmailState(t);
  };
  const [password, setPassword] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [status, setStatus] = useState<Status>(null);

  /** 1단계 [다음]: 로그인(2/2)을 한 장 더 쌓는다 */
  const goLogin = () => {
    if (!role || !org) return;
    router.push({ pathname: '/login', params: { step: '2', role, orgId: org.id, orgName: org.name } });
  };
  /** 2단계 ← · [역할 다시 선택]: 역할·소속 선택(1/2)으로 */
  const backToRoles = () => (router.canGoBack() ? router.back() : router.replace('/login'));

  const verifyOrg = async () => {
    if (!orgCode.trim() || verifying) return;
    setVerifying(true);
    setOrgError(null);
    try {
      setOrg(await api.verifyOrganization(orgCode));
    } catch (e) {
      setOrg(null);
      if (e instanceof ApiError && (e.code === 'INVALID_ORG_CODE' || e.code === 'NOT_FOUND')) {
        setOrgError('코드를 찾을 수 없어요. 다시 확인해 주세요.');
      } else if ((await connectionKind(e)) === 'network') {
        setOrgError('네트워크 연결이 필요해요. 연결을 확인해 주세요.');
      } else {
        setOrgError('지금은 코드를 확인할 수 없어요. 잠시 후 다시 시도해 주세요.');
      }
    } finally {
      setVerifying(false);
    }
  };

  const submit = async () => {
    if (!role || !org || status?.kind === 'loading') return;
    setStatus({ kind: 'loading' });
    try {
      await signIn({ email: email.trim(), password, role, organizationId: org.id });
      // 로그인 전 화면(로그인 · 회원가입)을 기록에서 지운 뒤 홈으로 → 홈에서 뒤로 가도 로그인 화면이 나오지 않게
      if (router.canDismiss()) router.dismissAll();
      router.replace('/');
    } catch (e) {
      if (e instanceof ApiError && e.code === 'ROLE_MISMATCH') {
        setStatus({ kind: 'role', accountRole: role === 'EXPERT' ? ROLE_LABEL.PERFORMER : ROLE_LABEL.EXPERT });
      } else if (e instanceof ApiError && (e.code === 'INVALID_CREDENTIALS' || e.status === 401)) {
        setStatus({ kind: 'failed' });
      } else {
        // 오프라인이면 연결 확인, 서버 오류·서버 주소 문제면 '서버에 연결하지 못했어요'
        setStatus({ kind: await connectionKind(e) });
      }
    }
  };

  // ── 1단계: 역할·소속 선택 ── (Figma 역할·소속 선택 · 완료)
  if (step === 1) {
    return (
      <Screen
        header={
          <View style={styles.brandRow}>
            <Wordmark />
            <StepProgress current={1} />
          </View>
        }
        contentStyle={styles.setup}
        gap={space.md}
        footerStyle={styles.bottom}
        footer={
          <>
            <Button label="다음" disabled={!role || !org} onPress={goLogin} />
            <Txt variant="caption" color={colors.textSecondary} center>
              계속하면 이용약관 및 개인정보 처리방침에 동의해요.
            </Txt>
          </>
        }
      >
        <View style={styles.intro}>
          <View>
            <Txt variant="display">장비 앞에서,</Txt>
            <View style={styles.headlineRow}>
              <Txt variant="display">다음 단계를</Txt>
              <View style={styles.underline}>
                <Txt variant="display">바로</Txt>
              </View>
            </View>
          </View>
          <Txt variant="body" color={colors.textSecondary}>
            선임이 남긴 작업 영상이{'\n'}단계별 가이드가 돼요.
          </Txt>
        </View>

        <View style={styles.group}>
          <View style={styles.sectionLabel}>
            <Txt variant="bodyStrong">어떤 역할로 시작할까요?</Txt>
            <Txt variant="caption" color={colors.textSecondary}>
              하나 선택
            </Txt>
          </View>
          {/* 역할 카드 두 개를 나란히: 카드 안은 아이콘 → 제목 → 설명을 세로로 */}
          <View style={styles.roleRow}>
            {ROLES.map((r) => (
              <RoleCard key={r.role} {...r} selected={role === r.role} onPress={() => setRole(r.role)} />
            ))}
          </View>
        </View>

        {/* 조직 코드: Design System Input(H52) + 오른쪽 [확인] */}
        <View style={styles.group}>
          <TextField
            label="소속 조직 코드"
            value={orgCode}
            onChangeText={(t) => {
              setOrgCode(t);
              setOrg(null);
              setOrgError(null);
            }}
            placeholder="예: HSU-LAB01"
            autoCapitalize="characters"
            autoCorrect={false}
            returnKeyType="done"
            onSubmitEditing={verifyOrg}
            status={orgError ? 'error' : org ? 'success' : 'default'}
            boxStyle={styles.orgBox}
            right={
              <Pressable
                onPress={verifyOrg}
                disabled={!orgCode.trim() || verifying}
                accessibilityRole="button"
                accessibilityLabel="조직 코드 확인"
                style={({ pressed }) => [styles.verifyBtn, pressed && { backgroundColor: colors.lime100 }]}
              >
                {verifying ? (
                  <ActivityIndicator size="small" color={colors.lime800} />
                ) : (
                  <Txt variant="bodySMedium" color={colors.lime800}>
                    확인
                  </Txt>
                )}
              </Pressable>
            }
          />
          {org ? (
            <View style={styles.verified}>
              <Txt variant="bodyStrong">{org.name}</Txt>
              <Chip label="확인됨" icon="check" tone="source" />
            </View>
          ) : orgError ? (
            <Txt variant="caption" color={colors.error}>
              {orgError}
            </Txt>
          ) : (
            <Txt variant="caption" color={colors.textSecondary}>
              관리자에게 받은 조직 코드를 입력해 주세요.
            </Txt>
          )}
        </View>
      </Screen>
    );
  }

  // ── 2단계: 로그인 ── (Figma 로그인 · 로그인 실패)
  const loading = status?.kind === 'loading';
  const fieldError = status?.kind === 'failed' ? 'error' : 'default';
  const title =
    status?.kind === 'loading'
      ? '계정을 확인하고 있어요'
      : status?.kind === 'failed'
        ? '로그인 정보를 확인해 주세요'
        : status?.kind === 'role'
          ? `이 계정은 ${status.accountRole} 계정이에요`
          : status?.kind === 'server'
            ? '서버에 연결하지 못했어요'
            : '네트워크 연결이 필요해요';
  const guide =
    status?.kind === 'loading'
      ? '잠시만 기다려 주세요.'
      : status?.kind === 'failed'
        ? '이메일 또는 비밀번호가 올바르지 않아요.'
        : status?.kind === 'role'
          ? '선택한 역할과 계정의 역할이 달라요.'
          : status?.kind === 'server'
            ? '잠시 후 다시 시도해 주세요. 계속되면 관리자에게 알려 주세요.'
            : 'Wi-Fi 또는 모바일 데이터 연결을 확인한 뒤 다시 시도해 주세요.';

  return (
    <Screen
      header={
        <View style={styles.nav}>
          <IconButton icon="arrow-left" label="뒤로 가기" onPress={backToRoles} />
          <StepProgress current={2} />
        </View>
      }
      contentStyle={styles.loginContent}
      footerStyle={styles.bottom}
      footer={
        <>
          <Button
            label={status?.kind === 'network' || status?.kind === 'server' ? '다시 시도' : '로그인'}
            onPress={submit}
            loading={loading}
            loadingLabel="로그인 중"
            disabled={!email || !password}
          />
          <View style={styles.signupRow}>
            <Txt variant="caption" color={colors.textSecondary}>
              아직 계정이 없나요?
            </Txt>
            <TextLink
              label="회원가입"
              onPress={() =>
                role && org
                  ? router.push({ pathname: '/signup', params: { role, organizationId: org.id, organizationName: org.name } })
                  : backToRoles()
              }
            />
          </View>
        </>
      }
    >
      <View style={styles.introLogin}>
        <Chip label={`${role ? ROLE_LABEL[role] : ''} · ${org?.name ?? ''}`} icon="check" tone="source" />
        <Txt variant="title">이어서 시작해 볼까요?</Txt>
        <Txt variant="body" color={colors.textSecondary}>
          내 계정으로 로그인하고{'\n'}현장의 다음 단계를 확인하세요.
        </Txt>
      </View>

      <View style={styles.credentials}>
        <TextField
          label="이메일"
          placeholder="이메일 주소를 입력해 주세요"
          keyboardType="email-address"
          autoCapitalize="none"
          autoCorrect={false}
          value={email}
          onChangeText={setEmail}
          status={fieldError}
        />
        <TextField
          label="비밀번호"
          placeholder="비밀번호를 입력해 주세요"
          secureTextEntry={!showPw}
          value={password}
          onChangeText={setPassword}
          onSubmitEditing={submit}
          status={fieldError}
          boxStyle={styles.pwBox}
          right={
            <FieldIconButton
              icon={showPw ? 'eye-off' : 'eye'}
              label={showPw ? '비밀번호 숨기기' : '비밀번호 보기'}
              onPress={() => setShowPw((v) => !v)}
            />
          }
        />
      </View>

      {status ? (
        // 상태 안내: 오류 패턴 B(인라인 카드) 모양 · lime50 · line 1px · 모서리 12 · 안쪽 16 · 간격 8
        <View style={styles.status}>
          {/* 아이콘 20을 제목(Body-Strong 24) 첫 줄 높이 안에 가운데로 */}
          <View style={styles.statusRow}>
            <View style={styles.statusIcon}>
              {status.kind === 'loading' ? (
                <ActivityIndicator size="small" color={colors.gray700} />
              ) : (
                <Icon name={status.kind === 'network' ? 'wifi-off' : 'alert-circle'} size={iconSize.sm} color={colors.error} />
              )}
            </View>
            <Txt variant="bodyStrong" style={{ flex: 1 }}>
              {title}
            </Txt>
          </View>
          <Txt variant="caption" color={colors.textSecondary}>
            {guide}
          </Txt>
          {status.kind === 'role' ? (
            <TextLink
              label="역할 다시 선택"
              onPress={() => {
                setStatus(null);
                backToRoles();
              }}
            />
          ) : null}
        </View>
      ) : (
        <Txt variant="caption" color={colors.textSecondary}>
          소속 조직의 계정으로 로그인해 주세요.
        </Txt>
      )}
    </Screen>
  );
}

/** 단계 표시: 16×4 막대 두 개(간격 4) + Caption '1/2' (간격 8) */
function StepProgress({ current }: { current: 1 | 2 }) {
  return (
    <View style={styles.progress} accessibilityLabel={`${current}/2 단계`}>
      <View style={styles.marks}>
        {[1, 2].map((i) => (
          <View key={i} style={[styles.progressMark, i <= current && { backgroundColor: colors.lime600 }]} />
        ))}
      </View>
      <Txt variant="caption">{current}/2</Txt>
    </View>
  );
}

/**
 * 역할 선택 카드 (세로형): 아이콘 상자 · 오른쪽 위 '선택됨' → 제목 → 설명.
 * 선택되면 테두리 graphite 2 · 바탕 lime100 · 아이콘 상자 채움 — 색만이 아니라 '선택됨' 글자로도 상태를 보여 준다.
 */
function RoleCard({
  title,
  desc,
  icon,
  selected,
  onPress,
}: {
  title: string;
  desc: string;
  icon: IconName;
  selected: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      accessibilityRole="radio"
      accessibilityState={{ selected }}
      accessibilityLabel={`${title}, ${desc}`}
      onPress={onPress}
      style={({ pressed }) => [styles.roleCard, selected && styles.roleCardOn, pressed && !selected && { backgroundColor: colors.lime50 }]}
    >
      <View style={styles.roleTop}>
        <View style={[styles.roleIcon, selected && styles.roleIconOn]}>
          <Icon name={icon} size={iconSize.sm} color={selected ? colors.onGraphite : colors.textSecondary} />
        </View>
        {selected ? <Txt variant="caption">선택됨</Txt> : null}
      </View>
      <View style={styles.roleText}>
        <Txt variant="bodyStrong">{title}</Txt>
        <Txt variant="caption" color={colors.textSecondary}>
          {desc}
        </Txt>
      </View>
    </Pressable>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    // 로그인은 Design System의 '기존 24 예외' 화면: 좌우 24
    brandRow: {
      height: size.appBar,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      paddingHorizontal: space.lg,
    },
    setup: { paddingHorizontal: space.lg, paddingTop: space.xs },
    intro: { gap: space.sm },
    headlineRow: { flexDirection: 'row', alignItems: 'center', gap: space.xs, flexWrap: 'wrap' },
    underline: { borderBottomWidth: 2, borderBottomColor: colors.lime200 },
    group: { gap: space.xs },
    roleRow: { flexDirection: 'row', gap: space.sm },
    roleCard: {
      flex: 1,
      gap: space.md,
      padding: space.md,
      borderRadius: radius.card,
      borderWidth: 1,
      borderColor: colors.line,
      backgroundColor: colors.surface,
    },
    roleCardOn: { borderWidth: 2, borderColor: colors.graphite, backgroundColor: colors.lime100, padding: space.md - 1 },
    roleTop: { flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between' },
    roleIcon: {
      width: size.touch - space.xs,
      height: size.touch - space.xs,
      borderRadius: radius.input,
      backgroundColor: colors.lime50,
      alignItems: 'center',
      justifyContent: 'center',
    },
    roleIconOn: { backgroundColor: colors.graphite },
    roleText: { gap: space.xxs },
    sectionLabel: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
    orgBox: { paddingRight: space.xxs },
    verifyBtn: {
      width: size.button,
      height: size.touch - space.xxs,
      borderRadius: radius.input,
      backgroundColor: colors.lime50,
      alignItems: 'center',
      justifyContent: 'center',
    },
    verified: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
    // 하단 고정 동작: 위 구분선 · 위 16 / 좌우 24 · 간격 12
    bottom: { borderTopWidth: 1, borderTopColor: colors.line, paddingHorizontal: space.lg, paddingTop: space.md, gap: space.sm },
    // 2단계 헤더 H56: 뒤로 아이콘 버튼 · 오른쪽 단계 표시
    nav: {
      height: size.appBar,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      paddingLeft: space.xs,
      paddingRight: space.lg,
    },
    loginContent: { paddingHorizontal: space.lg, paddingTop: space.lg },
    introLogin: { gap: space.sm },
    credentials: { gap: space.md },
    pwBox: { paddingRight: FIELD_ICON_INSET },
    status: {
      padding: space.md,
      gap: space.xs,
      borderRadius: radius.card,
      backgroundColor: colors.lime50,
      borderWidth: 1,
      borderColor: colors.line,
    },
    statusRow: { flexDirection: 'row', alignItems: 'flex-start', gap: space.xs },
    statusIcon: { width: iconSize.sm, height: type.bodyStrong.lineHeight, alignItems: 'center', justifyContent: 'center' },
    signupRow: { flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: space.xs },
    progress: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
    marks: { flexDirection: 'row', gap: space.xxs },
    progressMark: { width: 16, height: 4, borderRadius: radius.pill, backgroundColor: colors.line },
  }),
);
