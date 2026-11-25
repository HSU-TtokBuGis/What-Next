import { useEffect, useRef, useState } from 'react';
import { Image, Pressable, StyleSheet, View } from 'react-native';
import { useEvent, useEventListener } from 'expo';
import { useVideoPlayer, VideoView } from 'expo-video';
import type { LessonCheckState, LessonVerifyResult, Step, TargetBox } from '../../api/types';
import { formatDuration } from '../../lib/labels';
import { colors, iconSize, radius, size, space, themedStyles } from '../../theme/tokens';
import { Button } from '../Button';
import { Chip } from '../Chip';
import { Sheet } from '../Feedback';
import { Icon, IconLabel } from '../Icon';
import { Txt } from '../Txt';

export type LessonPhase = 'learn' | 'try' | 'pass';

/**
 * 레슨 진행 막대: 단계 수만큼 칸. 지난 단계는 꽉 차고, 현재 단계는 배우기→해보기→통과에 따라 채워진다.
 * (Figma [NEW] 컴포넌트 '레슨 진행 막대' State=배우기/해보기/통과/마지막)
 */
export function LessonProgress({ total, index, phase }: { total: number; index: number; phase: LessonPhase; dark?: boolean }) {
  // Figma: 칸 H8 · 간격 4 · 바탕 line · 채움 lime600 (라이트·카메라 위 동일). 배우기 1/3 · 해보기 2/3 · 통과 전체
  const fill = phase === 'learn' ? 1 / 3 : phase === 'try' ? 2 / 3 : 1;
  const on = colors.lime600;
  const off = colors.line;
  return (
    <View style={styles.lp} accessibilityLabel={`${total}단계 중 ${index + 1}단계`}>
      {Array.from({ length: total }).map((_, i) => (
        <View key={i} style={[styles.lpSeg, { backgroundColor: off }]}>
          <View style={{ width: `${i < index ? 100 : i === index ? fill * 100 : 0}%`, height: '100%', backgroundColor: on }} />
        </View>
      ))}
    </View>
  );
}

/** 상단 북마크 버튼 — 아이콘 16 + Caption (간격 4). 상태는 색만이 아니라 문구('북마크됨')와 채운 아이콘으로도 보여 준다 */
export function BookmarkButton({ on, onPress, dark }: { on: boolean; onPress: () => void; dark?: boolean }) {
  const fg = dark ? (on ? colors.lime : colors.white) : on ? colors.success : colors.lime800;
  return (
    <Pressable
      onPress={onPress}
      hitSlop={space.sm}
      style={styles.bookmark}
      accessibilityRole="button"
      accessibilityState={{ selected: on }}
      accessibilityLabel={on ? '북마크 해제' : '이 단계 북마크'}
    >
      <IconLabel icon="bookmark" iconFilled={on} label={on ? '북마크됨' : '북마크'} color={fg} />
    </Pressable>
  );
}

/** 배우기: 전수자 영상 구간 → 없으면 사진 대체(시작 전/완료) → 둘 다 없으면 영상 자리 */
export function DemoMedia({ step }: { step: Step }) {
  // '전수자 시연' 표시는 영상을 가리지 않게 영상 위 Caption으로 (사진 대체와 같은 자리)
  if (step.clip?.url) {
    return (
      <View style={styles.stack}>
        <Txt variant="caption" color={colors.textSecondary}>
          전수자 시연 · {formatDuration(step.clip.startSec)}~{formatDuration(step.clip.endSec)}
        </Txt>
        {/* 단계마다 새 플레이어 (영상 주소를 바꿔 끼우면 웹에서 재생 요청이 끊겨 오류가 난다) */}
        <ClipPlayer key={step.clip.url} url={step.clip.url} />
      </View>
    );
  }
  if (step.beforeImageUrl || step.afterImageUrl) {
    // 사진 대체: 안내 Caption → 사진 비교 두 열(간격 16) → '시작 전 → 완료'
    return (
      <View style={styles.stack}>
        <Txt variant="caption" color={colors.textSecondary}>
          시연 영상이 없어요 · 사진을 보고 따라 해요
        </Txt>
        <View style={styles.compare}>
          <Photo uri={step.beforeImageUrl} chip="시작 전" height={168} />
          <Photo uri={step.afterImageUrl} chip="완료" height={168} />
        </View>
        <View style={styles.inlineRow}>
          <Txt variant="caption" color={colors.lime800}>
            시작 전
          </Txt>
          <Icon name="arrow-right" size={iconSize.inline} color={colors.lime800} />
          <Txt variant="caption" color={colors.lime800}>
            완료
          </Txt>
        </View>
      </View>
    );
  }
  return (
    <View style={styles.stack}>
      <Txt variant="caption" color={colors.textSecondary}>
        전수자 시연
      </Txt>
      <View style={styles.media}>
        <View style={styles.playBtn}>
          <Icon name="play" color={colors.white} />
        </View>
        <Txt variant="caption" color={colors.gray300} style={styles.mediaHint}>
          {step.clip ? `전수자 영상 ${step.clip.startSec}~${step.clip.endSec}초` : '전수자 영상이 연결되면 여기서 재생돼요'}
        </Txt>
      </View>
    </View>
  );
}

function Photo({ uri, chip, height = 128 }: { uri: string | null; chip?: string; height?: number }) {
  return (
    // minHeight: 세로로 쌓인 칸(결과 시트) 안에서도 flex 때문에 높이가 0이 되지 않게
    <View style={[styles.photo, { height, minHeight: height }]}>
      {uri ? <Image source={{ uri }} style={StyleSheet.absoluteFill} resizeMode="cover" /> : <Icon name="image" color={colors.gray400} />}
      {chip ? <Chip label={chip} tone="source" style={styles.photoChip} /> : null}
    </View>
  );
}

/**
 * 전수자 시연 구간 재생 — 시연 영상 H216 · graphite · 모서리 12
 * AI 서버가 구간만 잘라 준 mp4(최대 20초)라 처음부터 끝까지 재생한다. start·end를 주면 그 안에서만 재생한다.
 * 가운데 재생 아이콘 버튼(56) · 아래 '다시 보기' · '소리 켜기' (영상 위에는 칩을 올리지 않는다 — '전수자 시연'은 영상 밖에 표시)
 * 재생 중에는 가운데 버튼을 숨겨 영상을 가리지 않고, 영상을 누르면 일시 정지 → 버튼이 다시 보인다.
 */
export function ClipPlayer({
  url,
  start = 0,
  end = Infinity,
  height = 216,
}: {
  url: string;
  start?: number;
  end?: number;
  height?: number;
}) {
  const [muted, setMuted] = useState(true);
  const [duration, setDuration] = useState(0);
  const player = useVideoPlayer(url, (p) => {
    p.loop = false;
    p.muted = true;
  });
  // 실제 재생 상태를 플레이어에서 받는다 (영상 끝·재생 실패 때도 버튼이 맞게 바뀜)
  const { isPlaying } = useEvent(player, 'playingChange', { isPlaying: player.playing });
  useEventListener(player, 'sourceLoad', (e) => setDuration(e.duration));

  // 구간이 영상 길이를 벗어나면(영상이 짧을 때) 영상 전체를, 끝이 길이를 넘으면 영상 끝까지 재생한다
  const clipStart = duration > 0 && start >= duration ? 0 : start;
  const clipEnd = duration > 0 ? (start >= duration ? duration : Math.min(end, duration)) : end;
  // 길이를 아직 모르면(불러오는 중) 끝에서 멈추지 않는다
  const clip = useRef({ start: clipStart, end: clipEnd });
  clip.current = { start: clipStart, end: clipEnd };

  useEffect(() => {
    player.currentTime = clipStart;
  }, [player, clipStart]);

  useEffect(() => {
    const id = setInterval(() => {
      if (player.playing && Number.isFinite(clip.current.end) && player.currentTime >= clip.current.end - 0.05) {
        player.pause();
        player.currentTime = clip.current.start;
      }
    }, 250);
    return () => clearInterval(id);
  }, [player]);

  const play = () => {
    // 구간 끝(또는 영상 끝)에 멈춰 있으면 구간 처음부터
    const t = player.currentTime;
    if (t < clip.current.start || (Number.isFinite(clip.current.end) && t >= clip.current.end - 0.1))
      player.currentTime = clip.current.start;
    player.play();
  };
  const toggle = () => (isPlaying ? player.pause() : play());
  const replay = () => {
    player.currentTime = clip.current.start;
    player.play();
  };
  const toggleSound = () => {
    player.muted = !muted;
    setMuted(!muted);
  };

  return (
    <View style={[styles.media, { height }]}>
      {/* 가로·세로 영상 모두 잘리지 않게 contain — 남는 부분은 graphite 바탕 (Figma 전수자 시연 · 세로 영상) */}
      <VideoView player={player} style={StyleSheet.absoluteFill} nativeControls={false} contentFit="contain" />
      {/* 영상 전체가 누를 수 있는 영역: 재생 중이면 일시 정지, 멈춰 있으면 재생 */}
      <Pressable
        onPress={toggle}
        style={StyleSheet.absoluteFill}
        accessibilityRole="button"
        accessibilityLabel={isPlaying ? '일시 정지' : '재생'}
      />
      {/* 아이콘 전용 버튼: 56 원형 · 아이콘 24 — 멈춰 있을 때만 보인다 */}
      {isPlaying ? null : (
        <Pressable
          onPress={play}
          style={({ pressed }) => [styles.playBtn, pressed && { backgroundColor: colors.inkSoft }]}
          accessibilityRole="button"
          accessibilityLabel="재생"
        >
          <Icon name="play" color={colors.white} />
        </Pressable>
      )}
      <Pressable onPress={replay} style={[styles.mediaCtl, { left: space.sm }]} accessibilityRole="button" hitSlop={space.xs}>
        <IconLabel icon="rotate-ccw" label="다시 보기" color={colors.white} />
      </Pressable>
      <Pressable onPress={toggleSound} style={[styles.mediaCtl, { right: space.sm }]} accessibilityRole="button" hitSlop={space.xs}>
        <IconLabel icon={muted ? 'volume-x' : 'volume-2'} label={muted ? '소리 켜기' : '소리 끄기'} color={colors.white} />
      </Pressable>
    </View>
  );
}

/** 배우기의 '이렇게 되면 완료' 카드 — Figma lime100 · 모서리 12 · 안쪽 16 · 썸네일 62 · Body-Strong + Caption (lime800) */
export function DoneWhenCard({ step }: { step: Step }) {
  if (!step.visualCheck.expectedState) return null;
  return (
    <View style={styles.doneWhen}>
      <View style={styles.thumb}>
        {step.afterImageUrl ? (
          <Image source={{ uri: step.afterImageUrl }} style={StyleSheet.absoluteFill} resizeMode="cover" />
        ) : (
          <Icon name="check-square" color={colors.lime800} />
        )}
      </View>
      <View style={{ flex: 1, gap: space.xs }}>
        <Txt variant="bodyStrong" color={colors.lime800}>
          이렇게 되면 완료
        </Txt>
        <Txt variant="caption" color={colors.lime800}>
          {step.visualCheck.expectedState}
        </Txt>
      </View>
    </View>
  );
}

/** 배우기의 주의 카드 — Figma 흰 바탕 · 모서리 12 · 안쪽 16 · Caption lime800 두 줄(간격 8) */
export function WarningCard({ label, text }: { label: string; text: string }) {
  return (
    <View style={styles.warnCard}>
      <Txt variant="caption" color={colors.lime800}>
        {label}
      </Txt>
      <Txt variant="caption" color={colors.lime800}>
        {text}
      </Txt>
    </View>
  );
}

/** 해보기 상단의 흰 단계 카드 — Figma H84 · 안쪽 16 · 지시문 Heading · 완료 장면 66×52 */
export function TryStepCard({ title, thumb }: { title: string; thumb: string | null }) {
  return (
    <View style={styles.stepCard}>
      <Txt variant="heading" style={{ flex: 1 }} numberOfLines={2}>
        {title}
      </Txt>
      <View style={styles.stepThumb}>
        {thumb ? (
          <Image source={{ uri: thumb }} style={StyleSheet.absoluteFill} resizeMode="cover" />
        ) : (
          <Icon name="image" size={iconSize.sm} color={colors.gray400} />
        )}
      </View>
    </View>
  );
}

/**
 * 해보기 '여기' 표시: 형광 라임 칩 + 대상 물체 영역 (1px · 모서리 12).
 * 칩 글자는 전수자가 정한 Visual Target(예: '레버')이 있으면 그 이름, 없으면 '여기'.
 * 지금은 화면 가운데 고정 — 서버가 대상 위치를 주면 그 자리로 옮긴다.
 */
export function TargetMarker({ label }: { label?: string | null }) {
  return (
    <View style={styles.target} pointerEvents="none">
      <View style={styles.hereChip}>
        <Txt variant="caption" color={colors.targetFg} center numberOfLines={1}>
          {label?.trim() || '여기'}
        </Txt>
      </View>
      <View style={styles.targetBox} />
    </View>
  );
}

/**
 * Visual Target 표시 (기능명세서: Overlay UI · 좌표 변환)
 * 서버가 준 위치(보낸 프레임 기준 비율 0~1)를 카메라 화면 좌표로 바꿔 상자 + 이름 칩을 그린다.
 * 카메라 미리보기는 화면을 꽉 채우도록(cover) 잘려 보이므로 같은 비율로 키우고 가운데 정렬한 만큼 옮긴다.
 */
export function TargetOverlay({
  box,
  frame,
  screen,
  label,
}: {
  box: TargetBox;
  frame: { w: number; h: number } | null;
  screen: { w: number; h: number };
  label?: string | null;
}) {
  const fw = frame?.w ?? screen.w;
  const fh = frame?.h ?? screen.h;
  const scale = Math.max(screen.w / fw, screen.h / fh);
  const dx = (screen.w - fw * scale) / 2;
  const dy = (screen.h - fh * scale) / 2;
  const left = dx + box.x * fw * scale;
  const top = dy + box.y * fh * scale;
  const width = Math.max(box.width * fw * scale, 24);
  const height = Math.max(box.height * fh * scale, 24);
  return (
    <View
      style={[StyleSheet.absoluteFill, { overflow: 'hidden' }]}
      pointerEvents="none"
      accessibilityLabel={`${label?.trim() || '대상'} 위치 표시`}
    >
      {/* 이름 칩이 화면 밖으로 넘치지 않게: 상자가 오른쪽에 있으면 칩을 상자 오른쪽 끝에 맞춘다 */}
      <View
        style={[
          styles.hereChip,
          styles.overlayChip,
          left + width / 2 > screen.w / 2
            ? { right: Math.max(screen.w - (left + width), space.xs), alignSelf: 'auto' }
            : { left: Math.max(left, space.xs) },
          { top: Math.max(top - size.chipTall - space.xxs, 0) },
        ]}
      >
        <Txt variant="caption" color={colors.targetFg} center numberOfLines={1}>
          {label?.trim() || '여기'}
        </Txt>
      </View>
      <View style={[styles.targetBox, styles.overlayBox, { left, top, width, height }]} />
    </View>
  );
}

/**
 * Visual Target 방향 안내 (기능명세서: Box · Arrow · Label 중 Arrow)
 * AI가 '대상이 화면 밖'(OUT_OF_VIEW)이라고 하면, 마지막으로 찾은 위치 쪽 화면 가장자리에 화살표 + 이름을 띄워
 * 어느 쪽으로 카메라를 돌리면 되는지 알려 준다. 마지막 위치가 화면 가운데 근처면 방향이 의미 없어서 띄우지 않는다.
 */
export function TargetDirection({
  box,
  frame,
  screen,
  label,
}: {
  box: TargetBox;
  frame: { w: number; h: number } | null;
  screen: { w: number; h: number };
  label?: string | null;
}) {
  // TargetOverlay와 같은 좌표 변환(cover)으로 마지막 대상의 가운데를 화면 좌표로
  const fw = frame?.w ?? screen.w;
  const fh = frame?.h ?? screen.h;
  const scale = Math.max(screen.w / fw, screen.h / fh);
  const tx = (screen.w - fw * scale) / 2 + (box.x + box.width / 2) * fw * scale;
  const ty = (screen.h - fh * scale) / 2 + (box.y + box.height / 2) * fh * scale;

  // 화살표가 놓일 수 있는 영역: 위 단계 카드와 아래 상태·버튼을 피한 카메라 가운데 부분
  const left = 44;
  const right = screen.w - 44;
  const top = screen.h * 0.36;
  const bottom = screen.h * 0.7;
  const cx = screen.w / 2;
  const cy = (top + bottom) / 2;
  const vx = tx - cx;
  const vy = ty - cy;
  if (Math.hypot(vx, vy) < Math.min(screen.w, screen.h) * 0.12) return null;

  // 가운데에서 대상 쪽으로 뻗은 선이 영역 가장자리와 만나는 곳에 화살표
  const sx = vx === 0 ? Infinity : (vx > 0 ? right - cx : cx - left) / Math.abs(vx);
  const sy = vy === 0 ? Infinity : (vy > 0 ? bottom - cy : cy - top) / Math.abs(vy);
  const t = Math.min(sx, sy);
  const ax = cx + vx * t;
  const ay = cy + vy * t;
  const deg = (Math.atan2(vy, vx) * 180) / Math.PI;
  const side = Math.abs(vx) >= Math.abs(vy) ? (vx > 0 ? '오른쪽' : '왼쪽') : vy > 0 ? '아래쪽' : '위쪽';
  const name = label?.trim() || '대상';
  const ARROW = size.touch;

  return (
    <View
      style={StyleSheet.absoluteFill}
      pointerEvents="none"
      accessible
      accessibilityLabel={`${name}이 화면 ${side}에 있어요. 카메라를 ${side}으로 돌려 주세요`}
    >
      <View style={[styles.dirArrow, { left: ax - ARROW / 2, top: ay - ARROW / 2, transform: [{ rotate: `${deg}deg` }] }]}>
        <Icon name="arrow-right" color={colors.targetFg} />
      </View>
      {/* 이름 칩: 화살표 안쪽(화면 가운데 쪽)에 */}
      <View
        style={[
          styles.hereChip,
          styles.overlayChip,
          {
            top: ay + (vy > 0 ? -ARROW / 2 - size.chipTall - space.xxs : ARROW / 2 + space.xxs),
            ...(vx >= 0 ? { right: Math.max(screen.w - ax - ARROW / 2, space.xs) } : { left: Math.max(ax - ARROW / 2, space.xs) }),
          },
        ]}
      >
        <Txt variant="caption" color={colors.targetFg} center numberOfLines={1}>
          {name} · {side}
        </Txt>
      </View>
    </View>
  );
}

/**
 * 해보기(카메라) 화면의 주의사항·Expert Tip: 한 줄 요약 → 누르면 펼침 (카메라를 덜 가리게)
 * 흰 카드 · 모서리 12 · 안쪽 12 · Caption lime800, 오른쪽 펼침 아이콘 20
 */
export function TryNotes({ warning, tip }: { warning: string | null; tip: string | null }) {
  const [open, setOpen] = useState(false);
  if (!warning && !tip) return null;
  const summary = warning ? `주의 · ${warning}` : `TIP · ${tip}`;
  return (
    <Pressable
      onPress={() => setOpen((v) => !v)}
      accessibilityRole="button"
      accessibilityState={{ expanded: open }}
      accessibilityLabel={open ? '주의사항·팁 접기' : '주의사항·팁 펼치기'}
      style={styles.notes}
    >
      <View style={styles.notesBody}>
        {open ? (
          <>
            {warning ? <IconLabel icon="alert-triangle" label={`주의 · ${warning}`} color={colors.lime800} flex /> : null}
            {tip ? <IconLabel icon="star" label={`TIP · ${tip}`} color={colors.lime800} flex /> : null}
          </>
        ) : (
          <IconLabel icon={warning ? 'alert-triangle' : 'star'} label={summary} color={colors.lime800} numberOfLines={1} flex />
        )}
      </View>
      <Icon name={open ? 'chevron-up' : 'chevron-down'} size={iconSize.sm} color={colors.lime800} />
    </Pressable>
  );
}

/** Figma [NEW] '상태 알약 + 완료까지 막대' 상태별 문구와 점 색 */
const STATUS_TEXT: Record<LessonCheckState, string> = {
  READY: '작업할 곳이 화면에 보이게 해 주세요',
  OBSERVING: 'AI가 지켜보고 있어요',
  CHECKING: 'AI가 확인하는 중',
  PROGRESSING: '진행 중이에요',
  ALMOST: '거의 됐어요',
  HOLDING: '거의 됐어요! 그대로 잠깐만요',
  NOT_STARTED: '아직 시작 전이에요 · 시연대로 해 보세요',
  OUT_OF_VIEW: '대상이 화면 안에 보이게 해 주세요',
  MANUAL: '직접 확인하는 단계예요',
};

function dotColor(state: LessonCheckState) {
  if (state === 'OUT_OF_VIEW') return colors.error;
  if (state === 'CHECKING') return colors.lime;
  if (state === 'READY' || state === 'NOT_STARTED') return colors.inkMuted;
  return colors.lime600;
}

/** 해보기 상태 패널 — graphite · 모서리 16 · 안쪽 16 · 줄 간격 8 · 막대 4 (gray700 바탕 · 형광 라임 채움) */
export function CheckStatus({ state, progress, message }: { state: LessonCheckState; progress: number; message?: string | null }) {
  const pct = state === 'READY' ? 0 : Math.max(0, Math.min(100, progress));
  return (
    <View style={styles.status}>
      <View style={styles.statusTop}>
        <View style={[styles.dot, { backgroundColor: dotColor(state) }]} />
        <Txt variant="caption" color={colors.white} style={{ flex: 1 }} numberOfLines={1}>
          {message || STATUS_TEXT[state]}
        </Txt>
      </View>
      <View style={styles.statusRow}>
        <Txt variant="caption" color={colors.white}>
          {state === 'MANUAL' ? '맞으면 [다 했어요]' : '완료까지'}
        </Txt>
        <Txt variant="caption" color={colors.white}>
          {Math.round(pct)}%
        </Txt>
      </View>
      <View style={styles.statusTrack} accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: Math.round(pct) }}>
        <View style={[styles.statusFill, { width: `${pct}%` }]} />
      </View>
    </View>
  );
}

/**
 * unconfirmed: AI가 아직 확인 못 함 / notStarted: 작업 전 화면과 거의 같음(hint) /
 * manual: 사람이 확인하는 단계 → 전수자 완료 장면과 직접 비교 / error: 확인 요청 실패 (AI_API_GUIDE §6-2)
 */
export type ResultVariant = 'unconfirmed' | 'notStarted' | 'manual' | 'error';

/** 결과 바텀시트: 통과(AI/직접/마지막) · 다시 확인 */
export function ResultSheet({
  visible,
  result,
  variant,
  isLast,
  nextStep,
  doneRatio,
  myFrameUri,
  step,
  hint,
  aiSimilar,
  manualAllowed,
  onNext,
  onRetry,
  onManualPass,
}: {
  visible: boolean;
  result: LessonVerifyResult | null;
  variant: ResultVariant;
  isLast: boolean;
  nextStep: Step | null;
  doneRatio: number;
  myFrameUri: string | null;
  step: Step;
  /** 서버의 잘못된 행동 안내 (예: 작업 전 화면과 거의 같아요…) */
  hint: string | null;
  /** 직접 확인 단계에서 AI도 완료 장면과 비슷하다고 봤다 */
  aiSimilar: boolean;
  /** [맞게 했어요] 버튼을 보여도 되는가 (step.manual_allowed) */
  manualAllowed: boolean;
  onNext: () => void;
  onRetry: () => void;
  onManualPass: () => void;
}) {
  if (!result) return null;
  const pass = result.result === 'PASS';
  // Figma [NEW] 결과 바텀시트 — 공통 시트(손잡이 · 좌우 20) 안에 간격 16 리듬으로 쌓는다
  return (
    <Sheet visible={visible} dismissable={false}>
      {pass ? (
        <View style={styles.result}>
          <View style={styles.okIcon}>
            <Icon name="check" color={colors.white} />
          </View>
          <View style={styles.stack}>
            <Txt variant="title">{isLast ? '마지막 단계도 해냈어요!' : '좋아요! 정확하게 했어요'}</Txt>
            <Chip label={result.verifiedBy === 'AI' ? 'AI가 확인했어요' : '직접 확인'} icon="check" tone="source" />
          </View>
          <View style={styles.stack}>
            <Txt variant="bodyS">{nextStep ? `다음: ${nextStep.order}단계 · ${nextStep.instruction}` : '모든 단계를 마쳤어요'}</Txt>
            <View style={styles.resultTrack}>
              <View style={[styles.resultFill, { width: `${Math.round(doneRatio * 100)}%` }]} />
            </View>
          </View>
          <Button label={isLast ? '결과 보기' : '다음 단계'} onPress={onNext} />
        </View>
      ) : (
        <View style={styles.result}>
          <View style={styles.stack}>
            <Txt variant="heading">
              {variant === 'manual'
                ? hint
                  ? '아직 바뀐 게 없어 보여요'
                  : '전수자 완료 장면과 같나요?'
                : variant === 'error'
                  ? '확인 중 문제가 생겼어요'
                  : variant === 'notStarted'
                    ? 'AI가 아직 확인하지 못했어요'
                    : '완료 장면과 다른 부분이 있어요'}
            </Txt>
            {variant === 'manual' && aiSimilar ? <Chip label="AI도 비슷하다고 봤어요" tone="source" block /> : null}
            {/* 서버가 준 안내 문구는 그대로 보여 준다 */}
            {hint ? (
              <Txt variant="bodyS" color={colors.gray700}>
                {hint}
              </Txt>
            ) : variant === 'manual' && step.visualCheck.expectedState ? (
              <Txt variant="bodyS" color={colors.gray700}>
                {`완료 기준 · ${step.visualCheck.expectedState}`}
              </Txt>
            ) : variant !== 'manual' ? (
              <Txt variant="bodyS" color={colors.gray700}>
                두 화면을 비교해 주세요.
              </Txt>
            ) : null}
          </View>
          <View style={styles.compare}>
            <View style={styles.compareCol}>
              <Txt variant="caption">내 화면</Txt>
              <Photo uri={myFrameUri} />
            </View>
            <View style={styles.compareCol}>
              <Txt variant="caption">전수자 완료 장면</Txt>
              <Photo uri={step.afterImageUrl} />
            </View>
          </View>
          <View style={styles.actions}>
            <Button label="다시 해볼게요" onPress={onRetry} />
            {variant === 'manual' || manualAllowed ? (
              <Button label={variant === 'manual' ? '네, 같아요' : '맞게 했어요 (직접 확인)'} type="secondary" onPress={onManualPass} />
            ) : null}
            <Txt variant="caption" color={colors.textSecondary} center>
              AI 판단은 참고예요. 안전을 먼저 확인해요.
            </Txt>
          </View>
        </View>
      )}
    </Sheet>
  );
}

const styles = themedStyles(() =>
  StyleSheet.create({
    lp: { flexDirection: 'row', gap: space.xxs },
    lpSeg: { flex: 1, height: 8, borderRadius: radius.pill, overflow: 'hidden' },
    bookmark: { minHeight: size.touch, justifyContent: 'center', paddingHorizontal: space.xxs },
    stack: { gap: space.xs },
    inlineRow: { flexDirection: 'row', alignItems: 'center', gap: space.xxs },
    media: {
      height: 216,
      borderRadius: radius.card,
      backgroundColor: colors.ink,
      overflow: 'hidden',
      alignItems: 'center',
      justifyContent: 'center',
    },
    mediaHint: { position: 'absolute', bottom: space.sm, alignSelf: 'center' },
    // 아이콘 전용 버튼 56 원형 (Design System Icon Button)
    playBtn: {
      width: size.iconButton,
      height: size.iconButton,
      borderRadius: size.iconButton / 2,
      backgroundColor: colors.gray800,
      alignItems: 'center',
      justifyContent: 'center',
    },
    mediaCtl: { position: 'absolute', bottom: space.sm, minHeight: 24, justifyContent: 'center' },
    compare: { flexDirection: 'row', gap: space.md },
    compareCol: { flex: 1, gap: space.xs },
    photo: {
      flex: 1,
      borderRadius: radius.card,
      backgroundColor: colors.lime50,
      overflow: 'hidden',
      alignItems: 'center',
      justifyContent: 'center',
    },
    photoChip: { position: 'absolute', top: space.xs, left: space.xs },
    doneWhen: {
      flexDirection: 'row',
      alignItems: 'flex-start',
      gap: space.md,
      backgroundColor: colors.lime100,
      borderRadius: radius.card,
      padding: space.md,
    },
    thumb: {
      width: 64,
      height: 64,
      borderRadius: radius.card,
      backgroundColor: colors.lime50,
      overflow: 'hidden',
      alignItems: 'center',
      justifyContent: 'center',
    },
    warnCard: { backgroundColor: colors.surface, borderRadius: radius.card, padding: space.md, gap: space.xs },
    stepCard: {
      flexDirection: 'row',
      alignItems: 'flex-start',
      gap: space.md,
      backgroundColor: colors.surface,
      borderRadius: radius.card,
      padding: space.md,
    },
    stepThumb: {
      width: 64,
      height: 48,
      borderRadius: radius.card,
      backgroundColor: colors.lime50,
      overflow: 'hidden',
      alignItems: 'center',
      justifyContent: 'center',
    },
    target: { width: 208, gap: space.xxs },
    notes: {
      flexDirection: 'row',
      alignItems: 'flex-start',
      gap: space.xs,
      backgroundColor: colors.surface,
      borderRadius: radius.card,
      padding: space.sm,
    },
    notesBody: { flex: 1, gap: space.xs },
    hereChip: {
      alignSelf: 'flex-start',
      maxWidth: 208,
      height: size.chipTall,
      paddingHorizontal: space.sm,
      borderRadius: radius.pill,
      backgroundColor: colors.targetFill,
      borderWidth: 1,
      borderColor: colors.targetEdge,
      justifyContent: 'center',
    },
    targetBox: { height: 216, borderWidth: 1, borderColor: colors.targetEdge, borderRadius: radius.card },
    overlayChip: { position: 'absolute' },
    overlayBox: { position: 'absolute', borderWidth: 2 },
    // 방향 화살표: 형광 라임 원형 48 (카메라 위에서 잘 보이게)
    dirArrow: {
      position: 'absolute',
      width: size.touch,
      height: size.touch,
      borderRadius: size.touch / 2,
      backgroundColor: colors.targetFill,
      borderWidth: 1,
      borderColor: colors.targetEdge,
      alignItems: 'center',
      justifyContent: 'center',
    },
    status: { backgroundColor: colors.ink, borderRadius: radius.dialog, padding: space.md, gap: space.xs },
    statusTop: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
    statusRow: { flexDirection: 'row', justifyContent: 'space-between' },
    statusTrack: { height: 4, borderRadius: radius.pill, backgroundColor: colors.inkSoft, overflow: 'hidden' },
    statusFill: { height: '100%', borderRadius: radius.pill, backgroundColor: colors.lime },
    dot: { width: 8, height: 8, borderRadius: 4 },
    result: { gap: space.lg, paddingTop: space.xs },
    resultTrack: { height: 4, borderRadius: radius.pill, backgroundColor: colors.line, overflow: 'hidden' },
    resultFill: { height: '100%', borderRadius: radius.pill, backgroundColor: colors.lime600 },
    actions: { gap: space.xs },
    okIcon: {
      width: size.iconButton,
      height: size.iconButton,
      borderRadius: size.iconButton / 2,
      backgroundColor: colors.lime600,
      alignItems: 'center',
      justifyContent: 'center',
    },
  }),
);
