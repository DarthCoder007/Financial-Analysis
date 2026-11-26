import { router } from 'expo-router';
import { type ReactNode, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Animated,
  Easing,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  type TextProps,
  type TextStyle,
  View,
  type ViewStyle,
} from 'react-native';

import type { Provenance, TechnicalStatus } from '@/api/client';
import { describeError, NetworkError, TimeoutError } from '@/api/errors';
import { tx } from '@/i18n';
import { clockTime } from '@/lib/format';
import { feedInfo } from '@/lib/freshness';
import { STATUS_WORD, statusStyle } from '@/lib/labels';
import { useReducedMotion } from '@/lib/motion';
import { useTheme } from '@/theme/settings';
import { radius, space, type } from '@/theme/tokens';

import { DaisyBouquet, DaisyCorner } from './Botanical';
import { Icon, type IconName } from './Icon';
import { PressScale } from './PressScale';

type Variant = keyof typeof type;
type Tone = 'primary' | 'secondary' | 'muted';

export function AppText({
  variant = 'body',
  tone = 'primary',
  color,
  numeric,
  style,
  ...rest
}: TextProps & { variant?: Variant; tone?: Tone; color?: string; numeric?: boolean }) {
  const t = useTheme();
  const toneColor = tone === 'primary' ? t.text : tone === 'secondary' ? t.textSecondary : t.textMuted;
  const numericStyle: TextStyle | undefined = numeric ? { fontVariant: ['tabular-nums'] } : undefined;
  return <Text {...rest} style={[type[variant], { color: color ?? toneColor }, numericStyle, style]} />;
}

export function IconButton({
  icon,
  label,
  onPress,
  color,
  size = 22,
}: {
  icon: IconName;
  label: string;
  onPress: () => void;
  color?: string;
  size?: number;
}) {
  const t = useTheme();
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      hitSlop={6}
      style={({ pressed }) => [styles.iconButton, pressed && { backgroundColor: t.surfaceAlt }]}>
      <Icon name={icon} size={size} color={color ?? t.textSecondary} />
    </Pressable>
  );
}

export function Chip({
  label,
  selected,
  onPress,
  count,
}: {
  label: string;
  selected: boolean;
  onPress: () => void;
  count?: number;
}) {
  const t = useTheme();
  return (
    <PressScale
      to={0.94}
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected }}
      style={[
        styles.chip,
        { backgroundColor: selected ? t.accent : 'transparent', borderColor: selected ? t.accent : t.border },
      ]}>
      <AppText variant="callout" color={selected ? t.onAccent : t.textSecondary} style={{ fontWeight: '600' }}>
        {label}
        {count !== undefined ? <AppText variant="caption" color={selected ? t.onAccent : t.textMuted}>{`  ${count}`}</AppText> : null}
      </AppText>
    </PressScale>
  );
}

/** Thin line under the segment whose data is loading. */
function BusyLine() {
  const t = useTheme();
  const reduced = useReducedMotion();
  const [pulse] = useState(() => new Animated.Value(1));
  useEffect(() => {
    if (reduced) return;
    const step = (toValue: number) =>
      Animated.timing(pulse, { toValue, duration: 450, easing: Easing.inOut(Easing.quad), useNativeDriver: Platform.OS !== 'web' });
    const loop = Animated.loop(Animated.sequence([step(0.25), step(1)]));
    loop.start();
    return () => loop.stop();
  }, [pulse, reduced]);
  return <Animated.View style={[styles.busyLine, { backgroundColor: t.accent, opacity: pulse }]} />;
}

export function Segmented<T extends string>({
  options,
  value,
  onChange,
  label,
  fill,
  busy,
}: {
  options: { value: T; label: string; disabled?: boolean }[];
  value: T;
  onChange: (v: T) => void;
  label: string;
  /** Segments share the full width. */
  fill?: boolean;
  /** The data of the selected segment is loading. */
  busy?: boolean;
}) {
  const t = useTheme();
  return (
    <View accessibilityLabel={label} style={[styles.segmented, { backgroundColor: t.surfaceAlt }]}>
      {options.map((o) => {
        const on = o.value === value;
        return (
          <Pressable
            key={o.value}
            disabled={o.disabled}
            onPress={() => onChange(o.value)}
            accessibilityRole="button"
            accessibilityState={{ selected: on, disabled: o.disabled, busy: on && busy }}
            hitSlop={{ top: 5, bottom: 5 }}
            style={[styles.segment, fill && styles.segmentFill, on && { backgroundColor: t.selected }]}>
            <AppText
              variant="caption"
              color={o.disabled ? t.textMuted : on ? t.accent : t.textSecondary}
              style={{ fontWeight: '600', fontSize: 13 }}>
              {o.label}
            </AppText>
            {on && busy ? <BusyLine /> : null}
          </Pressable>
        );
      })}
    </View>
  );
}

export function Card({ children, style, daisy }: { children: ReactNode; style?: ViewStyle; daisy?: boolean }) {
  const t = useTheme();
  return (
    <View style={[styles.card, { backgroundColor: t.surface, borderColor: t.border, borderRadius: t.cardRadius }, style]}>
      {daisy ? <DaisyCorner corner="topRight" size={128} low /> : null}
      {children}
    </View>
  );
}

export function Pill({
  label,
  color,
  background,
  accessibilityLabel,
}: {
  label: string;
  color: string;
  background: string;
  accessibilityLabel?: string;
}) {
  return (
    <View
      style={[styles.pill, { backgroundColor: background }]}
      accessible={!!accessibilityLabel}
      accessibilityLabel={accessibilityLabel}>
      <AppText variant="caption" color={color} style={{ fontWeight: '600' }}>
        {label}
      </AppText>
    </View>
  );
}

/** Alert badge: always an icon and a word, never colour alone. */
export function Badge({ icon, label, color, background }: { icon: IconName; label: string; color: string; background: string }) {
  return (
    <View style={[styles.statusPill, { backgroundColor: background, borderColor: 'transparent' }]}>
      <Icon name={icon} size={12} strokeWidth={2.6} color={color} />
      <AppText variant="caption" color={color} numberOfLines={1} style={{ fontWeight: '600', flexShrink: 1 }}>
        {label}
      </AppText>
    </View>
  );
}

export function StatusPill({ status }: { status: TechnicalStatus }) {
  const { icon, mark, text, background } = statusStyle(useTheme(), status);
  return (
    <View style={[styles.statusPill, { backgroundColor: background, borderColor: background ? 'transparent' : mark }]}>
      <Icon name={icon} size={12} strokeWidth={2.6} color={mark} />
      <AppText variant="caption" color={text} numberOfLines={1} style={{ fontWeight: '600', flexShrink: 1 }}>
        {STATUS_WORD[status]}
      </AppText>
    </View>
  );
}

/** Small data-source tag; the dot (and the word "Anlık") mark a live feed. */
export function FeedTag({ provenance }: { provenance: Provenance }) {
  const t = useTheme();
  const { label, live } = feedInfo(provenance);
  return (
    <View accessible accessibilityLabel={`${tx('Veri kaynağı', 'Data source')}: ${label}`} style={[styles.feedTag, { borderColor: t.border }]}>
      {live ? <Dot color={t.accent} size={6} /> : null}
      <AppText variant="caption" tone={live ? 'primary' : 'secondary'} numberOfLines={1} style={{ flexShrink: 1 }}>
        {label}
      </AppText>
    </View>
  );
}

export function Dot({ color, size = 8 }: { color: string; size?: number }) {
  return <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: color }} />;
}

export function Collapsible({
  title,
  hint,
  children,
  open,
  onToggle,
}: {
  title: string;
  hint?: string;
  children: ReactNode;
  open: boolean;
  onToggle: () => void;
}) {
  const t = useTheme();
  return (
    <View style={[styles.collapsible, { borderTopColor: t.border }]}>
      <Pressable
        onPress={onToggle}
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        style={styles.collapsibleHeader}>
        <View style={{ flex: 1, gap: 2 }}>
          <AppText variant="headline">{title}</AppText>
          {hint ? <AppText variant="footnote" tone="muted">{hint}</AppText> : null}
        </View>
        <View style={{ transform: [{ rotate: open ? '180deg' : '0deg' }] }}>
          <Icon name="chevronDown" size={20} color={t.textMuted} />
        </View>
      </Pressable>
      {open ? <View style={{ paddingBottom: space.lg, gap: space.md }}>{children}</View> : null}
    </View>
  );
}

export function PrimaryButton({
  label,
  onPress,
  busy,
  disabled,
}: {
  label: string;
  onPress: () => void;
  busy?: boolean;
  disabled?: boolean;
}) {
  const t = useTheme();
  return (
    <PressScale
      onPress={onPress}
      disabled={busy || disabled}
      accessibilityRole="button"
      accessibilityState={{ busy, disabled: busy || disabled }}
      style={({ pressed }) => [
        styles.primary,
        { backgroundColor: t.accent, boxShadow: `0 4px 14px ${t.shadow}`, opacity: disabled ? 0.4 : pressed || busy ? 0.85 : 1 },
      ]}>
      {busy ? <ActivityIndicator color={t.onAccent} /> : null}
      <AppText variant="headline" color={t.onAccent}>
        {label}
      </AppText>
    </PressScale>
  );
}

export function SecondaryButton({ label, onPress, disabled }: { label: string; onPress: () => void; disabled?: boolean }) {
  const t = useTheme();
  return (
    <PressScale
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityState={{ disabled }}
      style={({ pressed }) => [
        styles.secondary,
        { borderColor: t.accent, backgroundColor: pressed ? t.surfaceAlt : t.surface, opacity: disabled ? 0.5 : 1 },
      ]}>
      <AppText variant="headline" style={{ textAlign: 'center' }}>
        {label}
      </AppText>
    </PressScale>
  );
}

/** Plain-language warning card (connection, delayed data). Never shows codes or URLs. */
export function Notice({
  title,
  message,
  onRetry,
  busy,
  serverLink,
}: {
  title: string;
  message: string;
  onRetry?: () => void;
  busy?: boolean;
  /** Offers the server address screen (connection problems). */
  serverLink?: boolean;
}) {
  const t = useTheme();
  return (
    <View accessibilityRole="alert" style={[styles.notice, { backgroundColor: t.warnSoft }]}>
      <View style={{ paddingTop: 1 }}>
        <Icon name="alert" size={18} color={t.warn} />
      </View>
      <View style={{ flex: 1, gap: 2 }}>
        <AppText variant="callout" color={t.warnText} style={{ fontWeight: '600' }}>
          {title}
        </AppText>
        <AppText variant="footnote" tone="secondary">
          {message}
        </AppText>
        {onRetry ? (
          <View style={styles.noticeActions}>
            <Pressable
              onPress={onRetry}
              disabled={busy}
              accessibilityRole="button"
              style={({ pressed }) => [styles.noticeAction, (pressed || busy) && { opacity: 0.6 }]}>
              <AppText variant="callout" style={{ fontWeight: '600' }}>
                {busy ? tx('Deneniyor…', 'Trying…') : tx('Tekrar dene', 'Try again')}
              </AppText>
            </Pressable>
            {serverLink ? (
              <Pressable
                onPress={() => router.push('/server')}
                accessibilityRole="button"
                style={({ pressed }) => [styles.noticeAction, pressed && { opacity: 0.6 }]}>
                <AppText variant="callout" style={{ fontWeight: '600' }}>
                  {tx('Sunucu ayarı', 'Server setting')}
                </AppText>
              </Pressable>
            ) : null}
          </View>
        ) : null}
      </View>
    </View>
  );
}

/** Error of a query with a retry; when older data is still on screen it says from when. */
export function QueryNotice({
  query,
}: {
  query: { error: unknown; data?: unknown; dataUpdatedAt: number; isFetching: boolean; refetch: () => unknown };
}) {
  const { title, message } = describeError(query.error);
  const stale = query.data ? tx(`Son alınan veriler gösteriliyor (${clockTime(query.dataUpdatedAt)}). `, `Showing the last data received (${clockTime(query.dataUpdatedAt)}). `) : '';
  return (
    <Notice
      title={title}
      message={stale + message}
      onRetry={() => void query.refetch()}
      busy={query.isFetching}
      serverLink={query.error instanceof NetworkError || query.error instanceof TimeoutError}
    />
  );
}

export function CenterState({ title, message }: { title?: string; message: string }) {
  return (
    <View style={styles.center}>
      <DaisyBouquet />
      {title ? <AppText variant="headline" style={{ textAlign: 'center' }}>{title}</AppText> : null}
      <AppText variant="footnote" tone="secondary" style={{ textAlign: 'center' }}>
        {message}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  iconButton: { width: 44, height: 44, borderRadius: radius.md, alignItems: 'center', justifyContent: 'center' },
  chip: {
    height: 36,
    paddingHorizontal: space.lg,
    borderRadius: radius.pill,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  segmented: { flexDirection: 'row', padding: 3, borderRadius: radius.md, gap: 2 },
  segment: { minWidth: 44, height: 34, paddingHorizontal: space.md, borderRadius: 9, alignItems: 'center', justifyContent: 'center' },
  segmentFill: { flex: 1, paddingHorizontal: 2 },
  busyLine: { position: 'absolute', bottom: 3, left: space.md, right: space.md, height: 2, borderRadius: 1 },
  card: { borderRadius: radius.xl, borderWidth: StyleSheet.hairlineWidth, padding: space.xl, overflow: 'hidden' },
  pill: { paddingHorizontal: 10, paddingVertical: 3, borderRadius: radius.pill },
  feedTag: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    flexShrink: 1,
    borderWidth: StyleSheet.hairlineWidth,
    borderRadius: radius.pill,
    paddingHorizontal: space.sm,
    paddingVertical: 2,
  },
  statusPill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    maxWidth: '100%',
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderWidth: 1,
    borderRadius: radius.pill,
  },
  collapsible: { borderTopWidth: StyleSheet.hairlineWidth },
  collapsibleHeader: { minHeight: 56, flexDirection: 'row', alignItems: 'center', gap: space.md, paddingVertical: space.md },
  primary: {
    height: 50,
    borderRadius: radius.lg,
    flexDirection: 'row',
    gap: space.sm,
    alignItems: 'center',
    justifyContent: 'center',
  },
  secondary: {
    minHeight: 50,
    paddingHorizontal: space.lg,
    paddingVertical: space.sm,
    borderRadius: radius.lg,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  notice: { flexDirection: 'row', gap: space.md, padding: space.lg, borderRadius: radius.lg },
  noticeActions: { flexDirection: 'row', flexWrap: 'wrap', columnGap: space.xl, marginBottom: -space.md },
  noticeAction: { minHeight: 44, justifyContent: 'center' },
  center: { padding: space.xxxl, alignItems: 'center', justifyContent: 'center', gap: space.md },
});
