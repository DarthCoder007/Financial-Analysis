import { type ReactNode, useRef, useState } from 'react';
import { type LayoutChangeEvent, View } from 'react-native';
import {
  GestureDetector,
  PointerType,
  useCompetingGestures,
  useHoverGesture,
  usePanGesture,
  usePinchGesture,
  useSimultaneousGestures,
  useTapGesture,
} from 'react-native-gesture-handler';

import { slotScale } from '@/lib/chartGeometry';

/** Scrub index and pinch zoom shared by the price chart and the indicator panels. */
export type ChartControl = {
  scrub: number | null;
  onScrub: (index: number | null) => void;
  /** True while a finger drives the chart: the page must not scroll. */
  onInteract: (active: boolean) => void;
  onPinchStart: () => void;
  onPinch: (pinch: { scale: number; startX: number; x: number; width: number }) => void;
};

/**
 * Touch layer of a chart panel. Horizontal drag or press-and-hold scrubs, a tap pins the bar
 * under the finger (a second tap on it lets go), two fingers zoom/pan, a mouse scrubs on hover.
 * Vertical drags are left to the page, so it scrolls over the chart.
 */
export function ChartSurface({
  count,
  height,
  control,
  accessibilityLabel,
  children,
}: {
  count: number;
  height: number;
  control: ChartControl;
  accessibilityLabel: string;
  children: (width: number) => ReactNode;
}) {
  const [width, setWidth] = useState(0);
  const pinchX = useRef(0);
  const { scrub, onScrub, onInteract, onPinchStart, onPinch } = control;

  const scrubTo = (x: number) => {
    if (count > 0) onScrub(slotScale(count, width).index(x));
  };
  const begin = (e: { x: number }) => {
    onInteract(true);
    scrubTo(e.x);
  };
  const end = () => {
    onInteract(false);
    onScrub(null);
  };

  const drag = usePanGesture({
    disableReanimated: true,
    maxPointers: 1,
    activeOffsetX: [-8, 8],
    failOffsetY: [-10, 10],
    onActivate: begin,
    onUpdate: (e) => scrubTo(e.x),
    onDeactivate: end,
  });
  const hold = usePanGesture({
    disableReanimated: true,
    maxPointers: 1,
    activateAfterLongPress: 220,
    onActivate: begin,
    onUpdate: (e) => scrubTo(e.x),
    onDeactivate: end,
  });
  const tap = useTapGesture({
    disableReanimated: true,
    maxDistance: 8,
    onActivate: (e) => {
      if (count === 0) return;
      const index = slotScale(count, width).index(e.x);
      onScrub(index === scrub ? null : index);
    },
  });
  const pinch = usePinchGesture({
    disableReanimated: true,
    onActivate: (e) => {
      pinchX.current = e.focalX;
      onInteract(true);
      onScrub(null);
      onPinchStart();
    },
    onUpdate: (e) => onPinch({ scale: e.scale, startX: pinchX.current, x: e.focalX, width }),
    onDeactivate: () => onInteract(false),
  });
  const hover = useHoverGesture({
    disableReanimated: true,
    onUpdate: (e) => {
      if (e.pointerType === PointerType.MOUSE) scrubTo(e.x);
    },
    onFinalize: (e) => {
      if (e.pointerType === PointerType.MOUSE) onScrub(null);
    },
  });
  const gesture = useSimultaneousGestures(pinch, hover, useCompetingGestures(drag, hold, tap));

  return (
    <GestureDetector gesture={gesture}>
      <View
        onLayout={(e: LayoutChangeEvent) => setWidth(Math.round(e.nativeEvent.layout.width))}
        style={{ height }}
        collapsable={false}
        accessible
        accessibilityRole="image"
        accessibilityLabel={accessibilityLabel}>
        {width > 0 ? children(width) : null}
      </View>
    </GestureDetector>
  );
}
