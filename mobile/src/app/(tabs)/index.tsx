import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { usePortfolio, useWatchlist } from '@/api/hooks';
import { ClaimNotice } from '@/components/ClaimNotice';
import { MenuButton } from '@/components/MarketDrawer';
import { PortfolioView } from '@/components/PortfolioView';
import { LargeHeader, Screen } from '@/components/Screen';
import { AppText, IconButton, Segmented } from '@/components/ui';
import { WatchlistView } from '@/components/WatchlistView';
import { space } from '@/theme/tokens';

type Section = 'watchlist' | 'portfolio';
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
    </Screen>
  );
}

const styles = StyleSheet.create({
  textButton: { height: 44, paddingHorizontal: space.md, justifyContent: 'center' },
});
