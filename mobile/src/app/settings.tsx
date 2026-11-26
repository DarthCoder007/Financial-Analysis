import * as Clipboard from 'expo-clipboard';
import { router } from 'expo-router';
import { Linking, Platform, Pressable, ScrollView, Share, StyleSheet, View } from 'react-native';

import { describeError } from '@/api/errors';
import { useExportBackup } from '@/api/hooks';
import { useNotificationState, useTestNotification, useToggleNotifications } from '@/api/notifications';
import { useServer } from '@/api/server';
import { useSession } from '@/api/session';
import { Icon } from '@/components/Icon';
import { Screen } from '@/components/Screen';
import { AppText, Dot, IconButton } from '@/components/ui';
import { supported as notificationsSupported } from '@/lib/notifications';
import { useSettings, useTheme } from '@/theme/settings';
import { buildTheme, type PaletteName, radius, space, type ThemeName, type ThemePreference } from '@/theme/tokens';

function Option({
  label,
  hint,
  selected,
  onPress,
  swatch,
  preview,
}: {
  label: string;
  hint?: string;
  selected: boolean;
  onPress: () => void;
  swatch?: [string, string];
  /** Small picture of a theme: its background with its two accents. */
  preview?: ThemeName;
}) {
  const t = useTheme();
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="radio"
      accessibilityState={{ checked: selected }}
      aria-checked={selected}
      style={[styles.option, { borderBottomColor: t.border }]}>
      {preview ? <ThemeSwatch name={preview} /> : null}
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
      {selected ? <Icon name="check" size={18} strokeWidth={2.6} color={t.accent} /> : null}
    </Pressable>
  );
}

function ThemeSwatch({ name }: { name: ThemeName }) {
  const p = buildTheme(name, 'greenRed');
  return (
    <View aria-hidden style={[styles.swatch, { backgroundColor: p.bg, borderColor: p.border }]}>
      <View style={[styles.swatchBar, { backgroundColor: p.accent }]} />
      <View style={{ flexDirection: 'row', gap: 3 }}>
        <Dot color={p.accentAlt} size={6} />
        <Dot color={p.up} size={6} />
      </View>
    </View>
  );
}

function ActionRow({ label, hint, onPress, disabled }: { label: string; hint?: string; onPress: () => void; disabled?: boolean }) {
  const t = useTheme();
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      style={({ pressed }) => [styles.option, { borderBottomColor: t.border, opacity: pressed || disabled ? 0.6 : 1 }]}>
      <View style={{ flex: 1, gap: 2 }}>
        <AppText variant="callout">{label}</AppText>
        {hint ? (
          <AppText variant="caption" tone="muted">
            {hint}
          </AppText>
        ) : null}
      </View>
      <View style={{ transform: [{ rotate: '-90deg' }] }}>
        <Icon name="chevronDown" size={18} color={t.textMuted} />
      </View>
    </Pressable>
  );
}

function NotificationSettings() {
  const state = useNotificationState().data;
  const toggle = useToggleNotifications();
  const test = useTestNotification();
  const t = useTheme();
  const on = state?.choice === true && state.permission === 'granted';
  const blocked = state?.permission === 'denied';
  return (
    <View style={[styles.group, { backgroundColor: t.surface, borderColor: t.border }]}>
      <AppText variant="caption" tone="muted" style={styles.groupTitle}>
        BİLDİRİMLER
      </AppText>
      <Option
        label="Açık"
        hint="Takip ve portföyünüzdeki yüksek öncelikli radar sinyalleri, olumsuz KAP bildirimleri, kurduğunuz alarmlar ve hafta içi sabah bülteni"
        selected={on}
        onPress={() => (blocked ? void Linking.openSettings() : toggle.mutate(true))}
      />
      <Option label="Kapalı" selected={!on} onPress={() => toggle.mutate(false)} />
      {on ? (
        <ActionRow
          label={test.isSuccess ? 'Deneme bildirimi gönderildi' : 'Deneme bildirimi gönder'}
          hint={test.error ? 'Bildirim gösterilemedi' : undefined}
          disabled={test.isPending}
          onPress={() => test.mutate()}
        />
      ) : blocked ? (
        <ActionRow label="Bildirim izni kapalı" hint="Telefon ayarlarından izin verin" onPress={() => void Linking.openSettings()} />
      ) : null}
      <AppText variant="caption" tone="muted" style={styles.groupNote}>
        Uygulama kapalıyken yaklaşık 15 dakikada bir kontrol edilir; telefonun sunucuya ulaşabilmesi gerekir. Sistem, pil
        tasarrufu için bunu geciktirebilir.
      </AppText>
    </View>
  );
}

function BackupSettings() {
  const t = useTheme();
  const share = useExportBackup((text) => Share.share({ title: 'Esvex yedeği', message: text }));
  const copy = useExportBackup((text) => Clipboard.setStringAsync(text));
  const copied = copy.data;
  return (
    <View style={[styles.group, { backgroundColor: t.surface, borderColor: t.border }]}>
      <AppText variant="caption" tone="muted" style={styles.groupTitle}>
        YEDEKLEME
      </AppText>
      {Platform.OS === 'web' ? null : (
        <ActionRow
          label="Dışa aktar"
          hint={share.error ? describeError(share.error).message : 'Takip listesi, portföy ve işlemleri JSON olarak paylaşın'}
          disabled={share.isPending}
          onPress={() => share.mutate()}
        />
      )}
      <ActionRow
        label={copied ? 'Panoya kopyalandı' : 'Panoya kopyala'}
        hint={
          copy.error
            ? describeError(copy.error).message
            : copied
              ? `Takip listesinde ${copied.watchlist.length}, portföyde ${copied.positions.length} varlık${copied.transactions?.length ? `, ${copied.transactions.length} işlem` : ''}`
              : 'Yedeği JSON metni olarak kopyalayın'
        }
        disabled={copy.isPending}
        onPress={() => copy.mutate()}
      />
      <ActionRow label="Yedekten geri yükle" hint="Kopyaladığınız yedeği yapıştırın" onPress={() => router.push('/restore')} />
      <AppText variant="caption" tone="muted" style={styles.groupNote}>
        Yedek; adet, maliyet ve işlemlerinizi şifresiz içerir; yalnızca güvendiğiniz yerlere kaydedin.
      </AppText>
    </View>
  );
}

function AccountSettings() {
  const t = useTheme();
  const { user } = useSession();
  return (
    <View style={[styles.group, { backgroundColor: t.surface, borderColor: t.border }]}>
      <AppText variant="caption" tone="muted" style={styles.groupTitle}>
        HESAP
      </AppText>
      <ActionRow
        label={user ? (user.full_name ?? user.email) : 'Giriş yap veya kayıt ol'}
        hint={user ? (user.full_name ? user.email : 'Hesap bilgileri ve çıkış') : 'Misafir olarak kullanıyorsunuz. Listeleriniz hesabınıza taşınır.'}
        onPress={() => router.push('/account')}
      />
    </View>
  );
}

const THEMES: { value: ThemePreference; label: string; hint?: string }[] = [
  { value: 'dark', label: 'Koyu', hint: 'Varsayılan' },
  { value: 'light', label: 'Açık' },
  { value: 'daisy', label: 'Toz Pembe · Papatya', hint: 'Pastel pembe, papatya süslemeli' },
  { value: 'cyberpunk', label: 'Cyberpunk', hint: 'Neon camgöbeği ve magenta, keskin köşeler' },
  { value: 'midnight', label: 'Midnight Gold', hint: 'Lacivert zemin, şampanya altını vurgular' },
  { value: 'nordic', label: 'Nordic Slate', hint: 'Antrasit zemin, buz mavisi vurgular' },
  { value: 'amoled', label: 'Saf Siyah (AMOLED)', hint: 'Tam siyah zemin; OLED ekranda pil dostu' },
  { value: 'system', label: 'Sistem', hint: 'Cihaz ayarını izler (Koyu / Açık)' },
];

const PALETTES: { value: PaletteName; label: string; hint: string }[] = [
  { value: 'greenRed', label: 'Yeşil / Kırmızı', hint: 'Varsayılan' },
  { value: 'blueOrange', label: 'Mavi / Turuncu', hint: 'Renk körlüğü için daha ayırt edilebilir' },
];

export default function SettingsScreen() {
  const t = useTheme();
  const settings = useSettings();
  const server = useServer();
  return (
    <Screen>
      <View style={styles.header}>
        <AppText variant="title" style={{ flex: 1 }} accessibilityRole="header">
          Ayarlar
        </AppText>
        <IconButton icon="close" label="Kapat" color={t.text} onPress={() => router.back()} />
      </View>
      <ScrollView contentContainerStyle={{ padding: space.xl, gap: space.xxl }}>
        <AccountSettings />
        <View style={[styles.group, { backgroundColor: t.surface, borderColor: t.border }]}>
          <AppText variant="caption" tone="muted" style={styles.groupTitle}>
            GÖRÜNÜM
          </AppText>
          {THEMES.map((o) => (
            <Option
              key={o.value}
              label={o.label}
              hint={o.hint}
              preview={o.value === 'system' ? undefined : o.value}
              selected={settings.theme === o.value}
              onPress={() => settings.setTheme(o.value)}
            />
          ))}
        </View>
        <View style={[styles.group, { backgroundColor: t.surface, borderColor: t.border }]}>
          <AppText variant="caption" tone="muted" style={styles.groupTitle}>
            YÜKSELİŞ / DÜŞÜŞ RENKLERİ
          </AppText>
          {PALETTES.map((o) => {
            const p = buildTheme(t.name, o.value);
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
        {notificationsSupported ? <NotificationSettings /> : null}
        <BackupSettings />
        <View style={[styles.group, { backgroundColor: t.surface, borderColor: t.border }]}>
          <AppText variant="caption" tone="muted" style={styles.groupTitle}>
            SUNUCU
          </AppText>
          <ActionRow label="Sunucu Bağlantısı" hint={server.url} onPress={() => router.push('/server')} />
        </View>
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', paddingLeft: space.xl, paddingRight: space.xs, height: 56 },
  group: { borderRadius: radius.lg, borderWidth: StyleSheet.hairlineWidth, paddingHorizontal: space.lg, paddingTop: space.md },
  groupNote: { paddingVertical: space.md },
  swatch: { width: 34, height: 26, borderRadius: 7, borderWidth: 1, padding: 4, justifyContent: 'space-between' },
  swatchBar: { height: 5, width: 18, borderRadius: 3 },
  groupTitle: { letterSpacing: 0.6, marginBottom: space.xs },
  option: {
    minHeight: 56,
    paddingVertical: space.sm,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
});
