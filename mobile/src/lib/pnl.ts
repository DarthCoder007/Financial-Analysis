import type {
  PerformanceBook,
  Portfolio,
  PortfolioPerformance,
  PortfolioTotal,
} from "@/api/client";

/**
 * The total the portfolio leads with: all assets in the chosen currency when a rate is known, else the first currency.
 * Shared by the portfolio card and the radar badge so that both always show the same number.
 */
export function headlineTotal(
  data: Portfolio,
  balance: string,
): PortfolioTotal | undefined {
  const combined = data.fx
    ? data.combined.find((c) => c.currency === balance)
    : undefined;
  return combined ?? data.totals[0];
}

/** The period book in the currency of `total`; none when that currency was not computed. */
export function bookFor(
  perf: PortfolioPerformance | undefined,
  currency: string,
): PerformanceBook | undefined {
  return perf?.books.find((b) => b.currency === currency);
}
