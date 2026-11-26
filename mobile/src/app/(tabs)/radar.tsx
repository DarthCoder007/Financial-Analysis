import { router } from 'expo-router';
import { useState } from 'react';
import { FlatList, RefreshControl, View } from 'react-native';

import type { RadarSetup } from '@/api/client';
import { useRadar } from '@/api/hooks';
import { MenuButton } from '@/components/MarketDrawer';
import { PnlBadge } from '@/components/PnlBadge';
import { RadarCard } from '@/components/RadarCard';
import { DisclaimerLine, LargeHeader, Screen } from '@/components/Screen';
import { Scorecard } from '@/components/Scorecard';
import { RadarSkeleton } from '@/components/Skeleton';
import { AppText, CenterState, Chip, IconButton, QueryNotice } from '@/components/ui';
import { tx } from '@/i18n';
import { relativeTime } from '@/lib/format';
import { SETUP_WORD } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

const FILTERS = (): { value: RadarSetup | undefined; label: string }[] => [
  { value: undefined, label: tx('Tümü', 'All') },
  { value: 'technical_news', label: SETUP_WORD.technical_news },
  { value: 'technical', label: SETUP_WORD.technical },
  { value: 'catalyst', label: SETUP_WORD.catalyst },
];

export default function RadarScreen() {
  const t = useTheme();
  const [setup, setSetup] = useState<RadarSetup>();
  const radar = useRadar({ setup });
  const data = radar.data;
  const items = data?.items ?? [];

  return (
    <Screen>
      <LargeHeader
        left={<MenuButton />}
        title="Radar"
        subtitle={data?.scanned_at ? tx(`${data.universe_size} varlık tarandı · ${relativeTime(data.scanned_at)}`, `${data.universe_size} assets scanned · ${relativeTime(data.scanned_at)}`) : undefined}
        right={
          <>
            <PnlBadge />
            <IconButton icon="settings" label={tx('Ayarlar', 'Settings')} onPress={() => router.push('/settings')} />
          </>
        }
      />
      <View style={{ paddingHorizontal: space.xl, paddingBottom: space.md, gap: space.md }}>
        <View style={{ flexDirection: 'row', gap: space.sm, flexWrap: 'wrap' }}>
          {FILTERS().map((f) => (
            <Chip key={f.label} label={f.label} selected={setup === f.value} onPress={() => setSetup(f.value)} />
          ))}
        </View>
        <DisclaimerLine text={data?.disclaimer} />
      </View>
      <FlatList
        data={items}
        keyExtractor={(s) => String(s.id)}
        contentContainerStyle={{ paddingHorizontal: space.xl, paddingBottom: space.xxxl, gap: space.md, flexGrow: 1 }}
        renderItem={({ item }) => <RadarCard signal={item} />}
        refreshControl={
          <RefreshControl refreshing={radar.isRefetching && !radar.isPlaceholderData} onRefresh={() => void radar.refetch()} tintColor={t.accent} colors={[t.accent]} />
        }
        ListHeaderComponent={
          <View style={{ gap: space.md }}>
            {radar.error ? <QueryNotice query={radar} /> : null}
            <Scorecard />
          </View>
        }
        ListEmptyComponent={
          radar.isPending ? (
            <RadarSkeleton />
          ) : !data ? undefined : data.scanned_at ? (
            <CenterState
              title={tx('Şu an kurulum yok', 'No setups right now')}
              message={tx('Kurallara uyan bir varlık bulunduğunda burada görünür.', 'An asset shows up here when it meets the rules.')}
            />
          ) : (
            <CenterState
              title={tx('İlk tarama sürüyor', 'First scan in progress')}
              message={tx('Sonuçlar birkaç dakika içinde burada görünür.', 'Results appear here within a few minutes.')}
            />
          )
        }
        ListFooterComponent={
          items.length ? (
            <AppText variant="caption" tone="muted" style={{ marginTop: space.sm }}>
              {tx('Kurulumlar günlük grafikte ve son haberlerde görülen durumu tarif eder; fiyatın ne yapacağını öngörmez.', 'Setups describe what the daily chart and the latest news show; they do not predict what the price will do.')}
            </AppText>
          ) : undefined
        }
      />
    </Screen>
  );
}
