import { router, useLocalSearchParams } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, useWindowDimensions, View } from 'react-native';

import { $api, type AnalysisReport, type KapAlert, type PortfolioPosition, type PriceInterval, type PriceRange, type PriceSeries } from '@/api/client';
import { describeError } from '@/api/errors';
import {
  useAddToWatchlist,
  useAnalysis,
  useIndicators,
  useInvalidateWatchlist,
  useMarkAlertsSeen,
  useMarkKapSeen,
  usePortfolio,
  usePriceAlerts,
  usePrices,
  useRadar,
  useRemoveFromWatchlist,
  useWatchlist,
} from '@/api/hooks';
import { CatalystRow, ChartBadge, ChartRows, FactorRows, flowHint, InvalidationBox, MacroRows, NARROW, RegimeBadge, StoryRows } from '@/components/AnalysisFactors';
import { AnalysisProgress } from '@/components/AnalysisProgress';
import { BenchmarkCard } from '@/components/BenchmarkCard';
import { ScoreBar, ShareBar } from '@/components/charts';
import { FundamentalsPanel } from '@/components/FundamentalsPanel';
import { FundProfilePanel, FundSizeCard } from '@/components/FundProfilePanel';
import { Crossfade } from '@/components/Crossfade';
import { Icon } from '@/components/Icon';
import { MacdPanel, RsiPanel } from '@/components/IndicatorPanels';
import { NearTermRow } from '@/components/NearTerm';
import { type ChartKind, PriceChart, SessionLegend, type SessionLines } from '@/components/PriceChart';
import { RadarCard } from '@/components/RadarCard';
import { Disclaimer, Screen } from '@/components/Screen';
import { ChartSkeleton, PriceSkeleton } from '@/components/Skeleton';
import { AppText, Card, Collapsible, Dot, FeedTag, IconButton, Notice, Pill, PrimaryButton, QueryNotice, Segmented } from '@/components/ui';
import { useChartView } from '@/components/useChartView';
import { VolumeChart } from '@/components/VolumeChart';
import { getLang, localized, tx } from '@/i18n';
import {
  amount,
  calendarDay,
  codeOf,
  displayName,
  marketOf,
  money,
  nf,
  pct,
  percent,
  priceDecimals,
  quantity,
  relativeTime,
  sessionDayTime,
  sessionTime,
  shortDate,
  signed,
  signedAmount,
  unitCost,
} from '@/lib/format';
import { isStale, staleNotice } from '@/lib/freshness';
import {
  CONFIDENCE_WORD,
  directionColors,
  FALLBACK_REASON,
  MOMENTUM_WORD,
  quotaNote,
  SCENARIO_WORD,
  signDirection,
  TREND_WORD,
  VOLATILITY_WORD,
} from '@/lib/labels';
import { useSettings, useTheme } from '@/theme/settings';
import { radius, space } from '@/theme/tokens';

const RANGES = (): { value: PriceRange; label: string }[] => [
  { value: '1d', label: tx('1G', '1D') },
  { value: '1wk', label: tx('1H', '1W') },
  { value: '1mo', label: tx('1A', '1M') },
  { value: '3mo', label: tx('3A', '3M') },
  { value: '6mo', label: tx('6A', '6M') },
  { value: '1y', label: '1Y' },
];
/** A fund has one price per day. */
const FUND_RANGES = () => RANGES().filter((r) => r.value !== '1d');
const BAR_WORD = localized<Record<PriceInterval, string>>({
  tr: { '5m': '5 dakikalık', '15m': '15 dakikalık', '1h': 'Saatlik', '1d': 'Günlük', '1wk': 'Haftalık' },
  en: { '5m': '5-minute', '15m': '15-minute', '1h': 'Hourly', '1d': 'Daily', '1wk': 'Weekly' },
});
const CHART_HEIGHT = 220;

/** Daily candles are unreadable beyond ~6 months on a phone, so a year uses weekly ones. */
function intervalOf(range: PriceRange, kind: ChartKind, fund: boolean): PriceInterval {
  if (range === '1d') return '5m';
  if (range === '1wk') return fund ? '1d' : '1h';
  return range === '1y' && kind === 'candle' ? '1wk' : '1d';
}

type Section = 'scenarios' | 'scores' | 'technical' | 'risks' | 'drivers' | 'catalysts' | 'macro';

function rsiZone(v: number): string {
  return v >= 70 ? tx('aşırı alım bölgesi', 'overbought zone') : v <= 30 ? tx('aşırı satım bölgesi', 'oversold zone') : tx('nötr bölge', 'neutral zone');
}

function scenarioDirection(kind: 'bullish' | 'base' | 'bearish') {
  return kind === 'base' ? 'neutral' : kind;
}

function AnalysisBody({
  report,
  open,
  toggle,
  technical,
  intraday,
}: {
  report: AnalysisReport;
  open: Section | null;
  toggle: (s: Section) => void;
  technical: React.ReactNode;
  intraday: PriceSeries | undefined;
}) {
  const t = useTheme();
  const narrow = useWindowDimensions().width < NARROW;
  const dominant = report.scenarios.find((s) => s.kind === report.dominant_scenario);
  const [, domText] = directionColors(t, scenarioDirection(report.dominant_scenario));
  const parts = report.scenarios.map((s) => ({
    key: s.kind,
    value: s.probability,
    color: directionColors(t, scenarioDirection(s.kind))[0],
  }));
  const ts = report.technical_summary;
  const chartLines = new Set((report.chart_structures ?? []).map((s) => s.text)); // shown as rows already
  const ss = report.sentiment_summary;
  const shown = new Set(report.catalysts.map((c) => c.id));
  const scores = [
    { label: tx('Teknik', 'Technical'), value: report.scores.technical },
    { label: tx('Haber', 'News'), value: report.scores.sentiment },
    { label: tx('Birleşik', 'Combined'), value: report.scores.composite },
  ];

  return (
    <>
      <View style={{ gap: space.sm }}>
        <View style={styles.reportTop}>
          <AppText variant="caption" tone="muted">
            {tx('Kısa vadeli görünüm', 'Short-term outlook')}
          </AppText>
          <View style={styles.badges}>
            {report.market_regime ? <RegimeBadge regime={report.market_regime} /> : null}
            <ChartBadge report={report} />
          </View>
        </View>
        <AppText variant="title" color={domText}>
          {SCENARIO_WORD[report.dominant_scenario]}
        </AppText>
        <AppText variant="footnote" tone="secondary" numeric>
          {dominant ? `${percent(dominant.probability * 100, 0)} ${tx('olasılık', 'probability')}` : ''} · {CONFIDENCE_WORD[report.confidence]}
        </AppText>
      </View>
      <View style={{ gap: space.sm }}>
        <ShareBar parts={parts} />
        <View
          style={{ flexDirection: 'row', flexWrap: 'wrap', justifyContent: narrow ? 'flex-start' : 'space-between', columnGap: space.md, rowGap: 4 }}
          accessible
          accessibilityLabel={report.scenarios.map((s) => `${SCENARIO_WORD[s.kind]} ${percent(s.probability * 100, 0)}`).join(', ')}>
          {report.scenarios.map((s) => (
            <View key={s.kind} style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
              <Dot color={directionColors(t, scenarioDirection(s.kind))[0]} />
              <AppText variant="caption" tone="secondary" numeric>
                {SCENARIO_WORD[s.kind]} {percent(s.probability * 100, 0)}
              </AppText>
            </View>
          ))}
        </View>
        <NearTermRow series={intraday} />
      </View>

      <View>
        <Collapsible title={tx('Senaryolar', 'Scenarios')} hint={tx('Üç senaryonun gerekçeleri', 'The reasoning behind the three scenarios')} open={open === 'scenarios'} onToggle={() => toggle('scenarios')}>
          {report.scenarios.map((s) => (
            <View key={s.kind} style={{ gap: 4 }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
                <Dot color={directionColors(t, scenarioDirection(s.kind))[0]} />
                <AppText variant="callout" style={{ fontWeight: '600' }}>
                  {SCENARIO_WORD[s.kind]} · {percent(s.probability * 100, 1)}
                </AppText>
              </View>
              <AppText variant="footnote" tone="secondary">
                {s.thesis}
              </AppText>
            </View>
          ))}
          {report.invalidation_condition ? (
            <AppText variant="footnote" tone="secondary">
              {report.invalidation_condition}.
            </AppText>
          ) : null}
        </Collapsible>
        <Collapsible title={tx('Skorlar / teknik detay', 'Scores / technical detail')} hint={tx('−1 düşüş · +1 yükseliş', '−1 down · +1 up')} open={open === 'scores'} onToggle={() => toggle('scores')}>
          {scores.map((s) => (
            <View key={s.label} style={{ gap: 6 }}>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
                <AppText variant="footnote" tone="secondary">
                  {s.label}
                </AppText>
                <AppText variant="footnote" numeric style={{ fontWeight: '600' }}>
                  {s.value === null ? tx('Veri yok', 'No data') : signed(s.value, 2)}
                </AppText>
              </View>
              <ScoreBar value={s.value} />
            </View>
          ))}
          <ChartRows report={report} />
          <FactorRows report={report} />
          <AppText variant="caption" tone="muted">
            {tx(
              `Belirsizlik ${percent(report.scores.uncertainty * 100, 0)} · ${ss.material_count} önemli haber / ${ss.window_days} gün`,
              `Uncertainty ${percent(report.scores.uncertainty * 100, 0)} · ${ss.material_count} material news / ${ss.window_days} days`,
            )}
          </AppText>
          {report.rationale.filter((r) => !chartLines.has(r) && !r.startsWith('Zaman uyumu:') && !r.startsWith('Timeframes:')).map((r) => (
            <AppText key={r} variant="footnote" tone="secondary">
              • {r}
            </AppText>
          ))}
        </Collapsible>
        <Collapsible
          title={tx('Teknik görünüm', 'Technical view')}
          hint={`Trend ${TREND_WORD[ts.trend].toLowerCase()} · momentum ${MOMENTUM_WORD[ts.momentum].toLowerCase()} · ${tx('oynaklık', 'volatility')} ${VOLATILITY_WORD[ts.volatility].toLowerCase()}`}
          open={open === 'technical'}
          onToggle={() => toggle('technical')}>
          {technical}
        </Collapsible>
        <Collapsible title={tx('Riskler', 'Risks')} hint={tx(`${report.risks.length} madde`, `${report.risks.length} items`)} open={open === 'risks'} onToggle={() => toggle('risks')}>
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
        {report.catalysts.length || report.news_flow ? (
          <Collapsible
            title={tx('Haber & KAP katalizör özeti', 'News & KAP catalysts')}
            hint={report.news_flow ? flowHint(report.news_flow) : tx(`${report.catalysts.length} önemli bildirim`, `${report.catalysts.length} material disclosures`)}
            open={open === 'catalysts'}
            onToggle={() => toggle('catalysts')}>
            {report.catalysts.map((c) => (
              <CatalystRow key={c.id} catalyst={c} />
            ))}
            {report.news_flow ? <StoryRows flow={{ ...report.news_flow, stories: report.news_flow.stories.filter((s) => !shown.has(s.id)) }} /> : null}
          </Collapsible>
        ) : null}
        {report.macro?.bullets.length ? (
          <Collapsible
            title={tx('Makro bağlam', 'Macro context')}
            hint={tx('Piyasa geneli: faiz, enflasyon, endeksler', 'The wider market: rates, inflation, indices')} open={open === 'macro'} onToggle={() => toggle('macro')}>
            <MacroRows macro={report.macro} />
          </Collapsible>
        ) : null}
        {ss.top_drivers.length ? (
          <Collapsible
            title={tx('Skoru etkileyen haberler', 'News behind the score')}
            hint={tx(`${ss.news_count} haber tarandı`, `${ss.news_count} news scanned`)} open={open === 'drivers'} onToggle={() => toggle('drivers')}>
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
        {report.model.llm ?? tx('şablon', 'template')} · {report.model.scoring_version} · {shortDate(report.generated_at)}
      </AppText>
    </>
  );
}

/** The disclosure behind a "Yeni KAP" (watchlist) or "Olumsuz KAP" (portfolio) badge. */
function KapCard({ alert, label }: { alert: Pick<KapAlert, 'title' | 'url' | 'published_at' | 'count'>; label: string }) {
  const t = useTheme();
  return (
    <Pressable
      onPress={() => void WebBrowser.openBrowserAsync(alert.url)}
      accessibilityRole="link"
      accessibilityLabel={tx(`${label} bildirimi: ${alert.title}. Kaynağı aç`, `${label} disclosure: ${alert.title}. Open source`)}
      style={({ pressed }) => [styles.kap, { backgroundColor: t.surface, borderColor: t.border, opacity: pressed ? 0.7 : 1 }]}>
      <View style={{ flex: 1, gap: 6 }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
          <Pill label={label} color={t.warnText} background={t.warnSoft} />
          <AppText variant="caption" tone="muted">
            {relativeTime(alert.published_at)}
            {alert.count > 1 ? ` · ${alert.count} ${tx('bildirim', 'disclosures')}` : ''}
          </AppText>
        </View>
        <AppText variant="callout" numberOfLines={2}>
          {alert.title}
        </AppText>
      </View>
      <Icon name="external" size={16} color={t.textMuted} />
    </Pressable>
  );
}

function editPosition(symbol: string) {
  router.push({ pathname: '/position', params: { symbol } });
}

function PositionCard({ position }: { position: PortfolioPosition }) {
  const t = useTheme();
  const { currency } = position;
  const [, pnlColor] = directionColors(t, signDirection(position.pnl));
  return (
    <Card style={{ gap: space.md, paddingVertical: space.lg }}>
      <View style={styles.positionTop}>
        <AppText variant="headline" style={{ flex: 1 }}>
          {tx('Pozisyonunuz', 'Your position')}
        </AppText>
        <Pressable
          onPress={() => router.push({ pathname: '/holding', params: { symbol: position.symbol } })}
          accessibilityRole="button"
          accessibilityLabel={tx('Pozisyonun işlemleri', 'Transactions of the position')}
          style={styles.textButton}>
          <AppText variant="callout" tone="secondary" style={{ fontWeight: '600' }}>
            {tx('İşlemler', 'Transactions')}
          </AppText>
        </Pressable>
      </View>
      <View style={styles.positionTop}>
        <View style={{ flex: 1, gap: 2 }}>
          <AppText variant="title" numeric>
            {position.value === null ? tx('Fiyat alınamadı', 'No price') : amount(position.value, currency)}
          </AppText>
          <AppText variant="footnote" tone="muted" numeric>
            {quantity(position.quantity)} {tx('adet', 'units')} · {unitCost(position.average_cost, currency)}
          </AppText>
        </View>
        {position.pnl === null ? null : (
          <View style={{ alignItems: 'flex-end', gap: 2 }}>
            <AppText variant="headline" numeric color={pnlColor}>
              {pct(position.pnl_ratio)}
            </AppText>
            <AppText variant="footnote" numeric color={pnlColor}>
              {signedAmount(position.pnl, currency)}
            </AppText>
          </View>
        )}
      </View>
    </Card>
  );
}

/** The model's plain-language summary, under the chart and its invalidation level; the numbers in it come from code. */
function AiSummaryBox({ report }: { report: AnalysisReport }) {
  const t = useTheme();
  const note =
    report.fallback_reason === 'user_quota'
      ? quotaNote()
      : report.mode === 'fallback'
      ? tx(
          `Şablon metin (${FALLBACK_REASON[report.fallback_reason ?? ''] ?? 'yedek mod'}); sayılar aynı.`,
          `Template text (${FALLBACK_REASON[report.fallback_reason ?? ''] ?? 'fallback mode'}); the numbers are the same.`,
        )
      : tx(
          'Yapay zeka tarafından yazıldı; sayılar koddan hesaplanır. Yatırım tavsiyesi değildir.',
          'Written by AI; the numbers are calculated by code. Not investment advice.',
        );
  return (
    <View
      accessible
      accessibilityLabel={`${tx('Esvex AI Özeti', 'Esvex AI Summary')}. ${report.summary} ${note}`}
      style={[styles.aiBox, { borderColor: t.accent, backgroundColor: t.accentSoft, borderRadius: t.cardRadius }]}>
      <View style={styles.aiTitle}>
        <Icon name="sparkle" size={16} color={t.accent} />
        <AppText variant="headline">{tx('Esvex AI Özeti', 'Esvex AI Summary')}</AppText>
      </View>
      <AppText variant="body">{report.summary}</AppText>
      <AppText variant="caption" tone="muted">
        {note}
      </AppText>
    </View>
  );
}

const TICK_WIDTH = 44;
const TICK_GAP = 60;

/** Hour marks under a one-day chart (10:00, 13:00 …), at bars that start an hour, spaced so that they never touch. */
function IntradayAxis({ bars }: { bars: readonly { t: string }[] }) {
  const [width, setWidth] = useState(0);
  const ticks: { x: number; label: string }[] = [];
  if (width > 0 && bars.length > 1) {
    const slot = width / bars.length;
    for (let i = 0; i < bars.length; i++) {
      const time = sessionTime(bars[i]!.t);
      if (!time.endsWith(':00')) continue; // only a bar that starts the hour is labelled: no "17:00" on a 17:30 open
      // left edge of the label, kept inside the chart; spacing is measured on what is drawn
      const x = Math.max(0, Math.min(width - TICK_WIDTH, (i + 0.5) * slot - TICK_WIDTH / 2));
      const last = ticks.at(-1);
      if (last && x - last.x < TICK_GAP) continue;
      ticks.push({ x, label: time });
    }
  }
  return (
    <View
      style={styles.ticks}
      onLayout={(e) => setWidth(Math.round(e.nativeEvent.layout.width))}
      accessibilityLabel={ticks.length ? `${tx('Saatler', 'Hours')} ${ticks.map((k) => k.label).join(', ')}` : undefined}>
      {ticks.map((k) => (
        <AppText
          key={k.label}
          variant="caption"
          tone="muted"
          numeric
          style={[styles.tick, { left: k.x }]}>
          {k.label}
        </AppText>
      ))}
    </View>
  );
}

function NoIntraday() {
  return (
    <AppText variant="footnote" tone="muted">
      {tx('1G görünümünde gösterilmez. 1H veya daha uzun bir aralık seçin.', 'Not shown in the 1D view. Choose 1W or a longer range.')}
    </AppText>
  );
}

function PanelState({ state }: { state: string }) {
  const t = useTheme();
  return state === 'loading' ? (
    <ActivityIndicator color={t.accent} />
  ) : (
    <AppText variant="footnote" color={t.downText}>
      {state}
    </AppText>
  );
}

export default function AssetScreen() {
  const t = useTheme();
  const { symbol: raw } = useLocalSearchParams<{ symbol: string }>();
  const symbol = String(raw ?? '').toUpperCase();
  const market = marketOf(symbol);
  const code = codeOf(symbol);

  const [selected, setRange] = useState<PriceRange>('3mo');
  const [panels, setPanels] = useState({ rsi: false, macd: false, fundamentals: false, fund: false });
  const [open, setOpen] = useState<Section | null>(null);
  const [requested, setRequested] = useState(false);

  const watchlist = useWatchlist();
  const entry = watchlist.data?.items.find((i) => i.symbol === symbol);
  const watched = !!entry;
  const adder = useAddToWatchlist();
  const remover = useRemoveFromWatchlist();
  const invalidateWatchlist = useInvalidateWatchlist();

  // The header compares daily closes whatever the chart shows, so it keeps its own month of them.
  const isFund = market === 'TEFAS';
  const range: PriceRange = isFund && selected === '1d' ? '1mo' : selected;
  const prices = usePrices(symbol, '1mo', '1d', { poll: range !== '1d' });
  const isNav = prices.data?.provenance.price_kind === 'nav' || isFund;
  const { chart, setChart } = useSettings();
  const kind: ChartKind = isNav ? 'line' : chart;
  const interval = intervalOf(range, kind, isNav);
  const series = usePrices(symbol, range, interval);
  const yearly = usePrices(symbol, range, '1d', { enabled: interval === '1wk' });
  // While the next range loads, the bars of the last one stay: labels follow what is on screen.
  const shown = series.data;
  const shownRange = shown?.range ?? range;
  const shownInterval = shown?.interval ?? interval;
  const session = shown?.intraday ?? null;
  const bars = useMemo(() => shown?.bars ?? [], [shown]);
  const seriesKey = `${symbol}|${shownRange}|${shownInterval}`;
  const view = useChartView(bars, seriesKey);
  const { scrub } = view.control;
  const sessionLines = useMemo<SessionLines | undefined>(
    () => (session ? { previousClose: session.previous_close, vwap: session.intraday_vwap } : undefined),
    [session],
  );

  // A cached brief on the watchlist means the server already has the report: load it right away.
  const hasBrief = !!entry?.analysis;
  const [kapAlert, setKapAlert] = useState<KapAlert | null>(null);
  if (entry?.new_kap && entry.new_kap.scored_until !== kapAlert?.scored_until) setKapAlert(entry.new_kap);
  const markKapSeen = useMarkKapSeen();
  useEffect(() => {
    // Opening the asset clears the badge; the card below stays for this visit.
    if (kapAlert) markKapSeen(symbol, kapAlert);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kapAlert?.scored_until]);
  const priceAlerts = usePriceAlerts();
  const waiting = (priceAlerts.data?.items ?? []).filter((a) => a.symbol === symbol && a.triggered_at === null).length;
  const portfolio = usePortfolio();
  const position = portfolio.data?.positions.find((p) => p.symbol === symbol);
  const radar = useRadar({ symbol });
  const [negativeKap, setNegativeKap] = useState<PortfolioPosition['negative_kap']>(null);
  if (position?.negative_kap && position.negative_kap.id !== negativeKap?.id) setNegativeKap(position.negative_kap);
  const alertsUntil = position?.alerts_until;
  const markAlertsSeen = useMarkAlertsSeen();
  useEffect(() => {
    if (alertsUntil) markAlertsSeen(symbol, alertsUntil); // same idea as the KAP badge above
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [alertsUntil]);
  const analysis = useAnalysis(symbol, requested || hasBrief);
  const report = analysis.data;
  useEffect(() => {
    if (analysis.isSuccess) invalidateWatchlist();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [analysis.isSuccess]);

  const disclaimer = $api.useQuery('get', '/api/v1/meta/disclaimer', { params: { query: { lang: getLang() } } }, { staleTime: Infinity });
  const intraday = usePrices(symbol, '1d', '5m', { enabled: !isFund && (range === '1d' || !!report), poll: range === '1d' });
  const indicators = useIndicators(symbol, range, interval, range !== '1d' && (panels.rsi || panels.macd));

  const indicatorMaps = useMemo(() => {
    const rsi = new Map<string, number | null>();
    const macd = new Map<string, { macd: number | null; signal: number | null; hist: number | null }>();
    for (const s of indicators.data?.series ?? []) {
      if (s.kind === 'line' && s.key === 'rsi14') s.points.forEach((p) => rsi.set(p.t, p.value));
      if (s.kind === 'macd') s.points.forEach((p) => macd.set(p.t, p));
    }
    return { rsi, macd };
  }, [indicators.data]);
  const aligned = useMemo(() => {
    const { rsi, macd } = indicatorMaps;
    return {
      rsi: view.bars.map((b) => rsi.get(b.t) ?? null),
      macd: view.bars.map((b) => macd.get(b.t)?.macd ?? null),
      signal: view.bars.map((b) => macd.get(b.t)?.signal ?? null),
      hist: view.bars.map((b) => macd.get(b.t)?.hist ?? null),
    };
  }, [indicatorMaps, view.bars]);

  const daily = prices.data?.bars ?? [];
  const last = daily[daily.length - 1];
  const prev = daily[daily.length - 2];
  // The daily bar of a session can appear hours after its hourly ones.
  const newest = bars[bars.length - 1];
  const ahead = shownInterval === '1h' && newest && last && newest.t.slice(0, 10) > last.t.slice(0, 10) ? newest : undefined;
  const focus = scrub !== null ? (view.bars[scrub] ?? last) : (ahead ?? last);
  const headline = session && scrub === null ? session.last_price : focus?.c;
  // Readouts follow the finger, otherwise the newest bar (even when it is zoomed out of view).
  const candle = scrub !== null ? view.bars[scrub] : newest;
  const dayChange =
    session ? session.change
    : last && ahead ? ahead.c / last.c - 1
    : last && prev ? last.c / prev.c - 1
    : null;
  const first = bars[0];
  // A week and a session start from the close before them, longer ranges from their first close.
  const before = first && shownRange === '1wk' ? daily.filter((b) => b.t.slice(0, 10) < first.t.slice(0, 10)).at(-1) : undefined;
  const base = session
    ? session.previous_close
    : (before?.c ?? (shownInterval === '1wk' ? yearly.data?.bars[0]?.c : undefined) ?? first?.c ?? null);
  const rangeChange = base && headline !== undefined ? headline / base - 1 : null;
  const rangeLabel = RANGES().find((r) => r.value === shownRange)?.label ?? '';
  const hasVolume = view.bars.some((b) => b.v !== null && b.v > 0);
  const barTime = (t: string) =>
    shownRange === '1d' || shownInterval === '1h' ? sessionDayTime(t)
    : shownInterval === '1wk' ? tx(`${shortDate(t)} haftası`, `week of ${shortDate(t)}`) : shortDate(t);
  const currency = prices.data?.currency ?? null;
  const name = displayName(prices.data?.name ?? entry?.name, code);
  const [, dayColor] = directionColors(t, signDirection(scrub !== null ? rangeChange : dayChange));

  const levels = useMemo(() => {
    if (open !== 'technical' || !report) return [];
    const { support, resistance } = report.technical_summary.key_levels;
    return [
      ...support.map((value) => ({ value, kind: 'support' as const })),
      ...resistance.map((value) => ({ value, kind: 'resistance' as const })),
    ];
  }, [open, report]);
  const weeklyLabel = interval === '1wk' ? tx(' · haftalık', ' · weekly') : interval === '1h' ? tx(' · saatlik', ' · hourly') : '';
  const rsiNow = candle ? (indicatorMaps.rsi.get(candle.t) ?? null) : null;
  const macdNow = candle ? indicatorMaps.macd.get(candle.t) : undefined;
  const macdDecimals = isNav ? 5 : 2;
  const panelState = indicators.error ? describeError(indicators.error).message : indicators.isFetching && !indicators.data ? 'loading' : null;
  const price = (v: number) => nf(v, priceDecimals(market, v));
  const axisLabel = (bar: { t: string } | undefined) => (bar ? shortDate(bar.t) : '');

  const technical = report ? (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: 'row', gap: space.xl }}>
        <View style={{ flex: 1, gap: 4 }}>
          <AppText variant="caption" tone="muted">
            {tx('Destek', 'Support')}
          </AppText>
          {report.technical_summary.key_levels.support.map((v) => (
            <AppText key={v} variant="callout" numeric>
              {nf(v, priceDecimals(market, v))}
            </AppText>
          ))}
        </View>
        <View style={{ flex: 1, gap: 4 }}>
          <AppText variant="caption" tone="muted">
            {tx('Direnç', 'Resistance')}
          </AppText>
          {report.technical_summary.key_levels.resistance.map((v) => (
            <AppText key={v} variant="callout" numeric>
              {nf(v, priceDecimals(market, v))}
            </AppText>
          ))}
        </View>
      </View>
      <AppText variant="caption" tone="muted">
        {tx('Seviyeler grafikte kesik çizgiyle gösterilir.', 'The levels are drawn as dashed lines on the chart.')}
      </AppText>
    </View>
  ) : null;

  return (
    <Screen>
      <View style={styles.header}>
        <IconButton icon="back" label={tx('Geri', 'Back')} color={t.text} onPress={() => (router.canGoBack() ? router.back() : router.replace('/'))} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <AppText variant="headline">{code}</AppText>
          <AppText variant="caption" tone="muted" numberOfLines={1}>
            {name}
          </AppText>
        </View>
        <IconButton
          icon={watched ? 'starFilled' : 'star'}
          label={watched ? tx('Takip listesinden çıkar', 'Remove from watchlist') : tx('Takip listesine ekle', 'Add to watchlist')}
          color={watched ? t.warn : t.textSecondary}
          onPress={() => (watched ? remover.remove(symbol) : adder.add(symbol))}
        />
      </View>

      <ScrollView contentContainerStyle={{ paddingBottom: space.xxxl }} scrollEnabled={!view.interacting}>
        <View style={styles.top}>
          <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
            {prices.isPending ? (
              <PriceSkeleton />
            ) : !prices.data ? null : (
              <>
                <AppText variant="price" numeric>
                  {money(headline, currency, market)}
                </AppText>
                <AppText variant="callout" numeric color={dayColor}>
                  {scrub !== null && focus
                    ? `${pct(rangeChange)} · ${barTime(focus.t)}`
                    : session
                      ? tx(`${pct(dayChange)} önceki kapanışa göre`, `${pct(dayChange)} from the previous close`)
                      : tx(`${pct(dayChange)} günlük · ${pct(rangeChange)} ${rangeLabel}`, `${pct(dayChange)} daily · ${pct(rangeChange)} ${rangeLabel}`)}
                </AppText>
                <View style={styles.feed}>
                  <FeedTag provenance={session && shown ? shown.provenance : prices.data.provenance} />
                  {session ? (
                    <AppText variant="caption" tone="muted" numeric>
                      {calendarDay(session.session_date)}
                    </AppText>
                  ) : last ? (
                    <AppText variant="caption" tone="muted" numeric>
                      {shortDate((ahead ?? last).t)}
                    </AppText>
                  ) : null}
                </View>
              </>
            )}
          </View>
          {isNav ? null : (
            <IconButton
              icon={kind === 'candle' ? 'chart' : 'candles'}
              label={kind === 'candle' ? tx('Çizgi grafiğe geç', 'Switch to line chart') : tx('Mum grafiğe geç', 'Switch to candle chart')}
              onPress={() => setChart(kind === 'candle' ? 'line' : 'candle')}
            />
          )}
        </View>
        {prices.error ? (
          <View style={styles.notice}>
            <QueryNotice query={prices} />
          </View>
        ) : last && isStale(last.t) ? (
          <View style={styles.notice}>
            <Notice {...staleNotice(last.t)} />
          </View>
        ) : null}
        {negativeKap ? (
          <View style={styles.notice}>
            <KapCard alert={negativeKap} label={tx('Olumsuz KAP', 'Negative KAP')} />
          </View>
        ) : null}
        {kapAlert && kapAlert.id !== negativeKap?.id ? (
          <View style={styles.notice}>
            <KapCard alert={kapAlert} label={tx('Yeni KAP', 'New KAP')} />
          </View>
        ) : null}

        <View style={{ paddingHorizontal: space.xl, paddingTop: space.lg, gap: space.md }}>
          {kind === 'candle' ? (
            <View
              style={styles.ohlc}
              accessible
              accessibilityLabel={
                candle
                  ? tx(
                      `Açılış ${price(candle.o)}, en yüksek ${price(candle.h)}, en düşük ${price(candle.l)}, kapanış ${price(candle.c)}`,
                      `Open ${price(candle.o)}, high ${price(candle.h)}, low ${price(candle.l)}, close ${price(candle.c)}`,
                    )
                  : undefined
              }>
              {candle
                ? ([[tx('A', 'O'), candle.o], [tx('Y', 'H'), candle.h], [tx('D', 'L'), candle.l], [tx('K', 'C'), candle.c]] as const).map(([label, v]) => (
                    <AppText key={label} variant="caption" tone="secondary" numeric>
                      <AppText variant="caption" tone="muted">{`${label} `}</AppText>
                      {price(v)}
                    </AppText>
                  ))
                : null}
            </View>
          ) : null}
          <Crossfade id={view.bars.length ? `${seriesKey}|${kind}` : 'state'} height={CHART_HEIGHT}>
            {view.bars.length ? (
              <PriceChart
                bars={view.bars}
                kind={kind}
                height={CHART_HEIGHT}
                levels={levels}
                session={sessionLines}
                control={view.control}
                accessibilityLabel={tx(
                  `${code} ${kind === 'candle' ? 'mum' : 'çizgi'} grafiği, ${rangeLabel}, ${BAR_WORD[shownInterval].toLowerCase()}`,
                  `${code} ${kind === 'candle' ? 'candle' : 'line'} chart, ${rangeLabel}, ${BAR_WORD[shownInterval].toLowerCase()}`,
                )}
              />
            ) : (
              <View style={styles.chartState}>
                {series.error && !prices.error ? (
                  <QueryNotice query={series} />
                ) : series.isFetching ? (
                  <ChartSkeleton height={CHART_HEIGHT} />
                ) : null}
              </View>
            )}
          </Crossfade>
          {isFund ? null : hasVolume ? (
            <VolumeChart
              bars={view.bars}
              control={view.control}
              label={(i) => (view.bars[i] ? barTime(view.bars[i].t) : '')}
              accessibilityLabel={tx(`${code} işlem hacmi grafiği, ${rangeLabel}`, `${code} volume chart, ${rangeLabel}`)}
            />
          ) : null}
          <View>
            {shownRange === '1d' && view.bars.length ? <IntradayAxis bars={view.bars} /> : null}
            <View style={styles.axis}>
              <AppText variant="caption" tone="muted" numeric>
                {shownRange === '1d' ? '' : axisLabel(view.bars[0])}
              </AppText>
              {view.zoomed ? (
                <Pressable onPress={view.reset} accessibilityRole="button" accessibilityLabel={tx('Yakınlaştırmayı sıfırla', 'Reset zoom')} hitSlop={14}>
                  <AppText variant="caption" tone="secondary">
                    {tx('Tümünü göster', 'Show all')}
                  </AppText>
                </Pressable>
              ) : shown ? (
                <AppText variant="caption" tone="muted">
                  {BAR_WORD[shownInterval]}
                </AppText>
              ) : null}
              <AppText variant="caption" tone="muted" numeric>
                {shownRange === '1d' ? '' : axisLabel(view.bars[view.bars.length - 1])}
              </AppText>
            </View>
            <View style={styles.caption}>{sessionLines ? <SessionLegend session={sessionLines} format={price} /> : null}</View>
          </View>
          <Segmented
            label={tx('Zaman aralığı', 'Time range')}
            options={isFund ? FUND_RANGES() : RANGES()}
            value={range}
            onChange={setRange}
            fill
            busy={series.isFetching && (series.isPlaceholderData || !shown)}
          />
          {report ? (
            <View style={{ gap: space.md }}>
              <InvalidationBox report={report} />
              <AiSummaryBox report={report} />
            </View>
          ) : null}
          {isFund ? <FundSizeCard symbol={symbol} /> : null}
          <View>
            <Collapsible
              title="RSI"
              hint={panels.rsi && rsiNow !== null ? `${nf(rsiNow, 1)} · ${rsiZone(rsiNow)}${weeklyLabel}` : `${tx('Aşırı alım / satım', 'Overbought / oversold')} · 14${weeklyLabel}`}
              open={panels.rsi}
              onToggle={() => setPanels((p) => ({ ...p, rsi: !p.rsi }))}>
              {range === '1d' ? (
                <NoIntraday />
              ) : panelState === null ? (
                <>
                  <RsiPanel values={aligned.rsi} control={view.control} />
                  <AppText variant="caption" tone="muted">
                    {tx('Kesikli çizgiler 70 (aşırı alım) ve 30 (aşırı satım)', 'Dashed lines at 70 (overbought) and 30 (oversold)')}
                  </AppText>
                </>
              ) : (
                <PanelState state={panelState} />
              )}
            </Collapsible>
            <Collapsible
              title="MACD"
              hint={
                panels.macd && typeof macdNow?.macd === 'number'
                  ? `${signed(macdNow.macd, macdDecimals)} · ${tx('sinyal', 'signal')} ${signed(macdNow.signal, macdDecimals)}${weeklyLabel}`
                  : `Momentum · 12/26/9${weeklyLabel}`
              }
              open={panels.macd}
              onToggle={() => setPanels((p) => ({ ...p, macd: !p.macd }))}>
              {range === '1d' ? (
                <NoIntraday />
              ) : panelState === null ? (
                <>
                  <MacdPanel macd={aligned.macd} signal={aligned.signal} hist={aligned.hist} control={view.control} />
                  <AppText variant="caption" tone="muted">
                    {tx('Düz çizgi MACD · kesikli çizgi sinyal · çubuklar fark', 'Solid line MACD · dashed line signal · bars the difference')}
                  </AppText>
                </>
              ) : (
                <PanelState state={panelState} />
              )}
            </Collapsible>
            {market === 'BIST' ? (
              <Collapsible
                title={tx('Temel göstergeler', 'Key figures')}
                hint={tx('F/K · PD/DD · piyasa değeri', 'P/E · P/B · market cap')}
                open={panels.fundamentals}
                onToggle={() => setPanels((p) => ({ ...p, fundamentals: !p.fundamentals }))}>
                <FundamentalsPanel symbol={symbol} />
              </Collapsible>
            ) : null}
            {market === 'TEFAS' ? (
              <Collapsible
                title={tx('Varlık dağılımı ve fon künyesi', 'Allocation and fund profile')}
                hint={tx('Dağılım · risk değeri · kurucu', 'Allocation · risk score · manager')}
                open={panels.fund}
                onToggle={() => setPanels((p) => ({ ...p, fund: !p.fund }))}>
                <FundProfilePanel symbol={symbol} />
              </Collapsible>
            ) : null}
          </View>
        </View>

        <View style={{ paddingHorizontal: space.xl, paddingTop: space.xxl, gap: space.lg }}>
          {market === 'TEFAS' ? <BenchmarkCard symbol={symbol} /> : null}
          {position ? (
            <PositionCard position={position} />
          ) : portfolio.data ? (
            <Pressable
              onPress={() => editPosition(symbol)}
              accessibilityRole="button"
              style={({ pressed }) => [styles.addPosition, { borderColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
              <Icon name="plus" size={16} strokeWidth={2.4} color={t.text} />
              <AppText variant="callout" style={{ fontWeight: '600' }}>
                {tx('Portföye ekle', 'Add to portfolio')}
              </AppText>
            </Pressable>
          ) : null}
          <Pressable
            onPress={() => router.push({ pathname: '/price-alert', params: { symbol } })}
            accessibilityRole="button"
            accessibilityLabel={waiting ? tx(`Alarm kur. ${waiting} alarm bekliyor`, `Set alert. ${waiting} alerts waiting`) : tx('Alarm kur', 'Set alert')}
            style={({ pressed }) => [styles.addPosition, { borderColor: t.border, opacity: pressed ? 0.6 : 1 }]}>
            <Icon name="bell" size={16} strokeWidth={2.2} color={t.text} />
            <AppText variant="callout" style={{ fontWeight: '600' }}>
              {tx('Alarm Kur', 'Set Alert')}
            </AppText>
            {waiting ? (
              <AppText variant="caption" tone="muted" numeric>
                {tx(`${waiting} bekliyor`, `${waiting} waiting`)}
              </AppText>
            ) : null}
          </Pressable>
          {radar.data?.items.map((s) => (
            <RadarCard key={s.id} signal={s} onAsset />
          ))}
          <Card daisy style={{ gap: space.xl }}>
            {report ? (
              <AnalysisBody report={report} open={open} toggle={(s) => setOpen((cur) => (cur === s ? null : s))} technical={technical} intraday={intraday.data} />
            ) : analysis.isFetching ? (
              <AnalysisProgress fund={market === 'TEFAS'} />
            ) : (
              <View style={{ gap: space.md }}>
                <AppText variant="headline">{tx('Yapay zeka analizi', 'AI analysis')}</AppText>
                {analysis.error ? (
                  <Notice {...describeError(analysis.error)} />
                ) : (
                  <AppText variant="footnote" tone="secondary">
                    {tx(
                      'Teknik göstergeler ve güncel haberlerden kısa vadeli senaryolar ile sade bir özet oluşturur.',
                      'Builds short-term scenarios and a plain summary from technical indicators and the latest news.',
                    )}
                  </AppText>
                )}
                <PrimaryButton
                  label={analysis.error ? tx('Tekrar dene', 'Try again') : tx('Analizi oluştur', 'Create analysis')}
                  onPress={() => (requested ? void analysis.refetch() : setRequested(true))}
                />
              </View>
            )}
          </Card>
          <Disclaimer text={report?.disclaimer ?? disclaimer.data?.text ?? tx('Bu içerik yatırım tavsiyesi değildir.', 'This content is not investment advice.')} />
        </View>
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  reportTop: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: space.sm },
  badges: { flexDirection: 'row', flexWrap: 'wrap', gap: space.xs, flexShrink: 1 },
  header: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: space.xs, height: 56, gap: space.xs },
  feed: { flexDirection: 'row', alignItems: 'center', gap: space.sm, marginTop: 4 },
  notice: { paddingHorizontal: space.xl, paddingTop: space.lg },
  kap: { flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.lg, borderRadius: radius.lg, borderWidth: StyleSheet.hairlineWidth },
  ohlc: { flexDirection: 'row', flexWrap: 'wrap', columnGap: space.lg, minHeight: 16 },
  chartState: { height: CHART_HEIGHT, alignItems: 'center', justifyContent: 'center' },
  axis: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  positionTop: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  textButton: { height: 44, justifyContent: 'center' },
  addPosition: {
    height: 48,
    borderRadius: radius.lg,
    borderWidth: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.sm,
  },
  top: { flexDirection: 'row', alignItems: 'flex-start', paddingLeft: space.xl, paddingRight: space.md, paddingTop: space.md, gap: space.sm },
  caption: { minHeight: 16, marginTop: space.xs, justifyContent: 'center' },
  aiBox: { borderWidth: 1.5, padding: space.lg, gap: space.sm },
  aiTitle: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  ticks: { height: 18, marginBottom: 2 },
  tick: { position: 'absolute', top: 0, width: TICK_WIDTH, textAlign: 'center' },
});
