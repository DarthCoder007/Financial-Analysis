import AsyncStorage from '@react-native-async-storage/async-storage';
import { router, usePathname } from 'expo-router';
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { useRadar } from '@/api/hooks';
import { tx } from '@/i18n';
import { codeOf } from '@/lib/format';
import { setRadarBannerHeight } from '@/lib/overlay';
import { directionColors, RADAR_ICON, RADAR_WORD, triggerText } from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { Icon } from './Icon';
import { AppText, IconButton } from './ui';

const SEEN_KEY = 'finance.radar.seen';

/** Newest `alert_at` (ms) the user has seen; undefined until it is read from storage. */
function useSeen(): [number | undefined, (ms: number) => void] {
  const [seen, setSeen] = useState<number>();
  useEffect(() => {
    let alive = true;
    AsyncStorage.getItem(SEEN_KEY)
      .catch(() => null) // storage unavailable: the banner is merely shown again
      .then((raw) => alive && setSeen(Number(raw) || 0));
    return () => {
      alive = false;
    };
  }, []);
  const mark = (ms: number) => {
    setSeen(ms);
    AsyncStorage.setItem(SEEN_KEY, String(ms)).catch(() => undefined);
  };
  return [seen, mark];
}

/**
 * In-app alert above the tab bar: a new high-priority radar signal of a followed or held asset.
 * Shown until it is opened, dismissed, or the Radar tab is visited.
 */
export function RadarBanner({ bottom }: { bottom: number }) {
  const t = useTheme();
  const radar = useRadar({ mine: true, min_priority: 'high' });
  const [seen, markSeen] = useSeen();
  const onRadar = usePathname() === '/radar';

  const fresh = seen === undefined ? [] : (radar.data?.items ?? []).filter((s) => Date.parse(s.alert_at) > seen);
  const newest = Math.max(0, ...fresh.map((s) => Date.parse(s.alert_at)));
  useEffect(() => {
    if (onRadar && newest) markSeen(newest);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onRadar, newest]);

  const first = fresh[0];
  const shown = !!first && !onRadar;
  useEffect(() => {
    if (!shown) setRadarBannerHeight(0);
    return () => setRadarBannerHeight(0);
  }, [shown]);
  if (!first || onRadar) return null;
  const single = fresh.length === 1;
  const [mark, , soft] = directionColors(t, first.direction);
  const codes = [...new Set(fresh.map((s) => codeOf(s.symbol)))];
  const title = single ? `${codes[0]}: ${RADAR_WORD[first.direction]}` : tx(`${fresh.length} yeni radar sinyali`, `${fresh.length} new radar signals`);
  const message = single
    ? triggerText(first.triggers, first.direction)
    : codes.slice(0, 3).join(', ') + (codes.length > 3 ? tx(` ve ${codes.length - 3} varlık daha`, ` and ${codes.length - 3} more`) : '');
  const open = () => {
    markSeen(newest);
    if (single) router.push({ pathname: '/asset/[symbol]', params: { symbol: first.symbol } });
    else router.navigate('/radar');
  };

  return (
    <View
      accessibilityLiveRegion="polite"
      // the floating summary button of the home screen moves above the banner (lib/overlay.ts)
      onLayout={(e) => setRadarBannerHeight(e.nativeEvent.layout.height + space.md)}
      style={[styles.banner, { bottom: bottom + space.md, backgroundColor: t.surfaceAlt, borderColor: t.border, boxShadow: `0 6px 20px ${t.shadow}` }]}>
      <Pressable
        onPress={open}
        accessibilityRole="button"
        accessibilityLabel={`${tx('Yeni yüksek öncelikli radar sinyali', 'New high-priority radar signal')}. ${title}. ${message}`}
        style={({ pressed }) => [styles.main, pressed && { opacity: 0.6 }]}>
        <View style={[styles.icon, { backgroundColor: single ? soft : t.neutralSoft }]}>
          <Icon name={single ? RADAR_ICON[first.direction] : 'radar'} size={18} strokeWidth={2.4} color={single ? mark : t.text} />
        </View>
        <View style={{ flex: 1, minWidth: 0 }}>
          <AppText variant="callout" numberOfLines={1} style={{ fontWeight: '700' }}>
            {title}
          </AppText>
          <AppText variant="caption" tone="secondary" numberOfLines={1}>
            {message}
          </AppText>
        </View>
      </Pressable>
      <IconButton icon="close" size={16} label={tx('Bildirimi kapat', 'Dismiss notification')} onPress={() => markSeen(newest)} />
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    position: 'absolute',
    left: space.lg,
    right: space.lg,
    maxWidth: 560,
    flexDirection: 'row',
    alignItems: 'center',
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    paddingRight: space.xs,
  },
  main: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md, minHeight: 60 },
  icon: { width: 36, height: 36, borderRadius: radius.md, alignItems: 'center', justifyContent: 'center' },
});
