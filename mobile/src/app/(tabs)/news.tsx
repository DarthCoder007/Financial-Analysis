import { router } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { memo, useMemo, useState } from 'react';
import { ActivityIndicator, FlatList, Pressable, RefreshControl, StyleSheet, View } from 'react-native';

import type { NewsItem } from '@/api/client';
import { type NewsKind, useNewsFeed, usePortfolio } from '@/api/hooks';
import { Icon } from '@/components/Icon';
import { MenuButton } from '@/components/MarketDrawer';
import { DisclaimerLine, LargeHeader, Screen } from '@/components/Screen';
import { NewsSkeleton } from '@/components/Skeleton';
import { AppText, CenterState, Chip, Dot, IconButton, QueryNotice } from '@/components/ui';
import { tx } from '@/i18n';
import { codeOf, relativeTime } from '@/lib/format';
import { directionColors, SENTIMENT_WORD } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

const KINDS = (): { value: NewsKind; label: string }[] => [
  { value: 'all', label: tx('Tümü', 'All') },
  { value: 'news', label: tx('Piyasa', 'Market') },
  { value: 'kap_disclosure', label: 'KAP' },
];

const NewsCard = memo(function NewsCard({ item, open, onToggle }: { item: NewsItem; open: boolean; onToggle: () => void }) {
  const t = useTheme();
  const s = item.sentiment;
  const material = s?.is_financially_material ?? false;
  const [dot, textColor] = s && material ? directionColors(t, s.label === 'neutral' ? 'neutral' : s.label) : [t.neutral, t.textMuted];
  const sentimentLabel = !s ? tx('Skorlanmadı', 'Not scored') : material ? SENTIMENT_WORD[s.label] : tx('Etkisi düşük', 'Low impact');
  const first = item.symbols[0];
  const isKap = item.kind === 'kap_disclosure';

  return (
    <View style={[styles.card, { backgroundColor: t.surface, borderColor: t.border }]}>
      <Pressable
        onPress={onToggle}
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={`${item.source_name}, ${relativeTime(item.published_at)}. ${item.title}. ${sentimentLabel}`}
        style={{ gap: space.sm }}>
        <View style={styles.metaRow}>
          {isKap ? (
            <View style={[styles.kapTag, { backgroundColor: t.surfaceAlt }]}>
              <AppText variant="caption" tone="secondary" style={{ fontWeight: '700', fontSize: 11 }}>
                KAP
              </AppText>
            </View>
          ) : null}
          <AppText variant="caption" tone="muted" numberOfLines={1} style={{ flexShrink: 1 }}>
            {item.source_name} · {relativeTime(item.published_at)}
          </AppText>
        </View>
        <AppText variant="headline" numberOfLines={open ? undefined : 3} style={{ fontSize: 15, lineHeight: 21 }}>
          {item.title}
        </AppText>
      </Pressable>

      <View style={styles.footer}>
        {first ? (
          <Pressable
            onPress={() => router.push({ pathname: '/asset/[symbol]', params: { symbol: first } })}
            accessibilityRole="button"
            accessibilityLabel={tx(`${first} detayını aç`, `Open ${first} details`)}
            hitSlop={8}
            style={[styles.symbolTag, { borderColor: t.border }]}>
            <AppText variant="caption" style={{ fontWeight: '600' }}>
              {codeOf(first)}
              {item.symbols.length > 1 ? (
                <AppText variant="caption" tone="muted">{`  +${item.symbols.length - 1}`}</AppText>
              ) : null}
            </AppText>
          </Pressable>
        ) : (
          <AppText variant="caption" tone="muted">
            {tx('Genel piyasa', 'Broad market')}
          </AppText>
        )}
        <View style={styles.sentiment}>
          <Dot color={dot} />
          <AppText variant="caption" color={textColor} style={{ fontWeight: '600' }}>
            {sentimentLabel}
          </AppText>
        </View>
      </View>

      {open ? (
        <View style={[styles.detail, { borderTopColor: t.border }]}>
          {s?.reason ? (
            <View style={{ gap: 4 }}>
              <AppText variant="caption" tone="muted">
                {tx('Model değerlendirmesi', 'Model assessment')}
              </AppText>
              <AppText variant="footnote" tone="secondary">
                {s.reason}
              </AppText>
            </View>
          ) : null}
          {item.summary ? (
            <AppText variant="footnote" tone="secondary" numberOfLines={5}>
              {item.summary}
            </AppText>
          ) : null}
          <Pressable
            onPress={() => WebBrowser.openBrowserAsync(item.url)}
            accessibilityRole="link"
            style={styles.link}>
            <AppText variant="callout" style={{ fontWeight: '600' }}>
              {tx('Kaynağı aç', 'Open source')}
            </AppText>
            <Icon name="external" size={16} color={t.text} />
          </Pressable>
        </View>
      ) : null}
    </View>
  );
});

export default function NewsScreen() {
  const t = useTheme();
  const [kind, setKind] = useState<NewsKind>('all');
  const [onlyMaterial, setOnlyMaterial] = useState(false);
  const [mine, setMine] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const feed = useNewsFeed(kind, mine);
  const held = usePortfolio().data?.positions.length;

  const items = useMemo(() => {
    const all = feed.data?.pages.flatMap((p) => p.items) ?? [];
    return onlyMaterial ? all.filter((i) => i.sentiment?.is_financially_material) : all;
  }, [feed.data, onlyMaterial]);

  return (
    <Screen>
      <LargeHeader left={<MenuButton />} title={tx('Haberler', 'News')} subtitle={tx('Piyasa haberleri ve KAP bildirimleri', 'Market news and KAP disclosures')} right={<IconButton icon="settings" label={tx('Ayarlar', 'Settings')} onPress={() => router.push('/settings')} />} />
      <View style={{ flexDirection: 'row', gap: space.sm, flexWrap: 'wrap', paddingHorizontal: space.xl, paddingBottom: space.md }}>
        {KINDS().map((k) => (
          <Chip key={k.value} label={k.label} selected={kind === k.value} onPress={() => setKind(k.value)} />
        ))}
        <Chip label={tx('Önemli', 'Material')} selected={onlyMaterial} onPress={() => setOnlyMaterial((v) => !v)} />
        <Chip label={tx('Portföyüm', 'My portfolio')} selected={mine} onPress={() => setMine((v) => !v)} />
      </View>
      <View style={{ paddingHorizontal: space.xl, paddingBottom: space.md }}>
        <DisclaimerLine text={feed.data?.pages[0]?.disclaimer} />
      </View>
      <FlatList
        data={items}
        keyExtractor={(i) => i.id}
        contentContainerStyle={{ paddingHorizontal: space.xl, paddingBottom: space.xxxl, gap: space.md, flexGrow: 1 }}
        renderItem={({ item }) => (
          <NewsCard item={item} open={openId === item.id} onToggle={() => setOpenId((cur) => (cur === item.id ? null : item.id))} />
        )}
        onEndReachedThreshold={0.4}
        onEndReached={() => {
          if (feed.hasNextPage && !feed.isFetchingNextPage) feed.fetchNextPage();
        }}
        refreshControl={<RefreshControl refreshing={feed.isRefetching && !feed.isFetchingNextPage} onRefresh={() => void feed.refetch()} tintColor={t.accent} colors={[t.accent]} />}
        ListHeaderComponent={feed.error ? <QueryNotice query={feed} /> : undefined}
        ListEmptyComponent={
          feed.isPending ? (
            <NewsSkeleton />
          ) : feed.error ? undefined : (
            <CenterState
              message={
                mine && held === 0
                  ? tx('Portföyünüze varlık eklediğinizde haberleri ve KAP bildirimleri burada görünür.', 'When you add assets to your portfolio, their news and KAP disclosures appear here.')
                  : onlyMaterial
                    ? tx('Yüklenen kayıtlarda finansal önemi olan haber yok.', 'None of the loaded items is financially material.')
                    : mine
                      ? tx('Portföyünüzdeki varlıklarla ilgili haber yok.', 'No news about the assets in your portfolio.')
                      : tx('Henüz haber yok.', 'No news yet.')
              }
            />
          )
        }
        ListFooterComponent={
          feed.isFetchingNextPage ? (
            <ActivityIndicator style={{ marginVertical: space.lg }} color={t.accent} />
          ) : items.length ? (
            <AppText variant="caption" tone="muted" style={{ marginTop: space.sm }}>
              {tx('Her kayıt bir kez skorlanır; “Etkisi düşük” kayıtlar analiz skoruna girmez.', 'Each item is scored once; “Low impact” items do not enter the analysis score.')}
            </AppText>
          ) : undefined
        }
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: radius.lg, borderWidth: StyleSheet.hairlineWidth, padding: space.lg, gap: space.md },
  metaRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  kapTag: { paddingHorizontal: 6, paddingVertical: 2, borderRadius: 5 },
  footer: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space.sm },
  symbolTag: { borderWidth: StyleSheet.hairlineWidth, borderRadius: 7, paddingHorizontal: 8, paddingVertical: 4 },
  sentiment: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  detail: { borderTopWidth: StyleSheet.hairlineWidth, paddingTop: space.md, gap: space.md },
  link: { flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: 36 },
});
