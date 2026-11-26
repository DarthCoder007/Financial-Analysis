import AsyncStorage from '@react-native-async-storage/async-storage';
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import type { BreakingItem } from '@/api/client';
import { useBreakingNews } from '@/api/hooks';
import { localized, tx } from '@/i18n';
import { codeOf, relativeTime } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { Icon } from './Icon';
import { AppText, IconButton } from './ui';

const KEY = 'finance.breaking.dismissed.v1';
/** Ids older than the server's 24-hour window can never come back; keep the list short. */
const KEEP = 60;

const REASON = localized<Record<BreakingItem['reason'], string>>({
  tr: { critical_kap: 'Önemli KAP bildirimi', strong_news: 'Güçlü haber akışı' },
  en: { critical_kap: 'Major KAP disclosure', strong_news: 'Strong news flow' },
});

function useDismissed() {
  const [ids, setIds] = useState<string[] | null>(null);
  useEffect(() => {
    AsyncStorage.getItem(KEY)
      .then((raw) => {
        const parsed: unknown = raw ? JSON.parse(raw) : [];
        setIds(Array.isArray(parsed) ? parsed.filter((v): v is string => typeof v === 'string') : []);
      })
      .catch(() => setIds([]));
  }, []);
  const dismiss = (id: string) => {
    const next = [id, ...(ids ?? []).filter((v) => v !== id)].slice(0, KEEP);
    setIds(next);
    void AsyncStorage.setItem(KEY, JSON.stringify(next)).catch(() => undefined);
  };
  return { ids, dismiss };
}

/**
 * The newest important development of a followed or held asset in the last 24 hours: a critical
 * KAP disclosure or a strongly directional single-company news item, both decided by the server.
 * Tapping opens the asset; the cross hides that item for good on this device.
 */
export function BreakingBanner() {
  const t = useTheme();
  const query = useBreakingNews();
  const { ids, dismiss } = useDismissed();
  if (!query.data || ids === null) return null;
  const open = query.data.items.filter((i) => !ids.includes(i.id));
  const item = open[0];
  if (!item) return null;
  const code = codeOf(item.symbol);
  const more = open.length - 1;
  const owner = item.in_portfolio ? tx('Portföyünüzde', 'In your portfolio') : tx('Takip listenizde', 'On your watchlist');

  return (
    <View
      style={[styles.banner, { backgroundColor: t.warnSoft, borderColor: t.warn }]}
      accessibilityLiveRegion="polite">
      <Pressable
        onPress={() => router.push({ pathname: '/asset/[symbol]', params: { symbol: item.symbol } })}
        accessibilityRole="button"
        accessibilityLabel={tx(
          `Acil gelişme. ${code}, ${REASON[item.reason]}: ${item.title}. ${owner}. Ayrıntı için dokunun.`,
          `Breaking. ${code}, ${REASON[item.reason]}: ${item.title}. ${owner}. Tap for details.`,
        )}
        style={({ pressed }) => [styles.body, { opacity: pressed ? 0.6 : 1 }]}>
        <View style={styles.icon}>
          <Icon name="alert" size={18} color={t.warnText} />
        </View>
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <AppText variant="caption" numberOfLines={1} color={t.warnText} style={{ fontWeight: '700' }}>
            {`${tx('Acil gelişme', 'Breaking')} · ${code}`}
          </AppText>
          <AppText variant="footnote" numberOfLines={2}>
            {item.title}
          </AppText>
          <AppText variant="caption" tone="muted" numeric numberOfLines={1}>
            {`${REASON[item.reason]} · ${item.source_name} · ${relativeTime(item.published_at)}${more > 0 ? ` · +${more} ${tx('gelişme', 'more')}` : ''}`}
          </AppText>
        </View>
      </Pressable>
      <IconButton icon="close" size={16} label={tx(`${code} uyarısını kapat`, `Dismiss ${code} alert`)} color={t.textSecondary} onPress={() => dismiss(item.id)} />
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    paddingLeft: space.md,
  },
  body: { flex: 1, minWidth: 0, flexDirection: 'row', gap: space.md, paddingVertical: space.md },
  icon: { paddingTop: 1 },
});
