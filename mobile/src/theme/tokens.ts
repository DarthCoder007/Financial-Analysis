/**
 * Design tokens. Minimal, soft surfaces (never pure black/white), generous spacing.
 * Direction colors come from a palette: soft green/red by default, blue/orange as the
 * colour-vision-friendly alternative (Ayarlar). Text-on-surface variants (`upText`, `downText`)
 * are darker/lighter steps of the mark colours so small numbers keep >= 4.5:1 contrast.
 */

export type ColorMode = 'dark' | 'light';
export type ThemePreference = 'system' | ColorMode;
export type PaletteName = 'greenRed' | 'blueOrange';

type Surface = {
  bg: string;
  surface: string;
  surfaceAlt: string;
  border: string;
  text: string;
  textSecondary: string;
  textMuted: string;
  inverse: string;
  grid: string;
  neutral: string;
  warn: string;
  warnText: string;
  skeleton: string;
  shadow: string;
  /** Parts of a whole, largest first: one hue, so that no part looks good or bad. */
  shares: readonly string[];
};

type Direction = { up: string; down: string; upText: string; downText: string };

const SURFACES: Record<ColorMode, Surface> = {
  dark: {
    bg: '#0F1115',
    surface: '#171A21',
    surfaceAlt: '#1E222A',
    border: '#262B34',
    text: '#F2F4F7',
    textSecondary: '#AEB5C1',
    textMuted: '#858E9C',
    inverse: '#0F1115',
    grid: '#232831',
    neutral: '#6F7887',
    warn: '#E8B04B',
    warnText: '#F0C274',
    skeleton: '#2C323D',
    shadow: 'rgba(0,0,0,0.4)',
    shares: ['#D5DEED', '#AFBFD9', '#889CC0', '#6880A8', '#50678D'],
  },
  light: {
    bg: '#F6F7F9',
    surface: '#FFFFFF',
    surfaceAlt: '#F0F2F5',
    border: '#E4E7EC',
    text: '#101318',
    textSecondary: '#4B5462',
    textMuted: '#646C79',
    inverse: '#FFFFFF',
    grid: '#ECEEF2',
    neutral: '#98A0AC',
    warn: '#A86F00',
    warnText: '#855800',
    skeleton: '#E4E7EC',
    shadow: 'rgba(16,19,24,0.16)',
    shares: ['#1B355C', '#3A5785', '#5C7BAB', '#7D99C4', '#9BB1D4'],
  },
};

const PALETTES: Record<PaletteName, Record<ColorMode, Direction>> = {
  greenRed: {
    dark: { up: '#4CC38A', down: '#EF6B6B', upText: '#62D29C', downText: '#F48C8C' },
    light: { up: '#1E9E5A', down: '#D64545', upText: '#17804A', downText: '#BE3535' },
  },
  blueOrange: {
    dark: { up: '#5598E7', down: '#E9784A', upText: '#86B6EF', downText: '#F0956E' },
    light: { up: '#2A78D6', down: '#D9622B', upText: '#1C5CAB', downText: '#A8461A' },
  },
};

export type Theme = Surface &
  Direction & {
    mode: ColorMode;
    palette: PaletteName;
    upSoft: string;
    downSoft: string;
    neutralSoft: string;
    warnSoft: string;
  };

function alpha(hex: string, a: number): string {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}

export function buildTheme(mode: ColorMode, palette: PaletteName): Theme {
  const s = SURFACES[mode];
  const d = PALETTES[palette][mode];
  const soft = mode === 'dark' ? 0.16 : 0.1;
  return {
    ...s,
    ...d,
    mode,
    palette,
    upSoft: alpha(d.up, soft),
    downSoft: alpha(d.down, soft),
    warnSoft: alpha(s.warn, mode === 'dark' ? 0.14 : 0.1),
    neutralSoft: alpha(s.neutral, mode === 'dark' ? 0.2 : 0.14),
  };
}

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 20, xxl: 24, xxxl: 32 } as const;
export const radius = { sm: 8, md: 12, lg: 16, xl: 20, pill: 999 } as const;
export const type = {
  largeTitle: { fontSize: 30, lineHeight: 36, fontWeight: '700' as const, letterSpacing: -0.4 },
  title: { fontSize: 20, lineHeight: 26, fontWeight: '700' as const, letterSpacing: -0.2 },
  price: { fontSize: 36, lineHeight: 42, fontWeight: '700' as const, letterSpacing: -0.6 },
  headline: { fontSize: 16, lineHeight: 22, fontWeight: '600' as const },
  body: { fontSize: 15, lineHeight: 22, fontWeight: '400' as const },
  callout: { fontSize: 14, lineHeight: 20, fontWeight: '500' as const },
  footnote: { fontSize: 13, lineHeight: 18, fontWeight: '400' as const },
  caption: { fontSize: 12, lineHeight: 16, fontWeight: '500' as const },
};
