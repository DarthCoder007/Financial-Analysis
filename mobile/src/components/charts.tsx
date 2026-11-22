import { useMemo, useState } from 'react';
import { type GestureResponderEvent, type LayoutChangeEvent, View } from 'react-native';
import Svg, { Circle, Line, Path, Rect } from 'react-native-svg';

import { useTheme } from '@/theme/settings';

type Num = number | null | undefined;

function linePath(values: Num[], x: (i: number) => number, y: (v: number) => number): string {
  let d = '';
  let pen = false;
  values.forEach((v, i) => {
    if (v === null || v === undefined || !Number.isFinite(v)) {
      pen = false;
      return;
    }
    d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`;
    pen = true;
  });
  return d;
}

function extent(values: Num[]): [number, number] {
  let lo = Infinity;
  let hi = -Infinity;
  for (const v of values) {
    if (v === null || v === undefined || !Number.isFinite(v)) continue;
    lo = Math.min(lo, v);
    hi = Math.max(hi, v);
  }
  if (!Number.isFinite(lo)) return [0, 1];
  if (lo === hi) return [lo - 1, hi + 1];
  return [lo, hi];
}

/** 30-day mini line for watchlist rows. No axes, one colour by period direction. */
export function Sparkline({ values, width = 64, height = 28 }: { values: number[]; width?: number; height?: number }) {
  const t = useTheme();
  if (values.length < 2) return <View style={{ width, height }} />;
  const [lo, hi] = extent(values);
  const x = (i: number) => 1 + (i * (width - 2)) / (values.length - 1);
  const y = (v: number) => height - 2 - ((v - lo) / (hi - lo)) * (height - 4);
  const up = (values[values.length - 1] ?? 0) >= (values[0] ?? 0);
  return (
    <View aria-hidden style={{ width, height }}>
    <Svg width={width} height={height}>
      <Path d={linePath(values, x, y)} stroke={up ? t.up : t.down} strokeWidth={1.75} fill="none" strokeLinejoin="round" strokeLinecap="round" />
    </Svg>
    </View>
  );
}

/** Hook shared by the price chart and the indicator panels so their scrub index stays in sync. */
export function useScrub() {
  const [index, setIndex] = useState<number | null>(null);
  return { index, setIndex };
}

function useWidth(initial = 0) {
  const [width, setWidth] = useState(initial);
  const onLayout = (e: LayoutChangeEvent) => setWidth(Math.round(e.nativeEvent.layout.width));
  return { width, onLayout };
}

function scrubHandlers(width: number, count: number, onIndex: (i: number | null) => void) {
  const toIndex = (e: GestureResponderEvent) => {
    const x = e.nativeEvent.locationX;
    return Math.max(0, Math.min(count - 1, Math.round((x / Math.max(1, width)) * (count - 1))));
  };
  return {
    onStartShouldSetResponder: () => true,
    onMoveShouldSetResponder: () => true,
    onResponderTerminationRequest: () => false,
    onResponderGrant: (e: GestureResponderEvent) => onIndex(toIndex(e)),
    onResponderMove: (e: GestureResponderEvent) => onIndex(toIndex(e)),
    onResponderRelease: () => onIndex(null),
    onResponderTerminate: () => onIndex(null),
  };
}

/** Clean price line with touch scrubbing; key levels are drawn only when requested. */
export function PriceChart({
  closes,
  height = 200,
  levels = [],
  scrub,
  onScrub,
  accessibilityLabel,
}: {
  closes: number[];
  height?: number;
  levels?: { value: number; kind: 'support' | 'resistance' }[];
  scrub: number | null;
  onScrub: (i: number | null) => void;
  accessibilityLabel: string;
}) {
  const t = useTheme();
  const { width, onLayout } = useWidth();
  const geo = useMemo(() => {
    const visible = levels.filter((l) => {
      const [lo, hi] = extent(closes);
      const pad = (hi - lo) * 0.25;
      return l.value >= lo - pad && l.value <= hi + pad;
    });
    const [lo0, hi0] = extent([...closes, ...visible.map((l) => l.value)]);
    const pad = (hi0 - lo0) * 0.08;
    const lo = lo0 - pad;
    const hi = hi0 + pad;
    const x = (i: number) => (closes.length < 2 ? 0 : (i * width) / (closes.length - 1));
    const y = (v: number) => 4 + ((hi - v) / (hi - lo)) * (height - 8);
    return { x, y, visible };
  }, [closes, levels, width, height]);
  const up = (closes[closes.length - 1] ?? 0) >= (closes[0] ?? 0);
  const color = up ? t.up : t.down;
  const sx = scrub !== null ? geo.x(scrub) : null;
  const sv = scrub !== null ? closes[scrub] : undefined;

  return (
    <View
      onLayout={onLayout}
      style={{ height }}
      accessible
      accessibilityRole="image"
      accessibilityLabel={accessibilityLabel}
      {...scrubHandlers(width, closes.length, onScrub)}>
      {width > 0 ? (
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
          <Path d={linePath(closes, geo.x, geo.y)} stroke={color} strokeWidth={2} fill="none" strokeLinejoin="round" strokeLinecap="round" />
          {sx !== null && sv !== undefined ? (
            <>
              <Line x1={sx} x2={sx} y1={0} y2={height} stroke={t.textMuted} strokeWidth={1} />
              <Circle cx={sx} cy={geo.y(sv)} r={5} fill={color} stroke={t.bg} strokeWidth={2} />
            </>
          ) : null}
        </Svg>
      ) : null}
    </View>
  );
}

/** RSI(14) panel with 30/70 reference lines; shares the scrub index with the price chart. */
export function RsiPanel({ values, scrub, onScrub }: { values: Num[]; scrub: number | null; onScrub: (i: number | null) => void }) {
  const t = useTheme();
  const { width, onLayout } = useWidth();
  const h = 64;
  const x = (i: number) => (values.length < 2 ? 0 : (i * width) / (values.length - 1));
  const y = (v: number) => 2 + ((100 - v) / 100) * (h - 4);
  return (
    <View onLayout={onLayout} style={{ height: h }} {...scrubHandlers(width, values.length, onScrub)}>
      {width > 0 ? (
        <Svg width={width} height={h}>
          <Rect x={0} y={y(70)} width={width} height={y(30) - y(70)} fill={t.surfaceAlt} />
          <Line x1={0} x2={width} y1={y(70)} y2={y(70)} stroke={t.textMuted} strokeWidth={1} strokeDasharray="3 4" />
          <Line x1={0} x2={width} y1={y(30)} y2={y(30)} stroke={t.textMuted} strokeWidth={1} strokeDasharray="3 4" />
          <Path d={linePath(values, x, y)} stroke={t.text} strokeWidth={1.5} fill="none" />
          {scrub !== null ? <Line x1={x(scrub)} x2={x(scrub)} y1={0} y2={h} stroke={t.textMuted} strokeWidth={1} /> : null}
        </Svg>
      ) : null}
    </View>
  );
}

/** MACD histogram + MACD/signal lines, same x scale as the other panels. */
export function MacdPanel({
  macd,
  signal,
  hist,
  scrub,
  onScrub,
}: {
  macd: Num[];
  signal: Num[];
  hist: Num[];
  scrub: number | null;
  onScrub: (i: number | null) => void;
}) {
  const t = useTheme();
  const { width, onLayout } = useWidth();
  const h = 72;
  const n = hist.length;
  const m = Math.max(1e-9, ...[...macd, ...signal, ...hist].map((v) => (v === null || v === undefined ? 0 : Math.abs(v))));
  const x = (i: number) => (n < 2 ? 0 : (i * width) / (n - 1));
  const y = (v: number) => h / 2 - (v / m) * (h / 2 - 3);
  const bw = Math.max(1, Math.min(6, (width / Math.max(1, n)) * 0.6));
  return (
    <View onLayout={onLayout} style={{ height: h }} {...scrubHandlers(width, n, onScrub)}>
      {width > 0 ? (
        <Svg width={width} height={h}>
          <Line x1={0} x2={width} y1={h / 2} y2={h / 2} stroke={t.grid} strokeWidth={1} />
          {hist.map((v, i) =>
            v === null || v === undefined ? null : (
              <Rect
                key={i}
                x={x(i) - bw / 2}
                y={Math.min(y(v), h / 2)}
                width={bw}
                height={Math.max(1, Math.abs(y(v) - h / 2))}
                fill={v >= 0 ? t.up : t.down}
                opacity={0.8}
              />
            ),
          )}
          <Path d={linePath(signal, x, y)} stroke={t.textMuted} strokeWidth={1.5} strokeDasharray="4 3" fill="none" />
          <Path d={linePath(macd, x, y)} stroke={t.text} strokeWidth={1.5} fill="none" />
          {scrub !== null ? <Line x1={x(scrub)} x2={x(scrub)} y1={0} y2={h} stroke={t.textMuted} strokeWidth={1} /> : null}
        </Svg>
      ) : null}
    </View>
  );
}

/** Scenario distribution: three segments with 2px gaps, widths = probabilities (sum 100%). */
export function ScenarioBar({ parts }: { parts: { key: string; value: number; color: string }[] }) {
  return (
    <View style={{ flexDirection: 'row', gap: 2, height: 10 }} aria-hidden>
      {parts.map((p, i) => (
        <View
          key={p.key}
          style={{
            flexGrow: p.value,
            flexBasis: 0,
            minWidth: 4,
            backgroundColor: p.color,
            borderTopLeftRadius: i === 0 ? 5 : 2,
            borderBottomLeftRadius: i === 0 ? 5 : 2,
            borderTopRightRadius: i === parts.length - 1 ? 5 : 2,
            borderBottomRightRadius: i === parts.length - 1 ? 5 : 2,
          }}
        />
      ))}
    </View>
  );
}

/** −1…+1 score as a centred bar. */
export function ScoreBar({ value }: { value: number | null }) {
  const t = useTheme();
  const v = value ?? 0;
  const color = v > 0 ? t.up : v < 0 ? t.down : t.neutral;
  return (
    <View style={{ height: 6, borderRadius: 3, backgroundColor: t.grid }}>
      <View style={{ position: 'absolute', left: '50%', top: -2, width: 1, height: 10, backgroundColor: t.textMuted }} />
      {value !== null ? (
        <View
          style={{
            position: 'absolute',
            height: 6,
            borderRadius: 3,
            backgroundColor: color,
            left: `${v < 0 ? 50 + v * 50 : 50}%`,
            width: `${Math.abs(v) * 50}%`,
          }}
        />
      ) : null}
    </View>
  );
}
