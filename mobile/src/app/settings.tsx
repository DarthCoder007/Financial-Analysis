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
import { type Lang, setLang, tx, useLang } from '@/i18n';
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
        {tx('BİLDİRİMLER', 'NOTIFICATIONS')}
      </AppText>
      <Option
        label={tx('Açık', 'On')}
        hint={tx(
          'Takip ve portföyünüzdeki yüksek öncelikli radar sinyalleri, olumsuz KAP bildirimleri, kurduğunuz alarmlar ve hafta içi sabah bülteni',
          'High-priority radar signals and negative KAP disclosures for your watchlist and portfolio, your alerts and the weekday morning brief',
        )}
        selected={on}
        onPress={() => (blocked ? void Linking.openSettings() : toggle.mutate(true))}
      />
      <Option label={tx('Kapalı', 'Off')} selected={!on} onPress={() => toggle.mutate(false)} />
      {on ? (
        <ActionRow
          label={test.isSuccess ? tx('Deneme bildirimi gönderildi', 'Test notification sent') : tx('Deneme bildirimi gönder', 'Send a test notification')}
          hint={test.error ? tx('Bildirim gösterilemedi', 'The notification could not be shown') : undefined}
          disabled={test.isPending}
          onPress={() => test.mutate()}
        />
      ) : blocked ? (
        <ActionRow
          label={tx('Bildirim izni kapalı', 'Notification permission is off')}
          hint={tx('Telefon ayarlarından izin verin', 'Allow it in the phone settings')} onPress={() => void Linking.openSettings()} />
      ) : null}
      <AppText variant="caption" tone="muted" style={styles.groupNote}>
        {tx(
          'Uygulama kapalıyken yaklaşık 15 dakikada bir kontrol edilir; telefonun sunucuya ulaşabilmesi gerekir. Sistem, pil tasarrufu için bunu geciktirebilir.',
          'While the app is closed it checks about every 15 minutes; the phone must be able to reach the server. The system may delay this to save battery.',
        )}
      </AppText>
    </View>
  );
}

function BackupSettings() {
  const t = useTheme();
  const share = useExportBackup((text) => Share.share({ title: tx('Esvex yedeği', 'Esvex backup'), message: text }));
  const copy = useExportBackup((text) => Clipboard.setStringAsync(text));
  const copied = copy.data;
  return (
    <View style={[styles.group, { backgroundColor: t.surface, borderColor: t.border }]}>
      <AppText variant="caption" tone="muted" style={styles.groupTitle}>
        {tx('YEDEKLEME', 'BACKUP')}
      </AppText>
      {Platform.OS === 'web' ? null : (
        <ActionRow
          label={tx('Dışa aktar', 'Export')}
          hint={
            share.error
              ? describeError(share.error).message
              : tx('Takip listesi, portföy ve işlemleri JSON olarak paylaşın', 'Share the watchlist, portfolio and transactions as JSON')
          }
          disabled={share.isPending}
          onPress={() => share.mutate()}
        />
      )}
      <ActionRow
        label={copied ? tx('Panoya kopyalandı', 'Copied to clipboard') : tx('Panoya kopyala', 'Copy to clipboard')}
        hint={
          copy.error
            ? describeError(copy.error).message
            : copied
              ? tx(
                  `Takip listesinde ${copied.watchlist.length}, portföyde ${copied.positions.length} varlık${copied.transactions?.length ? `, ${copied.transactions.length} işlem` : ''}`,
                  `${copied.watchlist.length} assets on the watchlist, ${copied.positions.length} in the portfolio${copied.transactions?.length ? `, ${copied.transactions.length} transactions` : ''}`,
                )
              : tx('Yedeği JSON metni olarak kopyalayın', 'Copy the backup as JSON text')
        }
        disabled={copy.isPending}
        onPress={() => copy.mutate()}
      />
      <ActionRow
        label={tx('Yedekten geri yükle', 'Restore from backup')}
        hint={tx('Kopyaladığınız yedeği yapıştırın', 'Paste the backup you copied')} onPress={() => router.push('/restore')} />
      <AppText variant="caption" tone="muted" style={styles.groupNote}>
        {tx(
          'Yedek; adet, maliyet ve işlemlerinizi şifresiz içerir; yalnızca güvendiğiniz yerlere kaydedin.',
          'The backup holds your quantities, costs and transactions unencrypted; save it only where you trust.',
        )}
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
        {tx('HESAP', 'ACCOUNT')}
      </AppText>
      <ActionRow
        label={user ? (user.full_name ?? user.email) : tx('Giriş yap veya kayıt ol', 'Sign in or sign up')}
        hint={
          user
            ? user.full_name
              ? user.email
              : tx('Hesap bilgileri ve çıkış', 'Account details and sign out')
            : tx('Misafir olarak kullanıyorsunuz. Listeleriniz hesabınıza taşınır.', 'You are using the app as a guest. Your lists move to your account.')
        }
        onPress={() => router.push('/account')}
      />
    </View>
  );
}

const THEMES = (): { value: ThemePreference; label: string; hint?: string }[] => [
  { value: 'dark', label: tx('Koyu', 'Dark'), hint: tx('Varsayılan', 'Default') },
  { value: 'light', label: tx('Açık', 'Light') },
  { value: 'daisy', label: tx('Toz Pembe · Papatya', 'Dusty Pink · Daisy'), hint: tx('Pastel pembe, papatya süslemeli', 'Pastel pink with daisy accents') },
  { value: 'cyberpunk', label: 'Cyberpunk', hint: tx('Neon camgöbeği ve magenta, keskin köşeler', 'Neon cyan and magenta, sharp corners') },
  { value: 'midnight', label: 'Midnight Gold', hint: tx('Lacivert zemin, şampanya altını vurgular', 'Navy background, champagne gold accents') },
  { value: 'nordic', label: 'Nordic Slate', hint: tx('Antrasit zemin, buz mavisi vurgular', 'Charcoal background, ice blue accents') },
  { value: 'amoled', label: tx('Saf Siyah (AMOLED)', 'Pure Black (AMOLED)'), hint: tx('Tam siyah zemin; OLED ekranda pil dostu', 'True black background; easy on OLED batteries') },
  { value: 'system', label: tx('Sistem', 'System'), hint: tx('Cihaz ayarını izler (Koyu / Açık)', 'Follows the device (Dark / Light)') },
];

const PALETTES = (): { value: PaletteName; label: string; hint: string }[] => [
  { value: 'greenRed', label: tx('Yeşil / Kırmızı', 'Green / Red'), hint: tx('Varsayılan', 'Default') },
  { value: 'blueOrange', label: tx('Mavi / Turuncu', 'Blue / Orange'), hint: tx('Renk körlüğü için daha ayırt edilebilir', 'Easier to tell apart with colour blindness') },
];

/** Each language is written in its own words, so it can be found whatever the current one is. */
const LANGUAGES: { value: Lang; label: string }[] = [
  { value: 'tr', label: 'Türkçe' },
  { value: 'en', label: 'English' },
];

function LanguageSettings() {
  const t = useTheme();
  const lang = useLang();
  return (
    <View style={[styles.group, { backgroundColor: t.surface, borderColor: t.border }]}>
      <AppText variant="caption" tone="muted" style={styles.groupTitle}>
        {tx('DİL · LANGUAGE', 'LANGUAGE · DİL')}
      </AppText>
      {LANGUAGES.map((o) => (
        <Option key={o.value} label={o.label} selected={lang === o.value} onPress={() => setLang(o.value)} />
      ))}
      <AppText variant="caption" tone="muted" style={styles.groupNote}>
        {tx(
          'Sayılar ve tarihler de dile göre yazılır (1.250,50 ₺). Analizler ve özetler bu dilde yeniden hazırlanır.',
          'Numbers and dates follow the language too (₺1,250.50). Analyses and summaries are prepared again in this language.',
        )}
      </AppText>
    </View>
  );
}

export default function SettingsScreen() {
  const t = useTheme();
  const settings = useSettings();
  const server = useServer();
  return (
    <Screen>
      <View style={styles.header}>
        <AppText variant="title" style={{ flex: 1 }} accessibilityRole="header">
          {tx('Ayarlar', 'Settings')}
        </AppText>
        <IconButton icon="close" label={tx('Kapat', 'Close')} color={t.text} onPress={() => router.back()} />
      </View>
      <ScrollView contentContainerStyle={{ padding: space.xl, gap: space.xxl }}>
        <AccountSettings />
        <LanguageSettings />
        <View style={[styles.group, { backgroundColor: t.surface, borderColor: t.border }]}>
          <AppText variant="caption" tone="muted" style={styles.groupTitle}>
            {tx('GÖRÜNÜM', 'APPEARANCE')}
          </AppText>
          {THEMES().map((o) => (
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
            {tx('YÜKSELİŞ / DÜŞÜŞ RENKLERİ', 'UP / DOWN COLOURS')}
          </AppText>
          {PALETTES().map((o) => {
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
            {tx('SUNUCU', 'SERVER')}
          </AppText>
          <ActionRow label={tx('Sunucu Bağlantısı', 'Server Connection')} hint={server.url} onPress={() => router.push('/server')} />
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
