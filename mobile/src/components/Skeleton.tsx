import { createContext, type ReactNode, use, useEffect, useState } from 'react';
import { AccessibilityInfo, Animated, type DimensionValue, Easing, Platform, StyleSheet, View } from 'react-native';

import { tx } from '@/i18n';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

const Pulse = createContext<Animated.Value | null>(null);

/** Groups placeholder blocks: one shared pulse (off with "reduce motion"), one screen reader label. */
export function SkeletonGroup({ label, children }: { label: string; children: ReactNode }) {
  const [pulse] = useState(() => new Animated.Value(1));
  useEffect(() => {
    const step = (toValue: number) =>
      Animated.timing(pulse, {
        toValue,
        duration: 750,
        easing: Easing.inOut(Easing.quad),
        useNativeDriver: Platform.OS !== 'web',
      });
    const loop = Animated.loop(Animated.sequence([step(0.5), step(1)]));
    let alive = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .catch(() => false)
      .then((reduced) => {
        if (alive && !reduced) loop.start();
      });
    return () => {
      alive = false;
      loop.stop();
    };
  }, [pulse]);
  return (
    <Pulse value={pulse}>
      <View accessible accessibilityRole="progressbar" accessibilityLabel={label}>
        {children}
      </View>
    </Pulse>
  );
}

export function Bone({ width = '100%', height = 14, round = radius.sm }: { width?: DimensionValue; height?: number; round?: number }) {
  const t = useTheme();
  const pulse = use(Pulse);
  return <Animated.View style={{ width, height, borderRadius: round, backgroundColor: t.skeleton, opacity: pulse ?? 1 }} />;
}

export function WatchlistSkeleton() {
  const t = useTheme();
  return (
    <SkeletonGroup label={tx('Takip listesi yükleniyor', 'Loading watchlist')}>
      {Array.from({ length: 5 }, (_, i) => (
        <View key={i} style={[styles.row, { borderBottomColor: t.border }]}>
          <View style={{ flex: 1, gap: space.sm }}>
            <Bone width={64} height={16} />
            <Bone width="70%" height={12} />
          </View>
          <Bone width={64} height={24} />
          <View style={{ width: 124, alignItems: 'flex-end', gap: space.sm }}>
            <Bone width={84} height={16} />
            <Bone width={52} height={12} />
          </View>
        </View>
      ))}
    </SkeletonGroup>
  );
}

export function PortfolioSkeleton() {
  const t = useTheme();
  return (
    <SkeletonGroup label={tx('Portföy yükleniyor', 'Loading portfolio')}>
      <View style={{ gap: space.sm, paddingBottom: space.xl }}>
        <Bone width={90} height={12} />
        <Bone width={200} height={34} />
        <Bone width={140} height={14} />
      </View>
      {Array.from({ length: 3 }, (_, i) => (
        <View key={i} style={[styles.row, { borderBottomColor: t.border }]}>
          <View style={{ flex: 1, gap: space.sm }}>
            <Bone width={64} height={16} />
            <Bone width="60%" height={12} />
          </View>
          <View style={{ alignItems: 'flex-end', gap: space.sm }}>
            <Bone width={90} height={16} />
            <Bone width={110} height={12} />
          </View>
        </View>
      ))}
    </SkeletonGroup>
  );
}

export function RadarSkeleton() {
  const t = useTheme();
  return (
    <SkeletonGroup label={tx('Radar yükleniyor', 'Loading radar')}>
      <View style={{ gap: space.md }}>
        {Array.from({ length: 3 }, (_, i) => (
          <View key={i} style={[styles.card, { backgroundColor: t.surface, borderColor: t.border }]}>
            <View style={styles.between}>
              <Bone width={130} height={14} />
              <Bone width={64} height={12} />
            </View>
            <Bone width={150} height={18} />
            <Bone width={120} height={22} round={radius.pill} />
            <Bone height={14} />
            <Bone width="80%" height={14} />
          </View>
        ))}
      </View>
    </SkeletonGroup>
  );
}

export function SearchSkeleton() {
  const t = useTheme();
  return (
    <SkeletonGroup label={tx('Aranıyor', 'Searching')}>
      {Array.from({ length: 4 }, (_, i) => (
        <View key={i} style={[styles.row, { borderBottomColor: t.border }]}>
          <View style={{ flex: 1, gap: space.sm }}>
            <Bone width={72} height={16} />
            <Bone width="60%" height={12} />
          </View>
          <Bone width={96} height={36} round={radius.md} />
        </View>
      ))}
    </SkeletonGroup>
  );
}

export function DirectorySkeleton() {
  const t = useTheme();
  return (
    <SkeletonGroup label={tx('Liste yükleniyor', 'Loading list')}>
      {Array.from({ length: 5 }, (_, i) => (
        <View key={i} style={{ paddingVertical: space.lg, gap: space.md, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: t.border }}>
          <View style={styles.between}>
            <Bone width={72} height={18} />
            <Bone width={84} height={18} />
          </View>
          <Bone width={116} height={22} round={radius.pill} />
          <Bone height={12} />
        </View>
      ))}
    </SkeletonGroup>
  );
}

export function NewsSkeleton() {
  const t = useTheme();
  return (
    <SkeletonGroup label={tx('Haberler yükleniyor', 'Loading news')}>
      <View style={{ gap: space.md }}>
        {Array.from({ length: 4 }, (_, i) => (
          <View key={i} style={[styles.card, { backgroundColor: t.surface, borderColor: t.border }]}>
            <Bone width={140} height={12} />
            <Bone height={16} />
            <Bone width="65%" height={16} />
            <View style={styles.between}>
              <Bone width={56} height={22} />
              <Bone width={72} height={12} />
            </View>
          </View>
        ))}
      </View>
    </SkeletonGroup>
  );
}

export function PriceSkeleton() {
  return (
    <SkeletonGroup label={tx('Fiyat yükleniyor', 'Loading price')}>
      <View style={{ gap: space.sm, paddingVertical: space.xs }}>
        <Bone width={180} height={34} />
        <Bone width={150} height={14} />
        <Bone width={120} height={12} />
      </View>
    </SkeletonGroup>
  );
}

const CHART_BARS = [0.35, 0.5, 0.42, 0.6, 0.55, 0.72, 0.64, 0.8, 0.7, 0.88, 0.78, 0.92] as const;

export function ChartSkeleton({ height }: { height: number }) {
  return (
    <SkeletonGroup label={tx('Grafik yükleniyor', 'Loading chart')}>
      <View style={[styles.chart, { height }]}>
        {CHART_BARS.map((share, i) => (
          <View key={i} style={{ flex: 1 }}>
            <Bone height={Math.round(height * share * 0.8)} round={radius.sm / 2} />
          </View>
        ))}
      </View>
    </SkeletonGroup>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.lg,
    minHeight: 76,
    paddingVertical: space.lg,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  card: { borderRadius: radius.lg, borderWidth: StyleSheet.hairlineWidth, padding: space.lg, gap: space.md },
  between: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  chart: { flexDirection: 'row', alignItems: 'flex-end', gap: space.sm, width: '100%' },
});
