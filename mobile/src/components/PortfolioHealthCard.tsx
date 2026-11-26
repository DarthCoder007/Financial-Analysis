import { type ReactNode, useState } from 'react';
import { StyleSheet, View } from 'react-native';

import type { HealthShare, HealthWarning, PortfolioHealth } from '@/api/client';
import { usePortfolioHealth } from '@/api/hooks';
import { localized, tx } from '@/i18n';
import { codeOf, nf, percent } from '@/lib/format';
import { useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

import { Icon } from './Icon';
import { AppText, Card, Collapsible } from './ui';

const LEVEL_WORD = localized<Record<NonNullable<PortfolioHealth['concentration']>['level'], string>>({
  tr: { low: 'Dağılım geniş', moderate: 'Orta yoğunlaşma', high: 'Yüksek yoğunlaşma' },
  en: { low: 'Well spread', moderate: 'Moderate concentration', high: 'High concentration' },
});

const share = (ratio: number) => percent(ratio * 100, 1);

/** One bar split into parts, largest first, in the theme's share colours; the rows below name them. */
function SplitBar({ parts, label }: { parts: { key: string; weight: number }[]; label: string }) {
  const t = useTheme();
  return (
    <View accessible accessibilityRole="image" accessibilityLabel={label} style={[styles.bar, { backgroundColor: t.surfaceAlt }]}>
      {parts
        .filter((p) => p.weight > 0)
        .map((p, i) => (
          <View key={p.key} style={{ flex: p.weight, backgroundColor: t.shares[i % t.shares.length] ?? t.accent }} />
        ))}
    </View>
  );
}

function ShareRow({ color, label, value }: { color: string; label: string; value: string }) {
  return (
    <View style={styles.row}>
      <View style={[styles.swatch, { backgroundColor: color }]} />
      <AppText variant="callout" style={{ flex: 1 }} numberOfLines={1}>
        {label}
      </AppText>
      <AppText variant="callout" numeric style={{ fontWeight: '600' }}>
        {value}
      </AppText>
    </View>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View style={{ gap: space.sm }}>
      <AppText variant="caption" tone="muted">
        {title}
      </AppText>
      {children}
    </View>
  );
}

function Markets({ markets }: { markets: HealthShare[] }) {
  const t = useTheme();
  const sorted = [...markets].sort((a, b) => b.weight - a.weight);
  const label = sorted.map((m) => `${m.label} ${share(m.weight)}`).join(', ');
  return (
    <Section title={tx('Piyasa dağılımı', 'Market split')}>
      <SplitBar parts={sorted.map((m) => ({ key: m.key, weight: m.weight }))} label={label} />
      {sorted.map((m, i) => (
        <ShareRow key={m.key} color={t.shares[i % t.shares.length] ?? t.accent} label={m.label} value={share(m.weight)} />
      ))}
    </Section>
  );
}

function Currency({ currency }: { currency: NonNullable<PortfolioHealth['currency']> }) {
  const t = useTheme();
  const parts = [
    { key: 'try', label: tx('TL', 'TRY'), weight: currency.try_weight },
    { key: 'fx', label: tx('Döviz', 'Foreign currency'), weight: currency.foreign_weight },
  ].sort((a, b) => b.weight - a.weight);
  const notes = [
    currency.fund_foreign_weight > 0
      ? tx(`Dövizin ${share(currency.fund_foreign_weight)} kadarı fonların yabancı varlıklarından.`, `${share(currency.fund_foreign_weight)} comes from funds' foreign holdings.`)
      : null,
    currency.funds_unknown > 0
      ? tx(`${currency.funds_unknown} fonun dağılımı yayımlanmamış; TL sayıldı.`, `${currency.funds_unknown} funds publish no allocation; counted as TRY.`)
      : null,
  ].filter(Boolean);
  return (
    <Section title={tx('TL / döviz', 'TRY / foreign currency')}>
      <SplitBar parts={parts} label={parts.map((p) => `${p.label} ${share(p.weight)}`).join(', ')} />
      {parts.map((p, i) => (
        <ShareRow key={p.key} color={t.shares[i % t.shares.length] ?? t.accent} label={p.label} value={share(p.weight)} />
      ))}
      {notes.length ? (
        <AppText variant="footnote" tone="muted">
          {notes.join(' ')}
        </AppText>
      ) : null}
    </Section>
  );
}

function Concentration({ c }: { c: NonNullable<PortfolioHealth['concentration']> }) {
  const largest = c.largest_name ? `${codeOf(c.largest_symbol)} · ${c.largest_name}` : codeOf(c.largest_symbol);
  return (
    <Section title={tx('Yoğunlaşma', 'Concentration')}>
      <AppText variant="callout" style={{ fontWeight: '600' }}>
        {LEVEL_WORD[c.level]}
      </AppText>
      <AppText variant="footnote" tone="secondary">
        {tx(
          `En büyük varlık ${largest}: ${share(c.largest_weight)}. İlk üç varlık ${share(c.top3_weight)}. Etkin pozisyon sayısı ${nf(c.effective_positions, 1)}.`,
          `Largest asset ${largest}: ${share(c.largest_weight)}. Top three ${share(c.top3_weight)}. Effective positions ${nf(c.effective_positions, 1)}.`,
        )}
      </AppText>
    </Section>
  );
}

function Warning({ warning }: { warning: HealthWarning }) {
  const t = useTheme();
  return (
    <View style={[styles.warning, { backgroundColor: t.warnSoft }]}>
      <Icon name="alert" size={16} color={t.warnText} />
      <AppText variant="footnote" color={t.warnText} style={{ flex: 1 }}>
        {warning.text}
      </AppText>
    </View>
  );
}

function Body({ health }: { health: PortfolioHealth }) {
  if (health.status !== 'ready') {
    return (
      <AppText variant="footnote" tone="secondary">
        {health.message ?? tx('Şimdilik gösterilecek bir şey yok.', 'Nothing to show for now.')}
      </AppText>
    );
  }
  return (
    <>
      {health.warnings.length ? (
        <View style={{ gap: space.sm }}>
          {health.warnings.map((w) => (
            <Warning key={`${w.code}-${w.symbol ?? ''}`} warning={w} />
          ))}
        </View>
      ) : null}
      {health.markets.length ? <Markets markets={health.markets} /> : null}
      {health.currency ? <Currency currency={health.currency} /> : null}
      {health.concentration ? <Concentration c={health.concentration} /> : null}
      {health.summary.length ? (
        <Section title={tx('Özet', 'Summary')}>
          {health.summary.map((line) => (
            <AppText key={line} variant="footnote" tone="secondary">
              {line}
            </AppText>
          ))}
        </Section>
      ) : null}
      <AppText variant="caption" tone="muted">
        {health.disclaimer}
      </AppText>
    </>
  );
}

function hint(health: PortfolioHealth | undefined, loading: boolean): string {
  if (!health) return loading ? tx('Hesaplanıyor…', 'Calculating…') : tx('Şu an alınamadı', 'Not available right now');
  if (health.status !== 'ready' || !health.concentration) return tx('Dağılım hesaplanamadı', 'Spread not available');
  const warnings = health.warnings.length;
  const level = LEVEL_WORD[health.concentration.level];
  return warnings ? tx(`${level} · ${warnings} uyarı`, `${level} · ${warnings} ${warnings === 1 ? 'warning' : 'warnings'}`) : level;
}

/** Under the profit/loss card: how the money is spread. Code computes every figure; no AI call. */
export function PortfolioHealthCard() {
  const [open, setOpen] = useState(false);
  const { data, isLoading, isError } = usePortfolioHealth();
  return (
    <Card style={styles.card}>
      <Collapsible title={tx('Portföy Sağlığı', 'Portfolio Health')} hint={hint(data, isLoading)} open={open} onToggle={() => setOpen((v) => !v)}>
        {data ? (
          <Body health={data} />
        ) : (
          <AppText variant="footnote" tone="secondary">
            {isError
              ? tx('Portföy sağlığı şu an alınamadı; birkaç dakika içinde yeniden denenecek.', 'Portfolio health could not be loaded; it will be retried in a few minutes.')
              : tx('Hesaplanıyor…', 'Calculating…')}
          </AppText>
        )}
      </Collapsible>
    </Card>
  );
}

const styles = StyleSheet.create({
  card: { paddingVertical: 0 },
  bar: { flexDirection: 'row', height: 10, borderRadius: radius.pill, overflow: 'hidden' },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 24 },
  swatch: { width: 10, height: 10, borderRadius: 3 },
  warning: { flexDirection: 'row', alignItems: 'flex-start', gap: space.sm, padding: space.md, borderRadius: radius.md },
});
