import { useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet, View } from 'react-native';

import { tx } from '@/i18n';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { Icon } from './Icon';
import { Bone, SkeletonGroup } from './Skeleton';
import { AppText } from './ui';

type Stage = { at: number; label: string };

/** Pipeline order with typical start times (ms). The API answers once, so the steps follow the clock,
 *  not server events; the last one stays active until the report arrives. */
const STOCK_STAGES = (): readonly Stage[] => [
  { at: 0, label: tx('Teknik veriler okunuyor…', 'Reading technical data…') },
  { at: 2_000, label: tx('Haberler ve KAP bildirimleri taranıyor…', 'Scanning news and KAP disclosures…') },
  { at: 5_000, label: tx('Haberler yorumlanıyor…', 'Interpreting the news…') },
  { at: 9_000, label: tx('Senaryolar hesaplanıyor…', 'Calculating scenarios…') },
  { at: 11_000, label: tx('Özet yazılıyor…', 'Writing the summary…') },
];
const FUND_STAGES = (): readonly Stage[] => [
  { at: 0, label: tx('Fon fiyatları okunuyor…', 'Reading fund prices…') },
  { at: 2_500, label: tx('Senaryolar hesaplanıyor…', 'Calculating scenarios…') },
  { at: 4_500, label: tx('Özet yazılıyor…', 'Writing the summary…') },
];
const SLOW_MS = 20_000;

function useElapsed(): number {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const start = Date.now();
    const id = setInterval(() => setElapsed(Date.now() - start), 500);
    return () => clearInterval(id);
  }, []);
  return elapsed;
}

/** Shown while the first analysis of an asset is being produced (typically 8–15 s). */
export function AnalysisProgress({ fund }: { fund: boolean }) {
  const t = useTheme();
  const elapsed = useElapsed();
  const stages = fund ? FUND_STAGES() : STOCK_STAGES();
  const active = stages.reduce((found, stage, i) => (elapsed >= stage.at ? i : found), 0);

  return (
    <View style={{ gap: space.xl }}>
      <View style={{ gap: space.sm }}>
        <AppText variant="caption" tone="muted">
          {tx('Analiz hazırlanıyor', 'Preparing analysis')}
        </AppText>
        <View accessibilityLiveRegion="polite" accessible accessibilityLabel={stages[active]?.label}>
          {stages.map((stage, i) => (
            <View key={stage.label} style={styles.stage}>
              <View style={styles.mark}>
                {i < active ? (
                  <Icon name="check" size={16} strokeWidth={2.6} color={t.textMuted} />
                ) : i === active ? (
                  <ActivityIndicator size="small" color={t.accent} />
                ) : (
                  <View style={[styles.pending, { borderColor: t.border }]} />
                )}
              </View>
              <AppText variant="callout" tone={i === active ? 'primary' : 'muted'} style={i === active ? styles.activeText : undefined}>
                {stage.label}
              </AppText>
            </View>
          ))}
        </View>
      </View>
      <SkeletonGroup label={tx('Analiz yükleniyor', 'Loading analysis')}>
        <View style={{ gap: space.md }}>
          <Bone width={130} height={24} />
          <Bone height={10} round={radius.pill} />
          <Bone height={14} />
          <Bone height={14} />
          <Bone width="60%" height={14} />
        </View>
      </SkeletonGroup>
      <AppText variant="caption" tone="muted">
        {elapsed >= SLOW_MS
          ? tx('Haber yoğunluğu nedeniyle beklenenden uzun sürüyor. Bu ekranda bekleyebilirsiniz.', 'Taking longer than usual because of heavy news flow. You can wait on this screen.')
          : tx('İlk analiz genellikle 8–15 saniye sürer; sonra 30 dakika boyunca hazır bekler.', 'The first analysis usually takes 8–15 seconds; then it stays ready for 30 minutes.')}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  stage: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 30 },
  mark: { width: 20, alignItems: 'center' },
  pending: { width: 8, height: 8, borderRadius: 4, borderWidth: 1.5 },
  activeText: { fontWeight: '600' },
});
