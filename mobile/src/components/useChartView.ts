import { useMemo, useRef, useState } from 'react';

import { clampViewport, pinchViewport, type Viewport } from '@/lib/chartGeometry';

import type { ChartControl } from './ChartSurface';

/**
 * Visible window (pinch zoom) and scrub position of a chart group. `key` identifies the series
 * (symbol, range, interval): a new key starts unzoomed.
 */
export function useChartView<T>(all: T[], key: string) {
  const [zoom, setZoom] = useState<{ key: string; view: Viewport } | null>(null);
  const [scrubState, setScrub] = useState<{ key: string; index: number } | null>(null);
  const [interacting, setInteracting] = useState(false);
  const base = useRef<Viewport>({ start: 0, count: 0 });

  const total = all.length;
  const active = zoom?.key === key ? clampViewport(zoom.view, total) : null;
  const start = active?.start ?? 0;
  const count = active?.count ?? total;
  const bars = useMemo(() => all.slice(start, start + count), [all, start, count]);
  const scrub = scrubState?.key === key && scrubState.index < bars.length ? scrubState.index : null;

  const control: ChartControl = {
    scrub,
    onScrub: (index) => setScrub(index === null ? null : { key, index }),
    onInteract: setInteracting,
    onPinchStart: () => {
      base.current = { start, count };
    },
    onPinch: (pinch) => {
      const view = pinchViewport(base.current, total, pinch);
      setZoom(view.count >= total ? null : { key, view });
    },
  };
  return { bars, control, interacting, zoomed: active !== null && count < total, reset: () => setZoom(null) };
}
