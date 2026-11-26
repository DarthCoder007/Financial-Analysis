import { router } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { Animated, Easing, Modal, Platform, Pressable, ScrollView, StyleSheet, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useFxRates } from '@/api/hooks';
import { tx } from '@/i18n';
import { useReducedMotion } from '@/lib/motion';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { Icon, type IconName } from './Icon';
import { LiveRatesBand } from './LiveRates';
import { PressScale } from './PressScale';
import { DisclaimerLine } from './Screen';
import { AppText, IconButton } from './ui';

const MAX_WIDTH = 340;
const DURATION_MS = 240;

type Entry = { title: string; hint: string; icon: IconName; open: () => void };
const ENTRIES = (): readonly Entry[] => [
  {
    title: tx('Hisseler', 'Stocks'),
    hint: tx('BIST ve ABD hisseleri', 'BIST and US stocks'),
    icon: 'chart',
    open: () => router.push({ pathname: '/discover/[category]', params: { category: 'stocks' } }),
  },
  {
    title: tx('Fonlar', 'Funds'),
    hint: tx('TEFAS yatırım fonları', 'TEFAS mutual funds'),
    icon: 'layers',
    open: () => router.push({ pathname: '/discover/[category]', params: { category: 'funds' } }),
  },
  {
    title: tx('Kaldıraçlı İşlemler', 'Leveraged'),
    hint: tx('Kaldıraçlı ETF’ler · yüksek risk', 'Leveraged ETFs · high risk'),
    icon: 'bolt',
    open: () => router.push({ pathname: '/discover/[category]', params: { category: 'leveraged' } }),
  },
  { title: tx('Döviz', 'FX'), hint: tx('Canlı kurlar ve kur çevirici', 'Live rates and currency converter'), icon: 'exchange', open: () => router.push('/currencies') },
];

/** "≡" of the main screens with the drawer it opens. */
export function MenuButton() {
  const [mounted, setMounted] = useState(false);
  const reduced = useReducedMotion(); // asked before the drawer opens: its answer takes a moment
  return (
    <>
      <IconButton icon="menu" size={24} label={tx('Piyasa menüsünü aç', 'Open market menu')} onPress={() => setMounted(true)} />
      {mounted ? <MarketDrawer reduced={reduced} onClosed={() => setMounted(false)} /> : null}
    </>
  );
}

function MarketDrawer({ reduced, onClosed }: { reduced: boolean; onClosed: () => void }) {
  const t = useTheme();
  const insets = useSafeAreaInsets();
  const width = Math.min(MAX_WIDTH, useWindowDimensions().width * 0.88);
  const [progress] = useState(() => new Animated.Value(0));
  const leaving = useRef(false);
  const rates = useFxRates();

  const animate = (toValue: number, done?: () => void) => {
    Animated.timing(progress, {
      toValue,
      duration: reduced ? 0 : DURATION_MS,
      easing: toValue ? Easing.out(Easing.cubic) : Easing.in(Easing.cubic),
      useNativeDriver: Platform.OS !== 'web',
    }).start(() => done?.());
  };

  useEffect(() => {
    animate(1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** A screen is only opened after the drawer is gone: iOS cannot present two things at once. */
  const close = (then?: () => void) => {
    if (leaving.current) return;
    leaving.current = true;
    animate(0, () => {
      onClosed();
      then?.();
    });
  };

  const translateX = progress.interpolate({ inputRange: [0, 1], outputRange: [-width, 0] });
  /** Rows slide in one after another while the panel opens. */
  const stagger = (i: number) => ({
    opacity: progress.interpolate({ inputRange: [0, Math.min(0.9, 0.35 + i * 0.1), 1], outputRange: [0, 0, 1] }),
    transform: [{ translateX: progress.interpolate({ inputRange: [0, 1], outputRange: [-16 - i * 6, 0] }) }],
  });

  return (
    <Modal transparent visible animationType="none" statusBarTranslucent navigationBarTranslucent onRequestClose={() => close()}>
      <View style={styles.root}>
        <Animated.View style={[StyleSheet.absoluteFill, { backgroundColor: t.scrim, opacity: progress }]}>
          <Pressable style={styles.backdrop} onPress={() => close()} accessibilityRole="button" accessibilityLabel={tx('Menüyü kapat', 'Close menu')} />
        </Animated.View>
        <Animated.View
          accessibilityViewIsModal
          style={[
            styles.panel,
            { width, backgroundColor: t.bg, borderRightColor: t.border, paddingTop: insets.top, paddingLeft: insets.left, transform: [{ translateX }] },
          ]}>
          <View style={styles.header}>
            <AppText variant="title" accessibilityRole="header" style={{ flex: 1 }}>
              {tx('Piyasalar', 'Markets')}
            </AppText>
            <IconButton icon="close" label={tx('Menüyü kapat', 'Close menu')} onPress={() => close()} />
          </View>
          <ScrollView contentContainerStyle={{ padding: space.lg, paddingTop: space.xs, paddingBottom: insets.bottom + space.xl, gap: space.lg }}>
            <LiveRatesBand rates={rates} onPress={() => close(() => router.push('/currencies'))} />
            <View>
              {ENTRIES().map((e, i) => (
                <Animated.View key={e.title} style={stagger(i)}>
                  <PressScale
                    to={0.98}
                    onPress={() => close(e.open)}
                    accessibilityRole="button"
                    accessibilityLabel={`${e.title}. ${e.hint}`}
                    style={({ pressed }) => [styles.entry, { borderBottomColor: t.border }, pressed && { opacity: 0.6 }]}>
                    <View style={[styles.entryIcon, { backgroundColor: t.surfaceAlt }]}>
                      <Icon name={e.icon} size={20} color={t.text} />
                    </View>
                    <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
                      <AppText variant="headline">{e.title}</AppText>
                      <AppText variant="caption" tone="muted">
                        {e.hint}
                      </AppText>
                    </View>
                    <Icon name="chevronRight" size={18} color={t.textMuted} />
                  </PressScale>
                </Animated.View>
              ))}
            </View>
            <Animated.View style={stagger(ENTRIES().length)}>
              <PressScale
                to={0.97}
                onPress={() => close(() => router.push('/academy'))}
                accessibilityRole="button"
                accessibilityLabel={tx(
                  'Eğitim. Finansal okuryazarlık rehberi: hisse, fon, döviz, kaldıraç ve Esvex göstergeleri',
                  'Academy. Financial literacy guide: stocks, funds, FX, leverage and Esvex indicators',
                )}
                style={({ pressed }) => [
                  styles.academy,
                  { backgroundColor: t.accentSoft, borderColor: t.accent, borderRadius: t.cardRadius, opacity: pressed ? 0.75 : 1 },
                ]}>
                <View style={[styles.entryIcon, { backgroundColor: t.accent }]}>
                  <Icon name="book" size={20} color={t.onAccent} />
                </View>
                <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
                  <AppText variant="headline">{tx('Eğitim', 'Academy')}</AppText>
                  <AppText variant="caption" tone="secondary">
                    {tx('Finansal okuryazarlık rehberi', 'Financial literacy guide')}
                  </AppText>
                </View>
                <Icon name="chevronRight" size={18} color={t.accent} />
              </PressScale>
            </Animated.View>
            <DisclaimerLine text={rates.data?.disclaimer} />
          </ScrollView>
        </Animated.View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1 },
  backdrop: { flex: 1 },
  panel: { position: 'absolute', top: 0, bottom: 0, left: 0, borderRightWidth: StyleSheet.hairlineWidth },
  header: { flexDirection: 'row', alignItems: 'center', paddingLeft: space.lg, paddingRight: space.sm, minHeight: 56 },
  entry: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 68, borderBottomWidth: StyleSheet.hairlineWidth },
  academy: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 68, paddingHorizontal: space.md, borderWidth: 1 },
  entryIcon: { width: 40, height: 40, borderRadius: radius.md, alignItems: 'center', justifyContent: 'center' },
});
