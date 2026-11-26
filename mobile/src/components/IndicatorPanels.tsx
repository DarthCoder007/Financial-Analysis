import { View } from 'react-native';
import Svg, { Line, Path, Rect } from 'react-native-svg';

import { tx } from '@/i18n';
import { linePath, type Num, slotScale } from '@/lib/chartGeometry';
import { useTheme } from '@/theme/settings';

import { type ChartControl, ChartSurface } from './ChartSurface';

const RSI_HEIGHT = 72;
const MACD_HEIGHT = 80;

/** RSI(14) with 30/70 reference lines; shares scrub and zoom with the price chart. */
export function RsiPanel({ values, control }: { values: Num[]; control: ChartControl }) {
  const t = useTheme();
  const y = (v: number) => 2 + ((100 - v) / 100) * (RSI_HEIGHT - 4);
  const { scrub } = control;
  return (
    <ChartSurface count={values.length} height={RSI_HEIGHT} control={control} accessibilityLabel={tx('RSI göstergesi, 30 ve 70 sınır çizgileriyle', 'RSI indicator with the 30 and 70 lines')}>
      {(width) => {
        const { x } = slotScale(values.length, width);
        return (
          <View aria-hidden>
            <Svg width={width} height={RSI_HEIGHT}>
              <Rect x={0} y={y(70)} width={width} height={y(30) - y(70)} fill={t.surfaceAlt} />
              {[70, 30].map((v) => (
                <Line key={v} x1={0} x2={width} y1={y(v)} y2={y(v)} stroke={t.textMuted} strokeWidth={1} strokeDasharray="3 4" />
              ))}
              <Path d={linePath(values, x, y)} stroke={t.accent} strokeWidth={1.5} fill="none" strokeLinejoin="round" />
              {scrub !== null ? <Line x1={x(scrub)} x2={x(scrub)} y1={0} y2={RSI_HEIGHT} stroke={t.textMuted} strokeWidth={1} /> : null}
            </Svg>
          </View>
        );
      }}
    </ChartSurface>
  );
}

/** MACD histogram + MACD/signal lines, same x scale as the price chart. */
export function MacdPanel({
  macd,
  signal,
  hist,
  control,
}: {
  macd: Num[];
  signal: Num[];
  hist: Num[];
  control: ChartControl;
}) {
  const t = useTheme();
  const { scrub } = control;
  const mid = MACD_HEIGHT / 2;
  const max = Math.max(1e-9, ...[...macd, ...signal, ...hist].map((v) => Math.abs(v ?? 0)));
  const y = (v: number) => mid - (v / max) * (mid - 3);
  return (
    <ChartSurface count={hist.length} height={MACD_HEIGHT} control={control} accessibilityLabel={tx('MACD göstergesi: histogram, MACD ve sinyal çizgileri', 'MACD indicator: histogram, MACD and signal lines')}>
      {(width) => {
        const { x, slot } = slotScale(hist.length, width);
        const bw = Math.max(1, Math.min(6, slot * 0.6));
        let rising = '';
        let falling = '';
        hist.forEach((v, i) => {
          if (v === null || v === undefined) return;
          const bar = `M${(x(i) - bw / 2).toFixed(1)} ${mid}h${bw.toFixed(1)}V${y(v).toFixed(1)}h${(-bw).toFixed(1)}Z`;
          if (v >= 0) rising += bar;
          else falling += bar;
        });
        return (
          <View aria-hidden>
            <Svg width={width} height={MACD_HEIGHT}>
              <Line x1={0} x2={width} y1={mid} y2={mid} stroke={t.grid} strokeWidth={1} />
              <Path d={rising} fill={t.up} fillOpacity={0.7} />
              <Path d={falling} fill={t.down} fillOpacity={0.7} />
              <Path d={linePath(signal, x, y)} stroke={t.textMuted} strokeWidth={1.5} strokeDasharray="4 3" fill="none" />
              <Path d={linePath(macd, x, y)} stroke={t.accent} strokeWidth={1.5} fill="none" strokeLinejoin="round" />
              {scrub !== null ? <Line x1={x(scrub)} x2={x(scrub)} y1={0} y2={MACD_HEIGHT} stroke={t.textMuted} strokeWidth={1} /> : null}
            </Svg>
          </View>
        );
      }}
    </ChartSurface>
  );
}
