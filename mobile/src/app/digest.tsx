import { router } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import type { MorningDigest } from '@/api/client';
import { useDigest } from '@/api/hooks';
import { Icon } from '@/components/Icon';
import { Disclaimer, Screen } from '@/components/Screen';
import { SearchSkeleton } from '@/components/Skeleton';
import { AppText, Card, CenterState, Dot, IconButton, QueryNotice } from '@/components/ui';
import { tx } from '@/i18n';
import { calendarDay, clockTime, codeOf, displayName, money, pct } from '@/lib/format';
import { directionColors, signDirection } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

function close() {
  if (router.canGoBack()) router.back();
  else router.replace('/');
}

function openAsset(symbol: string) {
  router.push({ pathname: '/asset/[symbol]', params: { symbol } });
}

function CloseRow({ item }: { item: MorningDigest['closes'][number] }) {
  const t = useTheme();
  const [, color] = directionColors(t, signDirection(item.change_1d));
  const code = codeOf(item.symbol);
  return (
    <Pressable
      onPress={() => openAsset(item.symbol)}
      accessibilityRole="button"
      accessibilityLabel={`${code}, ${item.name}, ${tx('son kapanış', 'last close')} ${money(item.close, 'USD', 'NYSE')}, ${pct(item.change_1d)}`}
      style={({ pressed }) => [styles.row, { borderBottomColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <AppText variant="callout" style={{ fontWeight: '600' }}>
          {code}
        </AppText>
        <AppText variant="caption" tone="muted" numberOfLines={1}>
          {item.followed ? displayName(item.name, code) : item.name}
        </AppText>
      </View>
      <View style={{ alignItems: 'flex-end', gap: 2 }}>
        <AppText variant="callout" numeric>
          {money(item.close, 'USD', 'NYSE')}
        </AppText>
        <AppText variant="caption" numeric color={color}>
          {pct(item.change_1d)}
        </AppText>
      </View>
    </Pressable>
  );
}

function DisclosureRow({ item }: { item: MorningDigest['disclosures'][number] }) {
  const t = useTheme();
  const code = codeOf(item.symbol);
  return (
    <Pressable
      onPress={() => void WebBrowser.openBrowserAsync(item.url)}
      accessibilityRole="link"
      accessibilityLabel={`${code} KAP bildirimi: ${item.title}`}
      style={({ pressed }) => [styles.row, { borderBottomColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <AppText variant="callout" style={{ fontWeight: '600' }}>
          {code}
        </AppText>
        <AppText variant="caption" tone="secondary" numberOfLines={3}>
          {item.title}
        </AppText>
      </View>
      <Icon name="external" size={16} color={t.textMuted} />
    </Pressable>
  );
}

function Body({ digest, disclaimer }: { digest: MorningDigest; disclaimer: string }) {
  const t = useTheme();
  const session = digest.closes[0]?.session;
  return (
    <ScrollView contentContainerStyle={styles.body}>
      <AppText variant="footnote" tone="muted" numeric>
        {`${calendarDay(digest.date)} · ${clockTime(Date.parse(digest.generated_at))}${digest.ai_generated ? ` · ${tx('Yapay zeka özeti', 'AI summary')}` : ''}`}
      </AppText>
      <Card style={{ gap: space.lg }}>
        {digest.bullets.map((bullet) => (
          <View key={bullet} style={styles.bullet}>
            <View style={styles.dot}>
              <Dot color={t.textSecondary} size={6} />
            </View>
            <AppText variant="callout" style={{ flex: 1 }}>
              {bullet}
            </AppText>
          </View>
        ))}
      </Card>
      {digest.disclosures.length ? (
        <View>
          <AppText variant="caption" tone="muted">
            {tx('Yeni KAP bildirimleri', 'New KAP disclosures')}
          </AppText>
          {digest.disclosures.map((d) => (
            <DisclosureRow key={d.url} item={d} />
          ))}
        </View>
      ) : null}
      {digest.closes.length && session ? (
        <View>
          <AppText variant="caption" tone="muted" numeric>
            {`${tx('ABD kapanışları', 'US closes')} · ${calendarDay(session)}`}
          </AppText>
          {digest.closes.map((c) => (
            <CloseRow key={c.symbol} item={c} />
          ))}
        </View>
      ) : null}
      <Disclaimer text={disclaimer} />
    </ScrollView>
  );
}

/** Newest morning digest: opened from its notification or from the watchlist. */
export default function DigestScreen() {
  const t = useTheme();
  const query = useDigest();
  return (
    <Screen>
      <View style={styles.header}>
        <AppText variant="title" style={{ flex: 1 }} accessibilityRole="header">
          {tx('Sabah bülteni', 'Morning brief')}
        </AppText>
        <IconButton icon="close" label={tx('Kapat', 'Close')} color={t.text} onPress={close} />
      </View>
      {query.data?.digest ? (
        <Body digest={query.data.digest} disclaimer={query.data.disclaimer} />
      ) : query.data ? (
        <CenterState
          title={tx('Henüz bülten yok', 'No brief yet')}
          message={tx(
            'Hafta içi 09.30’da, takip ettiğiniz ve portföyünüzdeki varlıklarla ilgili gece gelişmeleri burada özetlenir.',
            'On weekdays at 09:30, the overnight news on your watchlist and portfolio is summarised here.',
          )}
        />
      ) : query.error ? (
        <View style={{ padding: space.xl }}>
          <QueryNotice query={query} />
        </View>
      ) : (
        <View style={{ padding: space.xl }}>
          <SearchSkeleton />
        </View>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', paddingLeft: space.xl, paddingRight: space.sm, height: 56 },
  body: { paddingHorizontal: space.xl, paddingTop: space.sm, paddingBottom: space.xxxl, gap: space.xl },
  bullet: { flexDirection: 'row', gap: space.md },
  dot: { paddingTop: 7 },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.lg, minHeight: 60, paddingVertical: space.md, borderBottomWidth: StyleSheet.hairlineWidth },
});
