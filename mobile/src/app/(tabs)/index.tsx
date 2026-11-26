import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Animated, Platform, Pressable, StyleSheet, View } from 'react-native';

import { usePortfolio, useWatchlist } from '@/api/hooks';
import { ClaimNotice } from '@/components/ClaimNotice';
import { MenuButton } from '@/components/MarketDrawer';
import { PortfolioView } from '@/components/PortfolioView';
import { LargeHeader, Screen } from '@/components/Screen';
import { Icon } from '@/components/Icon';
import { PressScale } from '@/components/PressScale';
import { AppText, IconButton, Segmented } from '@/components/ui';
import { WatchlistView } from '@/components/WatchlistView';
import { type HomeSection, setHomeSection, useHomeSection } from '@/lib/homeSection';
import { useReducedMotion } from '@/lib/motion';
import { useRadarBannerHeight } from '@/lib/overlay';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';


/** Floating button for the AI news summary of the watchlist; the list leaves room below its last row. */
function SummaryButton() {
  const t = useTheme();
  const reduced = useReducedMotion();
  const banner = useRadarBannerHeight();
  const [lift] = useState(() => new Animated.Value(0));
  // The radar banner floats over the bottom of this screen: the button stacks above it instead of under it.
  useEffect(() => {
    const toValue = banner > 0 ? -(banner + space.xs) : 0;
    if (reduced) lift.setValue(toValue);
    else Animated.spring(lift, { toValue, useNativeDriver: Platform.OS !== 'web', speed: 16, bounciness: 6 }).start();
  }, [banner, reduced, lift]);
  return (
    <Animated.View style={[styles.fabSpot, { transform: [{ translateY: lift }] }]}>
      <PressScale
        to={0.94}
        onPress={() => router.push('/news-summary')}
        accessibilityRole="button"
        accessibilityLabel="AI haber özeti: takip listenizdeki varlıkların son 24 saatteki haberleri"
        hitSlop={6}
        style={({ pressed }) => [
          styles.fab,
          { backgroundColor: t.accent, boxShadow: `0 6px 18px ${t.shadow}`, opacity: pressed ? 0.85 : 1 },
        ]}>
        <Icon name="sparkle" size={18} color={t.onAccent} />
        <AppText variant="callout" color={t.onAccent} style={{ fontWeight: '700' }} numberOfLines={1}>
          AI Haber Özeti
        </AppText>
      </PressScale>
    </Animated.View>
  );
}
const SECTIONS: { value: HomeSection; label: string }[] = [
  { value: 'watchlist', label: 'Takip Listesi' },
  { value: 'portfolio', label: 'Portföyüm' },
];

export default function HomeScreen() {
  const section = useHomeSection();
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
            setHomeSection(v);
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
  fabSpot: { position: 'absolute', right: space.lg, bottom: space.lg },
  fab: {
    height: 48,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    paddingHorizontal: space.lg,
    borderRadius: radius.pill,
  },
});
