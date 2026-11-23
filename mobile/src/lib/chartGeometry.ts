/** Pure chart maths shared by the price chart and the indicator panels. */

export type Num = number | null | undefined;
export type Candle = { o: number; h: number; l: number; c: number };

const isNum = (v: Num): v is number => v !== null && v !== undefined && Number.isFinite(v);

export function linePath(values: Num[], x: (i: number) => number, y: (v: number) => number): string {
  let d = '';
  let pen = false;
  values.forEach((v, i) => {
    if (!isNum(v)) {
      pen = false;
      return;
    }
    d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`;
    pen = true;
  });
  return d;
}

export function extent(values: Num[]): [number, number] {
  let lo = Infinity;
  let hi = -Infinity;
  for (const v of values) {
    if (!isNum(v)) continue;
    lo = Math.min(lo, v);
    hi = Math.max(hi, v);
  }
  if (!Number.isFinite(lo)) return [0, 1];
  if (lo === hi) return [lo - 1, hi + 1];
  return [lo, hi];
}

/** Every bar owns an equal slot; marks sit at slot centres so all panels line up. */
export function slotScale(count: number, width: number) {
  const slot = count > 0 ? width / count : width;
  return {
    slot,
    x: (i: number) => (i + 0.5) * slot,
    index: (px: number) => Math.max(0, Math.min(count - 1, Math.floor(px / Math.max(slot, 1e-6)))),
  };
}

/** Narrower slots cannot show an outline, so rising bodies fall back to solid. */
export const HOLLOW_MIN_BODY = 3;

/** Four combined paths instead of two nodes per bar: keeps 250+ candles cheap to render. */
export function candlePaths(bars: Candle[], x: (i: number) => number, y: (v: number) => number, slot: number) {
  const body = Math.max(1, Math.min(11, slot * 0.64));
  const out = { upWick: '', upBody: '', downWick: '', downBody: '', body, hollow: body >= HOLLOW_MIN_BODY };
  bars.forEach((b, i) => {
    const up = b.c >= b.o;
    const cx = x(i);
    const top = y(Math.max(b.o, b.c));
    const bottom = Math.max(y(Math.min(b.o, b.c)), top + 1);
    const f = (v: number) => v.toFixed(1);
    const wick = `M${f(cx)} ${f(y(b.h))}V${f(top)}M${f(cx)} ${f(bottom)}V${f(Math.max(y(b.l), bottom))}`;
    const rect = `M${f(cx - body / 2)} ${f(top)}h${f(body)}V${f(bottom)}h${f(-body)}Z`;
    if (up) {
      out.upWick += wick;
      out.upBody += rect;
    } else {
      out.downWick += wick;
      out.downBody += rect;
    }
  });
  return out;
}

/** Visible window of a series, in bar indexes. */
export type Viewport = { start: number; count: number };
export const MIN_VISIBLE = 12;

export function clampViewport(v: Viewport, total: number): Viewport {
  const count = Math.max(Math.min(MIN_VISIBLE, total), Math.min(total, Math.round(v.count)));
  return { count, start: Math.max(0, Math.min(total - count, Math.round(v.start))) };
}

/** Pinch: the bar under the starting focal point follows the fingers (zoom and two-finger pan). */
export function pinchViewport(
  base: Viewport,
  total: number,
  pinch: { scale: number; startX: number; x: number; width: number },
): Viewport {
  const width = Math.max(1, pinch.width);
  const anchor = base.start + (pinch.startX / width) * base.count;
  const { count } = clampViewport({ start: 0, count: base.count / Math.max(pinch.scale, 0.01) }, total);
  return clampViewport({ count, start: anchor - (pinch.x / width) * count }, total);
}
