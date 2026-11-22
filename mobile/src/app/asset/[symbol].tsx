import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, View } from 'react-native';

import { $api, type AnalysisReport, errorMessage, type PriceRange } from '@/api/client';
import {
  useAddToWatchlist,
  useAnalysis,
  useIndicators,
  useInvalidateWatchlist,
  usePrices,
  useRemoveFromWatchlist,
  useWatchlist,
} from '@/api/hooks';
import { MacdPanel, PriceChart, RsiPanel, ScenarioBar, ScoreBar } from '@/components/charts';
import { Icon } from '@/components/Icon';
import { Disclaimer, Screen } from '@/components/Screen';
import { AppText, Card, Collapsible, Dot, IconButton, PrimaryButton, Segmented } from '@/components/ui';
import { codeOf, displayName, marketOf, money, nf, pct, priceDecimals, shortDate, signed } from '@/lib/format';
import {
  CONFIDENCE_WORD,
  directionColors,
  FALLBACK_REASON,
  MOMENTUM_WORD,
  SCENARIO_WORD,
  signDirection,
  TREND_WORD,
  VOLATILITY_WORD,
} from '@/lib/labels';
import { useTheme } from '@/theme/settings';
import { space } from '@/theme/tokens';

const RANGES: { value: PriceRange; label: string }[] = [
  { value: '1mo', label: '1A' },
  { value: '3mo', label: '3A' },
  { value: '6mo', label: '6A' },
  { value: '1y', label: '1Y' },
  { value: '5y', label: '5Y' },
];

type Section = 'scenarios' | 'scores' | 'technical' | 'risks' | 'drivers';

function scenarioDirection(kind: 'bullish' | 'base' | 'bearish') {
  return kind === 'base' ? 'neutral' : kind;
}

function AnalysisBody({
  report,
  open,
  toggle,
  technical,
}: {
  report: AnalysisReport;
  open: Section | null;
  toggle: (s: Section) => void;
  technical: React.ReactNode;
}) {
  const t = useTheme();
  const dominant = report.scenarios.find((s) => s.kind === report.dominant_scenario);
  const [, domText] = directionColors(t, scenarioDirection(report.dominant_scenario));
  const parts = report.scenarios.map((s) => ({
    key: s.kind,
    value: s.probability,
    color: directionColors(t, scenarioDirection(s.kind))[0],
  }));
  const ts = report.technical_summary;
  const ss = report.sentiment_summary;
  const scores = [
    { label: 'Teknik', value: report.scores.technical },
    { label: 'Haber', value: report.scores.sentiment },
    { label: 'Birleşik', value: report.scores.composite },
  ];

  return (
    <>
      <View style={{ gap: space.sm }}>
        <AppText variant="caption" tone="muted">
          Kısa vadeli görünüm
        </AppText>
        <AppText variant="title" color={domText}>
          {SCENARIO_WORD[report.dominant_scenario]}
        </AppText>
        <AppText variant="footnote" tone="secondary" numeric>
          {dominant ? `%${nf(dominant.probability * 100, 0)} olasılık` : ''} · {CONFIDENCE_WORD[report.confidence]}
        </AppText>
      </View>
      <View style={{ gap: space.sm }}>
        <ScenarioBar parts={parts} />
        <View
          style={{ flexDirection: 'row', justifyContent: 'space-between' }}
          accessible
          accessibilityLabel={report.scenarios.map((s) => `${SCENARIO_WORD[s.kind]} yüzde ${nf(s.probability * 100, 0)}`).join(', ')}>
          {report.scenarios.map((s) => (
            <View key={s.kind} style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
              <Dot color={directionColors(t, scenarioDirection(s.kind))[0]} />
              <AppText variant="caption" tone="secondary" numeric>
                {SCENARIO_WORD[s.kind]} %{nf(s.probability * 100, 0)}
              </AppText>
            </View>
          ))}
        </View>
      </View>
      <AppText variant="body">{report.summary}</AppText>
      {report.mode === 'fallback' ? (
        <AppText variant="caption" tone="muted">
          Şablon metin ({FALLBACK_REASON[report.fallback_reason ?? ''] ?? 'yedek mod'}); sayılar aynı.
        </AppText>
      ) : null}

      <View>
        <Collapsible title="Senaryolar" hint="Üç senaryonun gerekçeleri" open={open === 'scenarios'} onToggle={() => toggle('scenarios')}>
          {report.scenarios.map((s) => (
            <View key={s.kind} style={{ gap: 4 }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
                <Dot color={directionColors(t, scenarioDirection(s.kind))[0]} />
                <AppText variant="callout" style={{ fontWeight: '600' }}>
                  {SCENARIO_WORD[s.kind]} · %{nf(s.probability * 100, 1)}
                </AppText>
              </View>
              <AppText variant="footnote" tone="secondary">
                {s.thesis}
              </AppText>
            </View>
          ))}
        </Collapsible>
        <Collapsible title="Skorlar" hint="−1 düşüş · +1 yükseliş" open={open === 'scores'} onToggle={() => toggle('scores')}>
          {scores.map((s) => (
            <View key={s.label} style={{ gap: 6 }}>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
                <AppText variant="footnote" tone="secondary">
                  {s.label}
                </AppText>
                <AppText variant="footnote" numeric style={{ fontWeight: '600' }}>
                  {s.value === null ? 'Veri yok' : signed(s.value, 2)}
                </AppText>
              </View>
              <ScoreBar value={s.value} />
            </View>
          ))}
          <AppText variant="caption" tone="muted">
            Belirsizlik %{nf(report.scores.uncertainty * 100, 0)} · {ss.material_count} önemli haber / {ss.window_days} gün
          </AppText>
          {report.rationale.map((r) => (
            <AppText key={r} variant="footnote" tone="secondary">
              • {r}
            </AppText>
          ))}
        </Collapsible>
        <Collapsible
          title="Teknik görünüm"
          hint={`Trend ${TREND_WORD[ts.trend].toLowerCase()} · momentum ${MOMENTUM_WORD[ts.momentum].toLowerCase()} · oynaklık ${VOLATILITY_WORD[ts.volatility].toLowerCase()}`}
          open={open === 'technical'}
          onToggle={() => toggle('technical')}>
          {technical}
        </Collapsible>
        <Collapsible title="Riskler" hint={`${report.risks.length} madde`} open={open === 'risks'} onToggle={() => toggle('risks')}>
          {report.risks.map((r) => (
            <View key={r} style={{ flexDirection: 'row', gap: space.sm }}>
              <View style={{ paddingTop: 2 }}>
                <Icon name="alert" size={16} color={t.warn} />
              </View>
              <AppText variant="footnote" tone="secondary" style={{ flex: 1 }}>
                {r}
              </AppText>
            </View>
          ))}
        </Collapsible>
        {ss.top_drivers.length ? (
          <Collapsible title="Skoru etkileyen haberler" hint={`${ss.news_count} haber tarandı`} open={open === 'drivers'} onToggle={() => toggle('drivers')}>
            {ss.top_drivers.map((d) => {
              const [mark, text] = directionColors(t, d.label === 'neutral' ? 'neutral' : d.label);
              return (
                <View key={d.id} style={{ gap: 4 }}>
                  <AppText variant="footnote">{d.title}</AppText>
                  <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
                    <Dot color={mark} />
                    <AppText variant="caption" color={text}>
                      {signed(d.score, 2)}
                    </AppText>
                    <AppText variant="caption" tone="muted">
                      · {d.source_name} · {shortDate(d.published_at)}
                    </AppText>
                  </View>
                </View>
              );
            })}
          </Collapsible>
        ) : null}
      </View>
      <AppText variant="caption" tone="muted">
        {report.model.llm ?? 'şablon'} · {report.model.scoring_version} · {shortDate(report.generated_at)}
      </AppText>
    </>
  );
}

export default function AssetScreen() {
  const t = useTheme();
  const { symbol: raw } = useLocalSearchParams<{ symbol: string }>();
  const symbol = String(raw ?? '').toUpperCase();
  const market = marketOf(symbol);
  const code = codeOf(symbol);

  const [range, setRange] = useState<PriceRange>('3mo');
  const [scrub, setScrub] = useState<number | null>(null);
  const [open, setOpen] = useState<Section | null>(null);
  const [requested, setRequested] = useState(false);

  const watchlist = useWatchlist();
  const entry = watchlist.data?.items.find((i) => i.symbol === symbol);
  const watched = !!entry;
  const adder = useAddToWatchlist();
  const remover = useRemoveFromWatchlist();
  const invalidateWatchlist = useInvalidateWatchlist();

  const prices = usePrices(symbol, range);
  const bars = useMemo(() => prices.data?.bars ?? [], [prices.data]);
  const closes = useMemo(() => bars.map((b) => b.c), [bars]);

  // A cached brief on the watchlist means the server already has the report: load it right away.
  const hasBrief = !!entry?.analysis;
  const analysis = useAnalysis(symbol, requested || hasBrief);
  const report = analysis.data;
  useEffect(() => {
    if (analysis.isSuccess) invalidateWatchlist();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [analysis.isSuccess]);

  const disclaimer = $api.useQuery('get', '/api/v1/meta/disclaimer', { params: { query: { lang: 'tr' } } }, { staleTime: Infinity });
  const indicators = useIndicators(symbol, range, open === 'technical');

  const aligned = useMemo(() => {
    const rsi = new Map<string, number | null>();
    const macd = new Map<string, { macd: number | null; signal: number | null; hist: number | null }>();
    for (const s of indicators.data?.series ?? []) {
      if (s.kind === 'line' && s.key === 'rsi14') s.points.forEach((p) => rsi.set(p.t, p.value));
      if (s.kind === 'macd') s.points.forEach((p) => macd.set(p.t, p));
    }
    return {
      rsi: bars.map((b) => rsi.get(b.t) ?? null),
      macd: bars.map((b) => macd.get(b.t)?.macd ?? null),
      signal: bars.map((b) => macd.get(b.t)?.signal ?? null),
      hist: bars.map((b) => macd.get(b.t)?.hist ?? null),
    };
  }, [indicators.data, bars]);

  const last = bars[bars.length - 1];
  const prev = bars[bars.length - 2];
  const focus = scrub !== null ? bars[scrub] : last;
  const dayChange = last && prev ? last.c / prev.c - 1 : null;
  const first = bars[0];
  const rangeChange = first && focus ? focus.c / first.c - 1 : null;
  const currency = prices.data?.currency ?? null;
  const name = displayName(prices.data?.name ?? entry?.name, code);
  const isNav = prices.data?.provenance.price_kind === 'nav';
  const [, dayColor] = directionColors(t, signDirection(scrub !== null ? rangeChange : dayChange));

  const levels =
    open === 'technical' && report
      ? [
          ...report.technical_summary.key_levels.support.map((value) => ({ value, kind: 'support' as const })),
          ...report.technical_summary.key_levels.resistance.map((value) => ({ value, kind: 'resistance' as const })),
        ]
      : [];

  const technical = report ? (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: 'row', gap: space.xl }}>
        <View style={{ flex: 1, gap: 4 }}>
          <AppText variant="caption" tone="muted">
            Destek
          </AppText>
          {report.technical_summary.key_levels.support.map((v) => (
            <AppText key={v} variant="callout" numeric>
              {nf(v, priceDecimals(market, v))}
            </AppText>
          ))}
        </View>
        <View style={{ flex: 1, gap: 4 }}>
          <AppText variant="caption" tone="muted">
            Direnç
          </AppText>
          {report.technical_summary.key_levels.resistance.map((v) => (
            <AppText key={v} variant="callout" numeric>
              {nf(v, priceDecimals(market, v))}
            </AppText>
          ))}
        </View>
      </View>
      <AppText variant="caption" tone="muted">
        Seviyeler grafikte kesik çizgiyle gösterilir. Göstergeler fiyat grafiğiyle birlikte kaydırılır.
      </AppText>
      {indicators.isPending ? (
        <ActivityIndicator color={t.textSecondary} />
      ) : (
        <>
          <AppText variant="footnote" tone="secondary" numeric>
            RSI(14) {nf((scrub !== null ? aligned.rsi[scrub] : aligned.rsi[aligned.rsi.length - 1]) ?? null, 1)}
          </AppText>
          <RsiPanel values={aligned.rsi} scrub={scrub} onScrub={setScrub} />
          <AppText variant="footnote" tone="secondary" numeric>
            MACD {nf((scrub !== null ? aligned.macd[scrub] : aligned.macd[aligned.macd.length - 1]) ?? null, isNav ? 5 : 2)}
          </AppText>
          <MacdPanel macd={aligned.macd} signal={aligned.signal} hist={aligned.hist} scrub={scrub} onScrub={setScrub} />
        </>
      )}
    </View>
  ) : null;

  return (
    <Screen>
      <View style={styles.header}>
        <IconButton icon="back" label="Geri" color={t.text} onPress={() => (router.canGoBack() ? router.back() : router.replace('/'))} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <AppText variant="headline">{code}</AppText>
          <AppText variant="caption" tone="muted" numberOfLines={1}>
            {name}
          </AppText>
        </View>
        <IconButton
          icon={watched ? 'starFilled' : 'star'}
          label={watched ? 'Takip listesinden çıkar' : 'Takip listesine ekle'}
          color={watched ? t.warn : t.textSecondary}
          onPress={() => (watched ? remover.remove(symbol) : adder.add(symbol))}
        />
      </View>

      <ScrollView contentContainerStyle={{ paddingBottom: space.xxxl }} scrollEnabled={scrub === null}>
        <View style={{ paddingHorizontal: space.xl, paddingTop: space.md, gap: 4 }}>
          {prices.isPending ? (
            <ActivityIndicator style={{ alignSelf: 'flex-start', marginVertical: space.lg }} color={t.textSecondary} />
          ) : prices.error ? (
            <AppText variant="footnote" color={t.downText}>
              {errorMessage(prices.error)}
            </AppText>
          ) : (
            <>
              <AppText variant="price" numeric>
                {money(focus?.c, currency, market)}
              </AppText>
              <AppText variant="callout" numeric color={dayColor}>
                {scrub !== null && focus
                  ? `${pct(rangeChange)} · ${shortDate(focus.t)}`
                  : `${pct(dayChange)} bugün · ${pct(rangeChange)} ${RANGES.find((r) => r.value === range)?.label}`}
              </AppText>
              <AppText variant="caption" tone="muted">
                {isNav ? 'TEFAS birim pay değeri · günde tek fiyat' : `${prices.data?.provenance.source} · ${prices.data?.provenance.delayed_minutes ?? 0} dk gecikmeli`}
                {last ? ` · ${shortDate(last.t)}` : ''}
              </AppText>
            </>
          )}
        </View>

        <View style={{ paddingHorizontal: space.xl, paddingTop: space.xl, gap: space.lg }}>
          <PriceChart
            closes={closes}
            levels={levels}
            scrub={scrub}
            onScrub={setScrub}
            accessibilityLabel={`${code} fiyat grafiği, ${RANGES.find((r) => r.value === range)?.label}`}
          />
          <View style={{ alignItems: 'center' }}>
            <Segmented label="Zaman aralığı" options={RANGES} value={range} onChange={(v) => { setScrub(null); setRange(v); }} />
          </View>
        </View>

        <View style={{ paddingHorizontal: space.xl, paddingTop: space.xxl, gap: space.lg }}>
          <Card style={{ gap: space.xl }}>
            {report ? (
              <AnalysisBody report={report} open={open} toggle={(s) => setOpen((cur) => (cur === s ? null : s))} technical={technical} />
            ) : analysis.isFetching ? (
              <View style={{ gap: space.md, alignItems: 'flex-start' }}>
                <ActivityIndicator color={t.textSecondary} />
                <AppText variant="headline">Analiz hazırlanıyor</AppText>
                <AppText variant="footnote" tone="secondary">
                  Haberler skorlanıyor ve senaryolar hesaplanıyor. İlk analiz 10–30 sn sürebilir; sonra 30 dk hazır bekler.
                </AppText>
              </View>
            ) : (
              <View style={{ gap: space.md }}>
                <AppText variant="headline">Yapay zeka analizi</AppText>
                <AppText variant="footnote" tone="secondary">
                  {analysis.error
                    ? errorMessage(analysis.error)
                    : 'Teknik göstergeler ve güncel haberlerden kısa vadeli senaryolar ile sade bir özet oluşturur.'}
                </AppText>
                <PrimaryButton
                  label={analysis.error ? 'Tekrar dene' : 'Analizi oluştur'}
                  onPress={() => (requested ? void analysis.refetch() : setRequested(true))}
                />
              </View>
            )}
          </Card>
          <Disclaimer text={report?.disclaimer ?? disclaimer.data?.text ?? 'Bu içerik yatırım tavsiyesi değildir.'} />
        </View>
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: space.xs, height: 56, gap: space.xs },
});
