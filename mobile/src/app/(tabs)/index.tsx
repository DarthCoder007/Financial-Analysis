import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { usePortfolio, useWatchlist } from '@/api/hooks';
import { ClaimNotice } from '@/components/ClaimNotice';
import { MenuButton } from '@/components/MarketDrawer';
import { PortfolioView } from '@/components/PortfolioView';
import { LargeHeader, Screen } from '@/components/Screen';
import { Icon } from '@/components/Icon';
import { AppText, IconButton, Segmented } from '@/components/ui';
import { WatchlistView } from '@/components/WatchlistView';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

type Section = 'watchlist' | 'portfolio';

/** Floating button for the AI news summary of the watchlist; the list leaves room below its last row. */
function SummaryButton() {
  const t = useTheme();
  return (
    <Pressable
      onPress={() => router.push('/news-summary')}
      accessibilityRole="button"
      accessibilityLabel="AI haber özeti: takip listenizdeki varlıkların son 24 saatteki haberleri"
      hitSlop={6}
      style={({ pressed }) => [
        styles.fab,
        { backgroundColor: t.accent, boxShadow: `0 6px 18px ${t.shadow}`, opacity: pressed ? 0.75 : 1 },
      ]}>
      <Icon name="sparkle" size={18} color={t.onAccent} />
      <AppText variant="callout" color={t.onAccent} style={{ fontWeight: '700' }} numberOfLines={1}>
        AI Haber Özeti
      </AppText>
    </Pressable>
  );
}
const SECTIONS: { value: Section; label: string }[] = [
  { value: 'watchlist', label: 'Takip Listesi' },
  { value: 'portfolio', label: 'Portföyüm' },
];

export default function HomeScreen() {
  const [section, setSection] = useState<Section>('watchlist');
  const [query, setQuery] = useState('');
  const [editing, setEditing] = useState(false);
  const watched = useWatchlist().data?.items.length ?? 0;
  const held = usePortfolio().data?.positions.length ?? 0;
  const onPortfolio = section === 'portfolio';
  const count = onPortfolio ? held : watched;

  return (
    <Screen>
      <LargeHeader
        left={<MenuButton />}
        title={onPortfolio ? 'Portföyüm' : 'Takip'}
        subtitle={count ? `${count} varlık` : undefined}
        right={
          <>
            {onPortfolio ? (
              held ? <IconButton icon="plus" label="Portföye varlık ekle" onPress={() => router.push('/position')} /> : null
            ) : watched && !query.trim() ? (
              <Pressable onPress={() => setEditing((v) => !v)} accessibilityRole="button" style={styles.textButton}>
                <AppText variant="callout" style={{ fontWeight: '600' }}>
                  {editing ? 'Bitti' : 'Düzenle'}
                </AppText>
              </Pressable>
            ) : null}
            <IconButton icon="settings" label="Ayarlar" onPress={() => router.push('/settings')} />
          </>
        }
      />
      <View style={{ paddingHorizontal: space.xl, paddingBottom: space.md, gap: space.md }}>
        <ClaimNotice />
        <Segmented
          label="Takip listesi veya portföy"
          options={SECTIONS}
          value={section}
          onChange={(v) => {
            setSection(v);
            setEditing(false);
          }}
          fill
        />
      </View>
      {onPortfolio ? (
        <PortfolioView />
      ) : (
        <WatchlistView query={query} setQuery={setQuery} editing={editing} setEditing={setEditing} />
      )}
      {!onPortfolio && watched > 0 && !editing && !query.trim() ? <SummaryButton /> : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  textButton: { height: 44, paddingHorizontal: space.md, justifyContent: 'center' },
  fab: {
    position: 'absolute',
    right: space.lg,
    bottom: space.lg,
    height: 48,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    paddingHorizontal: space.lg,
    borderRadius: radius.pill,
  },
});
