/**
 * Design tokens. Minimal, soft surfaces (never pure black/white), generous spacing.
 * Direction colors come from a palette: soft green/red by default, blue/orange as the
 * colour-vision-friendly alternative (Ayarlar). Text-on-surface variants (`upText`, `downText`)
 * are darker/lighter steps of the mark colours so small numbers keep >= 4.5:1 contrast.
 */

/** Dark or light surfaces: what the status bar and the navigation need to know. */
export type ColorMode = 'dark' | 'light';
/**
 * `daisy`: "Toz Pembe · Papatya", a light theme. `cyberpunk`, `midnight` (Midnight Gold) and `nordic` (Nordic Slate) are dark
 * themes with a coloured accent; `amoled` ("Saf Siyah") is pure black for OLED screens. Every theme but `dark` and `light` is only
 * ever chosen by hand.
 */
export type ThemeName = ColorMode | 'daisy' | 'cyberpunk' | 'midnight' | 'nordic' | 'amoled';
export const THEME_NAMES: readonly ThemeName[] = ['dark', 'light', 'daisy', 'cyberpunk', 'midnight', 'nordic', 'amoled'];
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
  /** Second accent: small highlights only (the AI mark, the academy entry), never a price direction. */
  accentAlt: string;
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
  /** Corner radius of cards: smaller in sharp themes. */
  cardRadius: number;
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
    accentAlt: '#AEB5C1',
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
    cardRadius: 20,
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
    accentAlt: '#4B5462',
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
    cardRadius: 20,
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
    accentAlt: '#B87B80',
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
    cardRadius: 20,
  },
  cyberpunk: {
    bg: '#090A14',
    surface: '#10121F',
    surfaceAlt: '#171A2B',
    border: '#2A2F4F',
    text: '#EEF1FF',
    textSecondary: '#AEB4D6',
    textMuted: '#8A92B8',
    inverse: '#090A14',
    grid: '#1A1D30',
    accent: '#00F5D4',
    onAccent: '#090A14',
    accentAlt: '#FF2A85',
    selected: '#242944',
    neutral: '#6E7799',
    warn: '#FFC24B',
    warnText: '#FFD27A',
    success: '#3DDC97',
    onSuccess: '#090A14',
    skeleton: '#20243A',
    shadow: 'rgba(0,245,212,0.22)',
    scrim: 'rgba(3,4,10,0.7)',
    shares: ['#B8FFF4', '#6FF7E3', '#00D8BC', '#00A892', '#00786A'],
    botanical: null,
    cardRadius: 6,
  },
  midnight: {
    bg: '#0B111E',
    surface: '#121A2B',
    surfaceAlt: '#18223A',
    border: '#263250',
    text: '#F4EFE4',
    textSecondary: '#BDB6A6',
    textMuted: '#A09A8C',
    inverse: '#0B111E',
    grid: '#1A2337',
    accent: '#E5B84B',
    onAccent: '#0B111E',
    accentAlt: '#F3DDA0',
    selected: '#243049',
    neutral: '#7A8299',
    warn: '#E8A15B',
    warnText: '#F0B97F',
    success: '#4CC38A',
    onSuccess: '#0B111E',
    skeleton: '#202A42',
    shadow: 'rgba(0,0,0,0.5)',
    scrim: 'rgba(4,7,14,0.66)',
    shares: ['#F6E3B0', '#EBCB7A', '#E5B84B', '#B98F2F', '#8A6A22'],
    botanical: null,
    cardRadius: 18,
  },
  nordic: {
    bg: '#0F172A',
    surface: '#162036',
    surfaceAlt: '#1E293B',
    border: '#2B3A52',
    text: '#F1F5F9',
    textSecondary: '#B4C0D0',
    textMuted: '#97A5BA',
    inverse: '#0F172A',
    grid: '#1B2538',
    accent: '#38BDF8',
    onAccent: '#0F172A',
    accentAlt: '#A5B4FC',
    selected: '#27354D',
    neutral: '#7B889E',
    warn: '#F5B54A',
    warnText: '#F8C97A',
    success: '#34D399',
    onSuccess: '#0F172A',
    skeleton: '#25324A',
    shadow: 'rgba(2,6,23,0.5)',
    scrim: 'rgba(2,6,23,0.66)',
    shares: ['#D3EEFC', '#9ED9F9', '#38BDF8', '#1E8FC6', '#166A93'],
    botanical: null,
    cardRadius: 14,
  },
  amoled: {
    bg: '#000000',
    surface: '#0B0D10',
    surfaceAlt: '#13161B',
    border: '#22262E',
    text: '#F2F4F7',
    textSecondary: '#AEB5C1',
    textMuted: '#8A93A1',
    inverse: '#000000',
    grid: '#171A20',
    accent: '#F2F4F7',
    onAccent: '#000000',
    accentAlt: '#AEB5C1',
    selected: '#20242C',
    neutral: '#6F7887',
    warn: '#E8B04B',
    warnText: '#F0C274',
    success: '#4CC38A',
    onSuccess: '#000000',
    skeleton: '#1A1D23',
    shadow: 'rgba(0,0,0,0.6)',
    scrim: 'rgba(0,0,0,0.72)',
    shares: ['#D5DEED', '#AFBFD9', '#889CC0', '#6880A8', '#50678D'],
    botanical: null,
    cardRadius: 20,
  },
};

const PALETTES: Record<PaletteName, Record<ThemeName, Direction>> = {
  greenRed: {
    dark: { up: '#4CC38A', down: '#EF6B6B', upText: '#62D29C', downText: '#F48C8C' },
    light: { up: '#1E9E5A', down: '#D64545', upText: '#17804A', downText: '#BE3535' },
    daisy: { up: '#1E9E5A', down: '#D64545', upText: '#136B3D', downText: '#B02E2E' }, // text on pink
    cyberpunk: { up: '#3DDC97', down: '#FF5C7A', upText: '#5BE6A8', downText: '#FF8098' },
    midnight: { up: '#4CC38A', down: '#EF6B6B', upText: '#62D29C', downText: '#F48C8C' },
    nordic: { up: '#34D399', down: '#F87171', upText: '#4ADEA8', downText: '#FA9090' },
    amoled: { up: '#4CC38A', down: '#EF6B6B', upText: '#62D29C', downText: '#F48C8C' },
  },
  blueOrange: {
    dark: { up: '#5598E7', down: '#E9784A', upText: '#86B6EF', downText: '#F0956E' },
    light: { up: '#2A78D6', down: '#D9622B', upText: '#1C5CAB', downText: '#A8461A' },
    daisy: { up: '#2A78D6', down: '#D9622B', upText: '#1A56A0', downText: '#9A3F16' },
    cyberpunk: { up: '#5598E7', down: '#F08A4B', upText: '#86B6EF', downText: '#F5A374' },
    midnight: { up: '#5598E7', down: '#E9784A', upText: '#86B6EF', downText: '#F0956E' },
    nordic: { up: '#6AA8F0', down: '#F0884A', upText: '#93C1F4', downText: '#F4A274' },
    amoled: { up: '#5598E7', down: '#E9784A', upText: '#86B6EF', downText: '#F0956E' },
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
    /** Behind the active tab and other selected marks. */
    accentSoft: string;
  };

const DARK_THEMES: ReadonlySet<ThemeName> = new Set(['dark', 'cyberpunk', 'midnight', 'nordic', 'amoled']);

export function alpha(hex: string, a: number): string {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}

export function buildTheme(name: ThemeName, palette: PaletteName): Theme {
  const s = SURFACES[name];
  const d = PALETTES[palette][name];
  const mode: ColorMode = DARK_THEMES.has(name) ? 'dark' : 'light';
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
    accentSoft: alpha(s.accent, mode === 'dark' ? 0.16 : 0.1),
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
