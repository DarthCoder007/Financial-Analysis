import { useMutation } from '@tanstack/react-query';
import * as Clipboard from 'expo-clipboard';
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';

import type { RestoreResult } from '@/api/client';
import { describeError } from '@/api/errors';
import { useRestoreBackup } from '@/api/hooks';
import { Icon } from '@/components/Icon';
import { FormScreen } from '@/components/Screen';
import { AppText, IconButton, Notice, PrimaryButton } from '@/components/ui';
import { tx } from '@/i18n';
import { parseBackup } from '@/lib/backup';
import { shortDate } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

function close() {
  if (router.canGoBack()) router.back();
  else router.replace('/');
}

function Done({ result }: { result: RestoreResult }) {
  const t = useTheme();
  const lines = [
    tx(
      `Takip listesi: ${result.watchlist_added} varlık eklendi${result.watchlist_kept ? `, ${result.watchlist_kept} zaten vardı` : ''}`,
      `Watchlist: ${result.watchlist_added} assets added${result.watchlist_kept ? `, ${result.watchlist_kept} already there` : ''}`,
    ),
    tx(
      `Portföy: ${result.positions_added} varlık eklendi${result.positions_replaced ? `, ${result.positions_replaced} güncellendi` : ''}`,
      `Portfolio: ${result.positions_added} assets added${result.positions_replaced ? `, ${result.positions_replaced} updated` : ''}`,
    ),
  ];
  if (result.transactions_added || result.transactions_kept) {
    lines.push(
      tx(
        `İşlem günlüğü: ${result.transactions_added} kayıt eklendi${result.transactions_kept ? `, ${result.transactions_kept} zaten vardı` : ''}`,
        `Transaction log: ${result.transactions_added} records added${result.transactions_kept ? `, ${result.transactions_kept} already there` : ''}`,
      ),
    );
  }
  return (
    <View accessibilityRole="alert" accessibilityLiveRegion="polite" style={[styles.done, { backgroundColor: t.surfaceAlt }]}>
      <Icon name="check" size={18} strokeWidth={2.4} color={t.text} />
      <View style={{ flex: 1, gap: 2 }}>
        <AppText variant="callout" style={{ fontWeight: '600' }}>
          {tx('Yedek geri yüklendi', 'Backup restored')}
        </AppText>
        {lines.map((line) => (
          <AppText key={line} variant="footnote" tone="secondary" numeric>
            {line}
          </AppText>
        ))}
      </View>
    </View>
  );
}

/** Merges a pasted backup into the lists on the server. */
export default function RestoreScreen() {
  const t = useTheme();
  const [text, setText] = useState('');
  const restore = useRestoreBackup();
  const paste = useMutation({
    mutationFn: () => Clipboard.getStringAsync(),
    onSuccess: (content) => {
      setText(content);
      restore.reset();
    },
  });
  const parsed = text.trim() ? parseBackup(text) : null;
  const backup = parsed?.ok ? parsed.backup : null;

  return (
    <FormScreen>
      <View style={styles.header}>
        <AppText variant="title" style={{ flex: 1 }} accessibilityRole="header">
          {tx('Yedekten geri yükle', 'Restore from backup')}
        </AppText>
        <IconButton icon="close" label={tx('Kapat', 'Close')} color={t.text} onPress={close} />
      </View>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.form}>
        <AppText variant="footnote" tone="secondary">
          {tx(
            'Dışa aktardığınız metni kopyalayıp buraya yapıştırın. Mevcut kayıtlarınız silinmez; portföyde aynı varlık varsa yedekteki adet ve maliyet geçerli olur. Günlükte zaten bulunan işlemler yeniden eklenmez.',
            'Copy the text you exported and paste it here. Your current records are not deleted; if the portfolio already holds an asset, the quantity and cost from the backup apply. Transactions already in the log are not added again.',
          )}
        </AppText>
        <Pressable
          onPress={() => paste.mutate()}
          accessibilityRole="button"
          style={({ pressed }) => [styles.paste, { borderColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
          <AppText variant="callout" style={{ fontWeight: '600' }}>
            {tx('Panodan yapıştır', 'Paste from clipboard')}
          </AppText>
        </Pressable>
        {paste.error ? (
          <AppText variant="footnote" color={t.warnText}>
            {tx('Panoya erişilemedi. Metni aşağıdaki alana elle yapıştırın.', 'The clipboard could not be read. Paste the text into the field below.')}
          </AppText>
        ) : paste.isSuccess && !paste.data ? (
          <AppText variant="footnote" color={t.warnText}>
            {tx('Panoda metin yok.', 'There is no text on the clipboard.')}
          </AppText>
        ) : null}
        <TextInput
          value={text}
          onChangeText={(v) => {
            setText(v);
            restore.reset();
          }}
          placeholder={tx('Yedek metni', 'Backup text')}
          placeholderTextColor={t.textMuted}
          accessibilityLabel={tx('Yedek metni', 'Backup text')}
          multiline
          autoCorrect={false}
          autoCapitalize="none"
          spellCheck={false}
          style={[styles.input, { backgroundColor: t.surface, borderColor: t.border, color: t.text }]}
        />
        <View style={{ minHeight: 18 }} accessibilityLiveRegion="polite">
          {parsed && !parsed.ok ? (
            <AppText variant="footnote" color={t.warnText}>
              {parsed.message}
            </AppText>
          ) : backup ? (
            <AppText variant="footnote" tone="secondary" numeric>
              {tx(
                `${shortDate(backup.exported_at)} tarihli yedek: takip listesinde ${backup.watchlist.length}, portföyde ${backup.positions.length} varlık${backup.transactions.length ? `, ${backup.transactions.length} işlem` : ''}.`,
                `Backup from ${shortDate(backup.exported_at)}: ${backup.watchlist.length} assets on the watchlist, ${backup.positions.length} in the portfolio${backup.transactions.length ? `, ${backup.transactions.length} transactions` : ''}.`,
              )}
            </AppText>
          ) : null}
        </View>
        {restore.error ? <Notice {...describeError(restore.error)} /> : null}
        {restore.data ? (
          <>
            <Done result={restore.data} />
            <PrimaryButton label={tx('Tamam', 'Done')} onPress={close} />
          </>
        ) : (
          <PrimaryButton label={tx('Geri yükle', 'Restore')} busy={restore.isPending} disabled={!backup} onPress={() => backup && restore.restore(backup)} />
        )}
      </ScrollView>
    </FormScreen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', paddingLeft: space.xl, paddingRight: space.sm, height: 56 },
  form: { paddingHorizontal: space.xl, paddingTop: space.md, paddingBottom: space.xxxl, gap: space.lg },
  paste: { height: 48, borderRadius: radius.lg, borderWidth: 1, alignItems: 'center', justifyContent: 'center' },
  input: {
    height: 160,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    padding: space.lg,
    fontSize: 14,
    textAlignVertical: 'top',
  },
  done: { flexDirection: 'row', gap: space.md, padding: space.lg, borderRadius: radius.lg },
});
