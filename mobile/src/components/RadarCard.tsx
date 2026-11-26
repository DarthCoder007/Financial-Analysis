import { router } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { memo } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import type { RadarSignal } from '@/api/client';
import { tx } from '@/i18n';
import { codeOf, displayName, relativeTime } from '@/lib/format';
import { CATALYST_WORD, directionColors, flowLabel, RADAR_ICON, RADAR_WORD, triggerText } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { DaisyCorner } from './Botanical';
import { Icon } from './Icon';
import { AppText, Pill } from './ui';

/** Radar list card. On the asset's own page (`onAsset`) it links to the news instead of the asset. */
export const RadarCard = memo(function RadarCard({ signal, onAsset }: { signal: RadarSignal; onAsset?: boolean }) {
  const t = useTheme();
  const [, text] = directionColors(t, signal.direction);
  const code = codeOf(signal.symbol);
  const triggers = triggerText(signal.triggers, signal.direction);
  const mine = signal.in_portfolio ? tx('Portföyünüzde', 'In your portfolio') : signal.in_watchlist ? tx('Takibinizde', 'On your watchlist') : null;
  const footer = [onAsset ? null : mine, signal.mode === 'llm' ? tx('Yapay zeka özeti', 'AI summary') : tx('Kural özeti', 'Rule-based summary')].filter(Boolean).join(' · ');
  const news = signal.catalysts[0];
  const kap = signal.kap_impact;
  const flow = flowLabel(signal.news_flow);
  const kapLabel = kap
    ? ['KAP', kap.catalyst_type === 'diger' ? null : CATALYST_WORD[kap.catalyst_type], relativeTime(kap.published_at)].filter(Boolean).join(' · ')
    : '';

  const body = (
    <>
      <View style={styles.between}>
        <View style={styles.direction}>
          <Icon name={RADAR_ICON[signal.direction]} size={16} strokeWidth={2.6} color={text} />
          <AppText variant="callout" color={text} numberOfLines={1} style={{ fontWeight: '700', flexShrink: 1 }}>
            {RADAR_WORD[signal.direction]}
          </AppText>
        </View>
        <AppText variant="caption" tone="muted">
          {relativeTime(signal.alert_at)}
        </AppText>
      </View>
      {onAsset ? null : (
        <View style={styles.name}>
          <AppText variant="title">{code}</AppText>
          <AppText variant="footnote" tone="muted" numberOfLines={1} style={{ flexShrink: 1 }}>
            {displayName(signal.name, '')}
          </AppText>
        </View>
      )}
      <View style={styles.tags}>
        <Pill label={triggers} color={t.textSecondary} background={t.surfaceAlt} />
        {signal.priority === 'high' ? <Pill label={tx('Yüksek öncelik', 'High priority')} color={t.warnText} background={t.warnSoft} /> : null}
        {flow ? <Pill label={flow} color={t.textSecondary} background={t.surfaceAlt} /> : null}
      </View>
      <AppText variant="body" tone="secondary">
        {signal.summary}
      </AppText>
      {kap ? (
        <View style={[styles.impact, { backgroundColor: t.surfaceAlt }]}>
          <AppText variant="caption" tone="muted">
            {kapLabel}
          </AppText>
          <AppText variant="footnote">{kap.impact_summary}</AppText>
        </View>
      ) : null}
    </>
  );

  return (
    <View style={[styles.card, { backgroundColor: t.surface, borderColor: t.border }]}>
      <DaisyCorner corner="bottomRight" size={88} />
      {onAsset ? (
        body
      ) : (
        <Pressable
          onPress={() => router.push({ pathname: '/asset/[symbol]', params: { symbol: signal.symbol } })}
          accessibilityRole="button"
          accessibilityLabel={`${code}, ${RADAR_WORD[signal.direction]}, ${triggers}${signal.priority === 'high' ? tx(', yüksek öncelik', ', high priority') : ''}${flow ? `, ${flow}` : ''}. ${signal.summary}${kap ? ` ${kapLabel}: ${kap.impact_summary}` : ''}`}
          style={({ pressed }) => ({ gap: space.md, opacity: pressed ? 0.6 : 1 })}>
          {body}
        </Pressable>
      )}
      {onAsset && news ? (
        <Pressable
          onPress={() => void WebBrowser.openBrowserAsync(news.url)}
          accessibilityRole="link"
          accessibilityLabel={`${news.source_name}: ${news.title}. ${tx('Kaynağı aç', 'Open source')}`}
          style={({ pressed }) => [styles.news, { borderTopColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
          <View style={{ flex: 1, gap: 2 }}>
            <AppText variant="caption" tone="muted">
              {news.source_name} · {relativeTime(news.published_at)}
            </AppText>
            <AppText variant="footnote" numberOfLines={2}>
              {news.title}
            </AppText>
          </View>
          <Icon name="external" size={16} color={t.textMuted} />
        </Pressable>
      ) : null}
      <AppText variant="caption" tone="muted">
        {footer}
      </AppText>
    </View>
  );
});

const styles = StyleSheet.create({
  card: { borderRadius: radius.lg, borderWidth: StyleSheet.hairlineWidth, padding: space.lg, gap: space.md, overflow: 'hidden' },
  between: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space.sm },
  direction: { flexDirection: 'row', alignItems: 'center', gap: 6, flexShrink: 1 },
  name: { flexDirection: 'row', alignItems: 'baseline', gap: space.sm },
  tags: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  impact: { gap: 2, borderRadius: radius.md, paddingHorizontal: space.md, paddingVertical: space.sm },
  news: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44, borderTopWidth: StyleSheet.hairlineWidth, paddingTop: space.md },
});
