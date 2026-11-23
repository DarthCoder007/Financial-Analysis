import { View } from 'react-native';
import Svg, { Path } from 'react-native-svg';

import { extent, linePath } from '@/lib/chartGeometry';
import { useTheme } from '@/theme/settings';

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
