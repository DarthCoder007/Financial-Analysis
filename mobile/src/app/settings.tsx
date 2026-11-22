import { router } from 'expo-router';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { API_BASE_URL } from '@/api/config';
import { Icon } from '@/components/Icon';
import { Screen } from '@/components/Screen';
import { AppText, Dot, IconButton } from '@/components/ui';
import { useSettings, useTheme } from '@/theme/settings';
import { buildTheme, type PaletteName, radius, space, type ThemePreference } from '@/theme/tokens';

function Option({
  label,
  hint,
  selected,
  onPress,
  swatch,
}: {
  label: string;
  hint?: string;
  selected: boolean;
  onPress: () => void;
  swatch?: [string, string];
}) {
  const t = useTheme();
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="radio"
      accessibilityState={{ checked: selected }}
      aria-checked={selected}
      style={[styles.option, { borderBottomColor: t.border }]}>
      {swatch ? (
        <View style={{ flexDirection: 'row', gap: 4 }}>
          <Dot color={swatch[0]} size={12} />
          <Dot color={swatch[1]} size={12} />
        </View>
      ) : null}
      <View style={{ flex: 1, gap: 2 }}>
        <AppText variant="callout">{label}</AppText>
        {hint ? (
          <AppText variant="caption" tone="muted">
            {hint}
          </AppText>
        ) : null}
      </View>
      {selected ? <Icon name="check" size={18} strokeWidth={2.6} color={t.text} /> : null}
    </Pressable>
  );
}

const THEMES: { value: ThemePreference; label: string; hint?: string }[] = [
  { value: 'dark', label: 'Koyu', hint: 'Varsayılan' },
  { value: 'light', label: 'Açık' },
  { value: 'system', label: 'Sistem', hint: 'Cihaz ayarını izler' },
];

const PALETTES: { value: PaletteName; label: string; hint: string }[] = [
  { value: 'greenRed', label: 'Yeşil / Kırmızı', hint: 'Varsayılan' },
  { value: 'blueOrange', label: 'Mavi / Turuncu', hint: 'Renk körlüğü için daha ayırt edilebilir' },
];

export default function SettingsScreen() {
  const t = useTheme();
  const settings = useSettings();
  return (
    <Screen>
      <View style={styles.header}>
        <AppText variant="title" style={{ flex: 1 }} accessibilityRole="header">
          Ayarlar
        </AppText>
        <IconButton icon="close" label="Kapat" color={t.text} onPress={() => router.back()} />
      </View>
      <ScrollView contentContainerStyle={{ padding: space.xl, gap: space.xxl }}>
        <View style={[styles.group, { backgroundColor: t.surface, borderColor: t.border }]}>
          <AppText variant="caption" tone="muted" style={styles.groupTitle}>
            GÖRÜNÜM
          </AppText>
          {THEMES.map((o) => (
            <Option key={o.value} label={o.label} hint={o.hint} selected={settings.theme === o.value} onPress={() => settings.setTheme(o.value)} />
          ))}
        </View>
        <View style={[styles.group, { backgroundColor: t.surface, borderColor: t.border }]}>
          <AppText variant="caption" tone="muted" style={styles.groupTitle}>
            YÜKSELİŞ / DÜŞÜŞ RENKLERİ
          </AppText>
          {PALETTES.map((o) => {
            const p = buildTheme(t.mode, o.value);
            return (
              <Option
                key={o.value}
                label={o.label}
                hint={o.hint}
                swatch={[p.up, p.down]}
                selected={settings.palette === o.value}
                onPress={() => settings.setPalette(o.value)}
              />
            );
          })}
        </View>
        <AppText variant="caption" tone="muted">
          Sunucu: {API_BASE_URL}
        </AppText>
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', paddingLeft: space.xl, paddingRight: space.xs, height: 56 },
  group: { borderRadius: radius.lg, borderWidth: StyleSheet.hairlineWidth, paddingHorizontal: space.lg, paddingTop: space.md },
  groupTitle: { letterSpacing: 0.6, marginBottom: space.xs },
  option: { minHeight: 56, flexDirection: 'row', alignItems: 'center', gap: space.md, borderBottomWidth: StyleSheet.hairlineWidth },
});
