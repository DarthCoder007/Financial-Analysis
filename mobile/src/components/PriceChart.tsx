import { useMemo } from 'react';
import { StyleSheet, View } from 'react-native';
import Svg, { Circle, Line, Path } from 'react-native-svg';

import { tx } from '@/i18n';
import { type Candle, candlePaths, extent, linePath, slotScale } from '@/lib/chartGeometry';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

import { type ChartControl, ChartSurface } from './ChartSurface';
import { AppText } from './ui';

export type ChartKind = 'line' | 'candle';
export type KeyLevel = { value: number; kind: 'support' | 'resistance' };
/** Reference figures of a session: dashed previous close, thin VWAP line. */
export type SessionLines = { previousClose: number | null; vwap: number | null };

/**
 * Price line or candles. Rising candles are hollow and falling ones solid, so direction never
 * depends on hue alone. Key levels are drawn only when requested.
 */
export function PriceChart({
  bars,
  kind,
  height = 220,
  levels = [],
  session,
  control,
  accessibilityLabel,
}: {
  bars: Candle[];
  kind: ChartKind;
  height?: number;
  levels?: KeyLevel[];
  session?: SessionLines;
  control: ChartControl;
  accessibilityLabel: string;
}) {
  return (
    <ChartSurface count={bars.length} height={height} control={control} accessibilityLabel={accessibilityLabel}>
      {(width) => <Plot bars={bars} kind={kind} width={width} height={height} levels={levels} session={session} scrub={control.scrub} />}
    </ChartSurface>
  );
}

/** Names the reference lines of a session under the chart. */
export function SessionLegend({ session, format }: { session: SessionLines; format: (v: number) => string }) {
  const t = useTheme();
  const items = [
    { key: tx('Önceki kapanış', 'Previous close'), value: session.previousClose, color: t.textMuted, dash: '4 3' },
    { key: 'VWAP', value: session.vwap, color: t.neutral, dash: undefined },
  ];
  return (
    <View style={styles.legend}>
      {items.map((i) =>
        i.value === null ? null : (
          <View key={i.key} style={styles.legendItem}>
            <View aria-hidden>
              <Svg width={14} height={2}>
                <Line x1={0} x2={14} y1={1} y2={1} stroke={i.color} strokeWidth={1.5} strokeDasharray={i.dash} />
              </Svg>
            </View>
            <AppText variant="caption" tone="muted" numeric numberOfLines={1}>
              {`${i.key} ${format(i.value)}`}
            </AppText>
          </View>
        ),
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  legend: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center', columnGap: space.lg },
  legendItem: { flexDirection: 'row', alignItems: 'center', gap: 6 },
});

function Plot({
  bars,
  kind,
  width,
  height,
  levels,
  session,
  scrub,
}: {
  bars: Candle[];
  kind: ChartKind;
  width: number;
  height: number;
  levels: KeyLevel[];
  session: SessionLines | undefined;
  scrub: number | null;
}) {
  const t = useTheme();
  const geo = useMemo(() => {
    const prices = kind === 'candle' ? bars.flatMap((b) => [b.l, b.h]) : bars.map((b) => b.c);
    const [dataLo, dataHi] = extent(prices);
    const reach = (dataHi - dataLo) * 0.25;
    const visible = levels.filter((l) => l.value >= dataLo - reach && l.value <= dataHi + reach);
    // After a large gap the previous close is left out: the session would shrink to a flat line.
    const reference = (v: number | null | undefined) =>
      v !== null && v !== undefined && v >= dataLo - (dataHi - dataLo) && v <= dataHi + (dataHi - dataLo) ? v : null;
    const previous = reference(session?.previousClose);
    const vwap = reference(session?.vwap);
    const [lo0, hi0] = extent([...prices, ...visible.map((l) => l.value), previous, vwap]);
    const pad = (hi0 - lo0) * 0.06;
    const y = (v: number) => 4 + ((hi0 + pad - v) / (hi0 - lo0 + 2 * pad)) * (height - 8);
    const { x, slot } = slotScale(bars.length, width);
    return {
      x,
      y,
      visible,
      previous,
      vwap,
      line: kind === 'line' ? linePath(bars.map((b) => b.c), x, y) : '',
      candles: kind === 'candle' ? candlePaths(bars, x, y, slot) : null,
    };
  }, [bars, kind, levels, session, width, height]);

  const up = (bars[bars.length - 1]?.c ?? 0) >= (session?.previousClose ?? bars[0]?.c ?? 0);
  const lineColor = up ? t.up : t.down;
  const focus = scrub !== null ? bars[scrub] : undefined;
  const c = geo.candles;

  return (
    <View aria-hidden style={{ width, height }}>
      <Svg width={width} height={height}>
        {geo.visible.map((l) => (
          <Line
            key={`${l.kind}-${l.value}`}
            x1={0}
            x2={width}
            y1={geo.y(l.value)}
            y2={geo.y(l.value)}
            stroke={l.kind === 'support' ? t.up : t.down}
            strokeOpacity={0.55}
            strokeWidth={1}
            strokeDasharray="4 5"
          />
        ))}
        {geo.vwap !== null ? (
          <Line x1={0} x2={width} y1={geo.y(geo.vwap)} y2={geo.y(geo.vwap)} stroke={t.neutral} strokeOpacity={0.6} strokeWidth={1} />
        ) : null}
        {geo.previous !== null ? (
          <Line
            x1={0}
            x2={width}
            y1={geo.y(geo.previous)}
            y2={geo.y(geo.previous)}
            stroke={t.textMuted}
            strokeWidth={1}
            strokeDasharray="5 4"
          />
        ) : null}
        {focus && scrub !== null ? (
          <Line x1={geo.x(scrub)} x2={geo.x(scrub)} y1={0} y2={height} stroke={t.textMuted} strokeWidth={1} />
        ) : null}
        {c ? (
          <>
            <Path d={c.upWick} stroke={t.up} strokeWidth={1} fill="none" />
            <Path d={c.downWick} stroke={t.down} strokeWidth={1} fill="none" />
            <Path d={c.downBody} stroke={t.down} strokeWidth={c.hollow ? 1 : 0} fill={t.down} />
            <Path d={c.upBody} stroke={t.up} strokeWidth={c.hollow ? 1 : 0} fill={c.hollow ? t.bg : t.up} />
          </>
        ) : (
          <Path d={geo.line} stroke={lineColor} strokeWidth={2} fill="none" strokeLinejoin="round" strokeLinecap="round" />
        )}
        {bars.length === 1 && bars[0] && !c ? <Circle cx={geo.x(0)} cy={geo.y(bars[0].c)} r={3} fill={lineColor} /> : null}
        {focus && scrub !== null && !c ? (
          <Circle cx={geo.x(scrub)} cy={geo.y(focus.c)} r={5} fill={lineColor} stroke={t.bg} strokeWidth={2} />
        ) : null}
        {focus && c ? (
          <Line x1={0} x2={width} y1={geo.y(focus.c)} y2={geo.y(focus.c)} stroke={t.textMuted} strokeWidth={1} strokeOpacity={0.6} />
        ) : null}
      </Svg>
    </View>
  );
}
