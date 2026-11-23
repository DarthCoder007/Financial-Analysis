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
    `Takip listesi: ${result.watchlist_added} varlık eklendi${result.watchlist_kept ? `, ${result.watchlist_kept} zaten vardı` : ''}`,
    `Portföy: ${result.positions_added} varlık eklendi${result.positions_replaced ? `, ${result.positions_replaced} güncellendi` : ''}`,
  ];
  if (result.transactions_added || result.transactions_kept) {
    lines.push(`İşlem günlüğü: ${result.transactions_added} kayıt eklendi${result.transactions_kept ? `, ${result.transactions_kept} zaten vardı` : ''}`);
  }
  return (
    <View accessibilityRole="alert" accessibilityLiveRegion="polite" style={[styles.done, { backgroundColor: t.surfaceAlt }]}>
      <Icon name="check" size={18} strokeWidth={2.4} color={t.text} />
      <View style={{ flex: 1, gap: 2 }}>
        <AppText variant="callout" style={{ fontWeight: '600' }}>
          Yedek geri yüklendi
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
          Yedekten geri yükle
        </AppText>
        <IconButton icon="close" label="Kapat" color={t.text} onPress={close} />
      </View>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.form}>
        <AppText variant="footnote" tone="secondary">
          Dışa aktardığınız metni kopyalayıp buraya yapıştırın. Mevcut kayıtlarınız silinmez; portföyde aynı varlık varsa yedekteki adet
          ve maliyet geçerli olur. Günlükte zaten bulunan işlemler yeniden eklenmez.
        </AppText>
        <Pressable
          onPress={() => paste.mutate()}
          accessibilityRole="button"
          style={({ pressed }) => [styles.paste, { borderColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
          <AppText variant="callout" style={{ fontWeight: '600' }}>
            Panodan yapıştır
          </AppText>
        </Pressable>
        {paste.error ? (
          <AppText variant="footnote" color={t.warnText}>
            Panoya erişilemedi. Metni aşağıdaki alana elle yapıştırın.
          </AppText>
        ) : paste.isSuccess && !paste.data ? (
          <AppText variant="footnote" color={t.warnText}>
            Panoda metin yok.
          </AppText>
        ) : null}
        <TextInput
          value={text}
          onChangeText={(v) => {
            setText(v);
            restore.reset();
          }}
          placeholder="Yedek metni"
          placeholderTextColor={t.textMuted}
          accessibilityLabel="Yedek metni"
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
              {`${shortDate(backup.exported_at)} tarihli yedek: takip listesinde ${backup.watchlist.length}, portföyde ${backup.positions.length} varlık${backup.transactions.length ? `, ${backup.transactions.length} işlem` : ''}.`}
            </AppText>
          ) : null}
        </View>
        {restore.error ? <Notice {...describeError(restore.error)} /> : null}
        {restore.data ? (
          <>
            <Done result={restore.data} />
            <PrimaryButton label="Tamam" onPress={close} />
          </>
        ) : (
          <PrimaryButton label="Geri yükle" busy={restore.isPending} disabled={!backup} onPress={() => backup && restore.restore(backup)} />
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
