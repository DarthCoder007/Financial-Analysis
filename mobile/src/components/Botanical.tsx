import { memo } from 'react';
import { StyleSheet, View, type ViewStyle } from 'react-native';
import Svg, { Circle, G, Path } from 'react-native-svg';

import { useTheme } from '@/theme/settings';
import type { Botanical } from '@/theme/tokens';

/**
 * Daisies of the "Toz Pembe · Papatya" theme; every other theme has no botanical tokens and renders nothing.
 * They lie behind the content, take no touches and are hidden from screen readers. The pale tokens keep text on
 * top of them readable (>= 4.5:1).
 */

const PETALS = 13;

/** One path for the whole corolla (unit radius), so that a flower is two nodes. */
const COROLLA = Array.from({ length: PETALS }, (_, i) => {
  const angle = (i * 2 * Math.PI) / PETALS;
  const at = (x: number, y: number) =>
    `${(x * Math.cos(angle) - y * Math.sin(angle)).toFixed(3)} ${(x * Math.sin(angle) + y * Math.cos(angle)).toFixed(3)}`;
  return `M${at(0, -0.2)}C${at(-0.26, -0.5)} ${at(-0.2, -1)} ${at(0, -1)}C${at(0.2, -1)} ${at(0.26, -0.5)} ${at(0, -0.2)}Z`;
}).join('');

const BRANCH = 'M122 -4C100 18 74 30 44 34';
const TWIG = 'M96 18C88 38 86 54 88 74';
const LEAF = 'M0 0C5 -9 16 -12 26 -8C20 2 9 6 0 0Z';

function Flower({ x, y, r, c }: { x: number; y: number; r: number; c: Botanical }) {
  return (
    <G transform={`translate(${x} ${y}) scale(${r})`}>
      <Path d={COROLLA} fill={c.petal} stroke={c.line} strokeWidth={0.9 / r} strokeLinejoin="round" />
      <Circle r={0.24} fill={c.center} />
    </G>
  );
}

function Leaf({ x, y, angle, scale = 1, c }: { x: number; y: number; angle: number; scale?: number; c: Botanical }) {
  return <Path d={LEAF} fill={c.leaf} transform={`translate(${x} ${y}) rotate(${angle}) scale(${scale})`} />;
}

/** Grows out of the top right corner of its box; `low` stays above the controls below a header. */
function Sprig({ c, low }: { c: Botanical; low?: boolean }) {
  return (
    <>
      <Path d={low ? BRANCH : BRANCH + TWIG} stroke={c.line} strokeWidth={1.2} strokeLinecap="round" fill="none" />
      <Leaf x={78} y={26} angle={-160} scale={0.8} c={c} />
      <Leaf x={66} y={30} angle={70} scale={0.75} c={c} />
      {low ? null : (
        <>
          <Leaf x={89} y={42} angle={20} scale={0.7} c={c} />
          <Leaf x={87} y={56} angle={140} scale={0.6} c={c} />
          <Flower x={89} y={84} r={12} c={c} />
        </>
      )}
      <Flower x={38} y={34} r={17} c={c} />
      <Flower x={106} y={14} r={14} c={c} />
    </>
  );
}

function Bouquet({ c }: { c: Botanical }) {
  return (
    <>
      <Path
        d="M80 104C80 80 80 66 80 46M80 100C68 84 56 74 46 66M80 100C92 84 104 74 116 64"
        stroke={c.line}
        strokeWidth={1.2}
        strokeLinecap="round"
        fill="none"
      />
      <Leaf x={62} y={82} angle={-150} scale={0.8} c={c} />
      <Leaf x={97} y={82} angle={-10} scale={0.8} c={c} />
      <Leaf x={80} y={70} angle={-60} scale={0.65} c={c} />
      <Leaf x={80} y={78} angle={-150} scale={0.6} c={c} />
      <Flower x={42} y={58} r={16} c={c} />
      <Flower x={119} y={56} r={14} c={c} />
      <Flower x={80} y={32} r={21} c={c} />
    </>
  );
}

const hidden = {
  pointerEvents: 'none',
  'aria-hidden': true,
  accessibilityElementsHidden: true,
  importantForAccessibility: 'no-hide-descendants',
} as const;

type Corner = 'topRight' | 'bottomRight' | 'bottomLeft';

const CORNERS: Record<Corner, ViewStyle> = {
  topRight: { top: 0, right: 0 },
  bottomRight: { bottom: 0, right: 0, transform: [{ scaleY: -1 }] },
  bottomLeft: { bottom: 0, left: 0, transform: [{ rotate: '180deg' }] },
};

/** First child of a container with `overflow: 'hidden'`: the rest is drawn over it. */
export const DaisyCorner = memo(function DaisyCorner({ corner, size, low }: { corner: Corner; size: number; low?: boolean }) {
  const c = useTheme().botanical;
  if (!c) return null;
  return (
    <View {...hidden} style={[styles.corner, CORNERS[corner]]}>
      <Svg width={size} height={size} viewBox="0 0 120 120">
        <Sprig c={c} low={low} />
      </Svg>
    </View>
  );
});

/** Small illustration above the text of an empty list. */
export function DaisyBouquet({ align = 'center' }: { align?: 'center' | 'flex-start' }) {
  const c = useTheme().botanical;
  if (!c) return null;
  return (
    <View {...hidden} style={{ alignSelf: align, marginLeft: align === 'center' ? 0 : -22 }}>
      <Svg width={144} height={97} viewBox="0 0 160 108">
        <Bouquet c={c} />
      </Svg>
    </View>
  );
}

const styles = StyleSheet.create({ corner: { position: 'absolute' } });
