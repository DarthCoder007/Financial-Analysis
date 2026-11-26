import { router } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import type { WatchlistDailySummary } from '@/api/client';
import { useWatchlistSummary } from '@/api/hooks';
import { Icon } from '@/components/Icon';
import { Disclaimer } from '@/components/Screen';
import { SearchSkeleton } from '@/components/Skeleton';
import { AppText, Card, Dot, IconButton, QueryNotice } from '@/components/ui';
import { clockTime, codeOf, relativeTime } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

function close() {
  if (router.canGoBack()) router.back();
  else router.replace('/');
}

function openAsset(symbol: string) {
  router.push({ pathname: '/asset/[symbol]', params: { symbol } });
}

const FALLBACK_WORD: Record<NonNullable<WatchlistDailySummary['fallback_reason']>, string> = {
  no_api_key: 'yapay zeka kapalı',
  llm_disabled: 'yapay zeka kapalı',
  llm_error: 'yapay zeka yanıt vermedi',
  guard_rejected: 'yapay zeka metni kurallara uymadı',
  budget_exhausted: 'günlük yapay zeka kotası doldu',
};

/** Asset code under a bullet: opens the asset. */
function AssetTag({ symbol }: { symbol: string }) {
  const t = useTheme();
  const code = codeOf(symbol);
  return (
    <Pressable
      onPress={() => openAsset(symbol)}
      accessibilityRole="button"
      accessibilityLabel={`${code} ayrıntısını aç`}
      hitSlop={{ top: 12, bottom: 12, left: 6, right: 6 }}
      style={({ pressed }) => [styles.tag, { backgroundColor: t.surfaceAlt, borderColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
      <AppText variant="caption" style={{ fontWeight: '700' }}>
        {code}
      </AppText>
    </Pressable>
  );
}

function SourceRow({ item }: { item: WatchlistDailySummary['sources'][number] }) {
  const t = useTheme();
  const code = codeOf(item.symbol);
  return (
    <Pressable
      onPress={() => void WebBrowser.openBrowserAsync(item.url)}
      accessibilityRole="link"
      accessibilityLabel={`${code}, ${item.source_name}: ${item.title}`}
      style={({ pressed }) => [styles.row, { borderBottomColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <AppText variant="caption" tone="muted" numberOfLines={1}>
          {`${code} · ${item.kind === 'kap_disclosure' ? 'KAP' : item.source_name} · ${relativeTime(item.published_at)}`}
        </AppText>
        <AppText variant="footnote" numberOfLines={2}>
          {item.title}
        </AppText>
      </View>
      <Icon name="external" size={16} color={t.textMuted} />
    </Pressable>
  );
}

function Body({ summary }: { summary: WatchlistDailySummary }) {
  const t = useTheme();
  const origin = summary.ai_generated
    ? 'Yapay zeka özeti'
    : summary.fallback_reason
      ? `Otomatik şablon metin (${FALLBACK_WORD[summary.fallback_reason]})`
      : 'Otomatik şablon metin';
  return (
    <ScrollView contentContainerStyle={styles.body}>
      <AppText variant="footnote" tone="muted" numeric>
        {`Son ${summary.window_hours} saat · ${clockTime(Date.parse(summary.generated_at))}${summary.status === 'ready' ? ` · ${origin}` : ''}`}
      </AppText>
      {summary.status === 'ready' ? (
        <Card style={{ gap: space.lg }}>
          {summary.bullets.map((bullet) => (
            <View key={bullet.text} style={{ gap: space.sm }}>
              <View style={styles.bullet}>
                <View style={styles.dot}>
                  <Dot color={t.textSecondary} size={6} />
                </View>
                <AppText variant="callout" style={{ flex: 1 }}>
                  {bullet.text}
                </AppText>
              </View>
              <View style={styles.tags}>
                {bullet.symbols.map((s) => (
                  <AssetTag key={s} symbol={s} />
                ))}
              </View>
            </View>
          ))}
        </Card>
      ) : (
        <Card style={{ gap: space.sm, alignItems: 'flex-start' }}>
          <Icon name="news" size={20} color={t.textMuted} />
          <AppText variant="callout" tone="secondary">
            {summary.message}
          </AppText>
        </Card>
      )}
      {summary.note ? (
        <AppText variant="caption" tone="muted">
          {summary.note}
        </AppText>
      ) : null}
      {summary.sources.length ? (
        <View>
          <AppText variant="caption" tone="muted">
            Kaynaklar
          </AppText>
          {summary.sources.map((s) => (
            <SourceRow key={`${s.id}-${s.symbol}`} item={s} />
          ))}
        </View>
      ) : null}
      <Disclaimer text={summary.disclaimer} />
    </ScrollView>
  );
}

/** Daily news summary of the watchlist, opened from the floating button of the home screen. */
export default function NewsSummaryScreen() {
  const t = useTheme();
  const query = useWatchlistSummary(true);
  return (
    <View style={{ flex: 1, backgroundColor: t.bg }}>
      <View style={styles.header}>
        <Icon name="sparkle" size={20} color={t.textSecondary} />
        <AppText variant="title" style={{ flex: 1 }} accessibilityRole="header" numberOfLines={1}>
          AI Haber Özeti
        </AppText>
        <IconButton icon="close" label="Kapat" color={t.text} onPress={close} />
      </View>
      {query.data ? (
        <Body summary={query.data} />
      ) : query.error ? (
        <View style={{ padding: space.xl }}>
          <QueryNotice query={query} />
        </View>
      ) : (
        <View style={{ padding: space.xl, gap: space.md }}>
          <AppText variant="footnote" tone="muted">
            Takip listenizdeki haberler özetleniyor…
          </AppText>
          <SearchSkeleton />
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingLeft: space.xl, paddingRight: space.sm, paddingTop: space.sm, height: 64 },
  body: { paddingHorizontal: space.xl, paddingTop: space.sm, paddingBottom: space.xxxl, gap: space.xl },
  bullet: { flexDirection: 'row', gap: space.md },
  dot: { paddingTop: 7 },
  tags: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm, paddingLeft: space.md + 6 },
  tag: { paddingHorizontal: space.sm, paddingVertical: 3, borderRadius: radius.sm, borderWidth: StyleSheet.hairlineWidth },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.lg, minHeight: 56, paddingVertical: space.md, borderBottomWidth: StyleSheet.hairlineWidth },
});
