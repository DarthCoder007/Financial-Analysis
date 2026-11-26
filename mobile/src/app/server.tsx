import { useMutation, useQueryClient } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';
import { Keyboard, Platform, Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';

import { hostOf, isLoopback, parseServerUrl } from '@/api/baseUrl';
import { DEFAULT_SERVER_URL } from '@/api/config';
import { checkServer, saveServer, type ServerCheck, useServer } from '@/api/server';
import { Icon } from '@/components/Icon';
import { FormScreen } from '@/components/Screen';
import { AppText, IconButton, PrimaryButton } from '@/components/ui';
import { localized, tx } from '@/i18n';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

const FAILURE = localized<Record<Extract<ServerCheck, { ok: false }>['reason'], string>>({
  tr: {
    unreachable: 'Sunucuya ulaşılamadı. Telefon ve bilgisayar aynı Wi-Fi ağında mı, sunucu açık mı?',
    timeout: 'Sunucu yanıt vermedi. Bilgisayarın adresi değişmiş, telefon başka bir ağda ya da güvenlik duvarı engelliyor olabilir.',
    not_backend: 'Bu adreste başka bir hizmet yanıt veriyor. Adresi ve portu kontrol edin.',
    server_error: 'Sunucu bulundu ama şu an hata veriyor.',
  },
  en: {
    unreachable: 'Could not reach the server. Are the phone and the computer on the same Wi-Fi, and is the server running?',
    timeout: "The server did not answer. The computer's address may have changed, the phone may be on another network, or a firewall may block it.",
    not_backend: 'Another service answers at this address. Check the address and the port.',
    server_error: 'The server was found but is returning errors right now.',
  },
});

function close() {
  if (router.canGoBack()) router.back();
  else router.replace('/');
}

function Result({ check }: { check: ServerCheck }) {
  const t = useTheme();
  const color = check.ok ? t.text : t.warnText;
  return (
    <View
      accessibilityRole="alert"
      accessibilityLiveRegion="polite"
      style={[styles.result, { backgroundColor: check.ok ? t.surfaceAlt : t.warnSoft }]}>
      <Icon name={check.ok ? 'check' : 'alert'} size={18} strokeWidth={2.4} color={check.ok ? t.text : t.warn} />
      <View style={{ flex: 1, gap: 2 }}>
        <AppText variant="callout" color={color} style={{ fontWeight: '600' }}>
          {check.ok ? tx('Bağlantı başarılı', 'Connected') : tx('Bağlantı kurulamadı', 'Could not connect')}
        </AppText>
        <AppText variant="footnote" tone="secondary" numeric>
          {check.ok ? `${tx('Sürüm', 'Version')} ${check.version} · ${check.ms} ms` : FAILURE[check.reason]}
        </AppText>
      </View>
    </View>
  );
}

/** Address of the backend, kept on the device. */
export default function ServerScreen() {
  const t = useTheme();
  const server = useServer();
  const qc = useQueryClient();
  const [text, setText] = useState(server.url);
  const url = parseServerUrl(text);
  const changed = url !== server.url;

  const test = useMutation({ mutationFn: checkServer });
  const save = useMutation({
    mutationFn: async (next: string | null) => {
      await saveServer(next);
      // Nothing of the old server may stay on screen. Not awaited: an unreachable one takes long.
      void qc.resetQueries();
    },
  });
  const tested = test.data && test.variables === url ? test.data : null;
  const localhost = Platform.OS !== 'web' && url !== null && isLoopback(hostOf(url));

  return (
    <FormScreen>
      <View style={styles.header}>
        <AppText variant="title" style={{ flex: 1 }} accessibilityRole="header">
          {tx('Sunucu Bağlantısı', 'Server Connection')}
        </AppText>
        <IconButton icon="close" label={tx('Kapat', 'Close')} color={t.text} onPress={close} />
      </View>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.body}>
        <AppText variant="footnote" tone="secondary">
          {tx(
            'Uygulamanın veri aldığı bilgisayarın adresi; bu cihazda saklanır. Bilgisayarda ipconfig komutu Wi-Fi bölümündeki IPv4 adresini gösterir.',
            'The address of the computer the app gets its data from; it is kept on this device. On the computer, ipconfig shows the IPv4 address under Wi-Fi.',
          )}
        </AppText>
        <View style={{ gap: space.sm }}>
          <AppText variant="footnote" tone="secondary">
            {tx('Sunucu adresi', 'Server address')}
          </AppText>
          <View style={[styles.field, { backgroundColor: t.surface, borderColor: t.border }]}>
            <TextInput
              value={text}
              onChangeText={setText}
              placeholder={DEFAULT_SERVER_URL}
              placeholderTextColor={t.textMuted}
              accessibilityLabel={tx('Sunucu adresi', 'Server address')}
              keyboardType="url"
              inputMode="url"
              autoCapitalize="none"
              autoCorrect={false}
              spellCheck={false}
              maxLength={200}
              returnKeyType="done"
              onSubmitEditing={() => url && test.mutate(url)}
              style={[styles.input, { color: t.text }]}
            />
            {text ? <IconButton icon="close" size={16} label={tx('Adresi temizle', 'Clear address')} onPress={() => setText('')} /> : null}
          </View>
          <View accessibilityLiveRegion="polite">
            {url === null ? (
              <AppText variant="footnote" color={t.warnText}>
                {tx('Geçerli bir adres girin, örneğin 192.168.1.20:8000', 'Enter a valid address, for example 192.168.1.20:8000')}
              </AppText>
            ) : localhost ? (
              <AppText variant="footnote" color={t.warnText}>
                {tx('localhost telefonun kendisidir. Bilgisayarın Wi-Fi adresini yazın.', 'localhost is the phone itself. Enter the computer\'s Wi-Fi address.')}
              </AppText>
            ) : url !== text.trim() ? (
              <AppText variant="footnote" tone="muted">
                {url}
              </AppText>
            ) : null}
          </View>
        </View>

        {tested && !test.isPending ? <Result check={tested} /> : null}

        <View style={{ gap: space.md }}>
          <PrimaryButton
            label={test.isPending ? tx('Test ediliyor…', 'Testing…') : tx('Bağlantıyı Test Et', 'Test Connection')}
            busy={test.isPending}
            disabled={url === null}
            onPress={() => {
              if (!url) return;
              Keyboard.dismiss();
              test.mutate(url);
            }}
          />
          <Pressable
            onPress={() => url && save.mutate(url === DEFAULT_SERVER_URL ? null : url, { onSuccess: close })}
            disabled={url === null || !changed || save.isPending}
            accessibilityRole="button"
            accessibilityState={{ disabled: url === null || !changed || save.isPending }}
            style={({ pressed }) => [
              styles.secondary,
              { borderColor: t.border, opacity: url === null || !changed ? 0.4 : pressed ? 0.6 : 1 },
            ]}>
            <AppText variant="headline">{changed ? tx('Kaydet', 'Save') : tx('Kayıtlı adres', 'Saved address')}</AppText>
          </Pressable>
          {server.custom ? (
            <Pressable
              onPress={() => {
                setText(DEFAULT_SERVER_URL);
                save.mutate(null);
              }}
              disabled={save.isPending}
              accessibilityRole="button"
              style={({ pressed }) => [styles.reset, pressed && { opacity: 0.6 }]}>
              <AppText variant="callout" tone="secondary" style={{ textAlign: 'center' }}>
                {tx('Varsayılana dön', 'Back to default')} ({DEFAULT_SERVER_URL})
              </AppText>
            </Pressable>
          ) : null}
          {save.error ? (
            <AppText variant="footnote" color={t.warnText}>
              {tx('Adres kaydedilemedi. Tekrar deneyin.', 'The address could not be saved. Try again.')}
            </AppText>
          ) : null}
        </View>
      </ScrollView>
    </FormScreen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', paddingLeft: space.xl, paddingRight: space.xs, height: 56 },
  body: { paddingHorizontal: space.xl, paddingTop: space.md, paddingBottom: space.xxxl, gap: space.xl },
  field: {
    minHeight: 50,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    flexDirection: 'row',
    alignItems: 'center',
    paddingLeft: space.lg,
  },
  input: { flex: 1, minWidth: 0, height: 50, fontSize: 16 },
  result: { flexDirection: 'row', gap: space.md, padding: space.lg, borderRadius: radius.lg },
  secondary: { height: 50, borderRadius: radius.lg, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  reset: { minHeight: 44, alignItems: 'center', justifyContent: 'center' },
});
