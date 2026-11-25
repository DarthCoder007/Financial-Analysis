/**
 * Design tokens. Minimal, soft surfaces (never pure black/white), generous spacing.
 * Direction colors come from a palette: soft green/red by default, blue/orange as the
 * colour-vision-friendly alternative (Ayarlar). Text-on-surface variants (`upText`, `downText`)
 * are darker/lighter steps of the mark colours so small numbers keep >= 4.5:1 contrast.
 */

/** Dark or light surfaces: what the status bar and the navigation need to know. */
export type ColorMode = 'dark' | 'light';
/** `daisy`: "Toz Pembe · Papatya", a light theme that is only ever chosen by hand. */
export type ThemeName = ColorMode | 'daisy';
export type ThemePreference = 'system' | ThemeName;
export type PaletteName = 'greenRed' | 'blueOrange';

/** Daisies behind the content (components/Botanical.tsx). */
export type Botanical = { petal: string; line: string; center: string; leaf: string };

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
  /** Buttons, selected chips, active tab and indicator lines; `onAccent` is text on it. */
  accent: string;
  onAccent: string;
  /** Selected segment of a segmented control. */
  selected: string;
  neutral: string;
  warn: string;
  warnText: string;
  /** Something is done or valid (never a price direction); `onSuccess` is a mark on it. */
  success: string;
  onSuccess: string;
  skeleton: string;
  shadow: string;
  /** Behind the drawer. */
  scrim: string;
  /** Parts of a whole, largest first: one hue, so that no part looks good or bad. */
  shares: readonly string[];
  botanical: Botanical | null;
};

type Direction = { up: string; down: string; upText: string; downText: string };

const SURFACES: Record<ThemeName, Surface> = {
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
    accent: '#F2F4F7',
    onAccent: '#0F1115',
    selected: '#2C323D',
    neutral: '#6F7887',
    warn: '#E8B04B',
    warnText: '#F0C274',
    success: '#4CC38A',
    onSuccess: '#0F1115',
    skeleton: '#2C323D',
    shadow: 'rgba(0,0,0,0.4)',
    scrim: 'rgba(0,0,0,0.6)',
    shares: ['#D5DEED', '#AFBFD9', '#889CC0', '#6880A8', '#50678D'],
    botanical: null,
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
    accent: '#101318',
    onAccent: '#FFFFFF',
    selected: '#FFFFFF',
    neutral: '#98A0AC',
    warn: '#A86F00',
    warnText: '#855800',
    success: '#17804A',
    onSuccess: '#FFFFFF',
    skeleton: '#E4E7EC',
    shadow: 'rgba(16,19,24,0.16)',
    scrim: 'rgba(16,19,24,0.45)',
    shares: ['#1B355C', '#3A5785', '#5C7BAB', '#7D99C4', '#9BB1D4'],
    botanical: null,
  },
  daisy: {
    bg: '#FFF7F8',
    surface: '#FFF0F2',
    surfaceAlt: '#FCE4E8',
    border: '#E6C3C7',
    text: '#3A2226',
    textSecondary: '#674449',
    textMuted: '#82525A',
    inverse: '#FFFFFF',
    grid: '#F3DADE',
    accent: '#9E6267',
    onAccent: '#FFFFFF',
    selected: '#FFFFFF',
    neutral: '#A07579',
    warn: '#A86F00',
    warnText: '#775000',
    success: '#136B3D',
    onSuccess: '#FFFFFF',
    skeleton: '#F6D8DD',
    shadow: 'rgba(158,98,103,0.2)',
    scrim: 'rgba(58,34,38,0.45)',
    shares: ['#5C2F35', '#804C52', '#9E6267', '#B87B80', '#CF9BA0'],
    botanical: {
      petal: 'rgba(255,255,255,0.85)',
      line: 'rgba(184,123,128,0.24)',
      center: 'rgba(226,178,92,0.42)',
      leaf: 'rgba(150,170,132,0.24)',
    },
  },
};

const PALETTES: Record<PaletteName, Record<ThemeName, Direction>> = {
  greenRed: {
    dark: { up: '#4CC38A', down: '#EF6B6B', upText: '#62D29C', downText: '#F48C8C' },
    light: { up: '#1E9E5A', down: '#D64545', upText: '#17804A', downText: '#BE3535' },
    daisy: { up: '#1E9E5A', down: '#D64545', upText: '#136B3D', downText: '#B02E2E' }, // text on pink
  },
  blueOrange: {
    dark: { up: '#5598E7', down: '#E9784A', upText: '#86B6EF', downText: '#F0956E' },
    light: { up: '#2A78D6', down: '#D9622B', upText: '#1C5CAB', downText: '#A8461A' },
    daisy: { up: '#2A78D6', down: '#D9622B', upText: '#1A56A0', downText: '#9A3F16' },
  },
};

export type Theme = Surface &
  Direction & {
    name: ThemeName;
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

export function buildTheme(name: ThemeName, palette: PaletteName): Theme {
  const s = SURFACES[name];
  const d = PALETTES[palette][name];
  const mode: ColorMode = name === 'dark' ? 'dark' : 'light';
  const soft = mode === 'dark' ? 0.16 : 0.1;
  return {
    ...s,
    ...d,
    name,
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
