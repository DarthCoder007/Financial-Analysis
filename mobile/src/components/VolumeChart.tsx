import { useMemo } from 'react';
import { StyleSheet, View } from 'react-native';
import Svg, { Line, Path } from 'react-native-svg';

import { tx } from '@/i18n';
import { slotScale } from '@/lib/chartGeometry';
import { shortVolume } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { type ChartControl, ChartSurface } from './ChartSurface';
import { AppText } from './ui';

export type VolumeBar = { o: number; c: number; v: number | null };

const HEIGHT = 64;
const TIP_WIDTH = 64;

/** Bars of a direction as one path: 250 bars stay two nodes. Pure. */
export function volumePaths(bars: VolumeBar[], width: number, height: number, max: number) {
  const { x, slot } = slotScale(bars.length, width);
  const w = Math.max(1, Math.min(9, slot * 0.64));
  const f = (v: number) => v.toFixed(1);
  const rect = (i: number) => {
    const b = bars[i];
    if (!b || b.v === null || b.v <= 0 || max <= 0) return '';
    const h = Math.max(1, (b.v / max) * height);
    return `M${f(x(i) - w / 2)} ${f(height - h)}h${f(w)}V${f(height)}h${f(-w)}Z`;
  };
  let up = '';
  let down = '';
  bars.forEach((b, i) => {
    if (b.c >= b.o) up += rect(i);
    else down += rect(i);
  });
  return { up, down, x, rect };
}

/**
 * Traded volume under the price chart. It shares the bar slots, zoom and scrub of the price chart,
 * so the same day lines up; rising bars use the rising colour, falling ones the falling colour, and
 * a scrubbed or tapped bar shows its volume above it. Nothing is drawn for a series without volume.
 */
export function VolumeChart({
  bars,
  control,
  label,
  accessibilityLabel,
}: {
  bars: VolumeBar[];
  control: ChartControl;
  /** Date of the scrubbed bar, as the price header shows it. */
  label: (index: number) => string;
  accessibilityLabel: string;
}) {
  const t = useTheme();
  const max = useMemo(() => Math.max(0, ...bars.map((b) => b.v ?? 0)), [bars]);
  const focus = control.scrub !== null ? bars[control.scrub] : undefined;
  const last = [...bars].reverse().find((b) => b.v !== null);

  return (
    <View style={{ gap: 2 }}>
      <View style={styles.head}>
        <AppText variant="caption" tone="muted">
          {tx('İşlem hacmi', 'Volume')}
        </AppText>
        <AppText variant="caption" tone={focus ? 'secondary' : 'muted'} numeric numberOfLines={1}>
          {focus && control.scrub !== null
            ? `${shortVolume(focus.v)} · ${label(control.scrub)}`
            : tx(`Son ${shortVolume(last?.v)} · en yüksek ${shortVolume(max)}`, `Last ${shortVolume(last?.v)} · high ${shortVolume(max)}`)}
        </AppText>
      </View>
      <ChartSurface count={bars.length} height={HEIGHT} control={control} accessibilityLabel={accessibilityLabel}>
        {(width) => {
          const { up, down, x, rect } = volumePaths(bars, width, HEIGHT - 2, max);
          const at = control.scrub !== null ? x(control.scrub) : null;
          const tipLeft = at === null ? 0 : Math.max(0, Math.min(width - TIP_WIDTH, at - TIP_WIDTH / 2));
          return (
            <View style={{ width, height: HEIGHT }}>
              <View aria-hidden style={StyleSheet.absoluteFill}>
                <Svg width={width} height={HEIGHT}>
                  <Line x1={0} x2={width} y1={HEIGHT - 1} y2={HEIGHT - 1} stroke={t.border} strokeWidth={1} />
                  <Line x1={0} x2={width} y1={1} y2={1} stroke={t.border} strokeWidth={1} strokeDasharray="2 4" />
                  <Path d={up} fill={t.up} fillOpacity={focus ? 0.35 : 0.7} />
                  <Path d={down} fill={t.down} fillOpacity={focus ? 0.35 : 0.7} />
                  {control.scrub !== null && focus ? (
                    <Path d={rect(control.scrub)} fill={focus.c >= focus.o ? t.up : t.down} />
                  ) : null}
                  {at !== null ? <Line x1={at} x2={at} y1={0} y2={HEIGHT} stroke={t.textMuted} strokeWidth={1} /> : null}
                </Svg>
              </View>
              {at !== null && focus ? (
                <View
                  pointerEvents="none"
                  style={[styles.tip, { left: tipLeft, width: TIP_WIDTH, backgroundColor: t.surfaceAlt, borderColor: t.border }]}>
                  <AppText variant="caption" numeric numberOfLines={1} style={{ fontWeight: '600' }}>
                    {focus.v === null ? tx('veri yok', 'no data') : shortVolume(focus.v)}
                  </AppText>
                </View>
              ) : (
                <AppText variant="caption" tone="muted" numeric style={styles.axis} pointerEvents="none">
                  {shortVolume(max)}
                </AppText>
              )}
            </View>
          );
        }}
      </ChartSurface>
    </View>
  );
}

const styles = StyleSheet.create({
  head: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline', gap: space.md },
  axis: { position: 'absolute', top: 3, right: 0, fontSize: 10 },
  tip: {
    position: 'absolute',
    top: 0,
    alignItems: 'center',
    borderRadius: radius.sm,
    borderWidth: StyleSheet.hairlineWidth,
    paddingVertical: 1,
  },
});
