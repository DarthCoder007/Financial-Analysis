import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, type ReactNode, useContext, useEffect, useMemo, useState } from 'react';
import { useColorScheme } from 'react-native';

import { buildTheme, type PaletteName, THEME_NAMES, type Theme, type ThemePreference } from './tokens';

const STORAGE_KEY = 'finance.settings.v1';

export type ChartPreference = 'line' | 'candle';
/** Currency of the combined portfolio balance. */
export type BalanceCurrency = 'TRY' | 'USD';
type Settings = { theme: ThemePreference; palette: PaletteName; chart: ChartPreference; balance: BalanceCurrency };
const DEFAULTS: Settings = { theme: 'dark', palette: 'greenRed', chart: 'line', balance: 'TRY' };

type SettingsContextValue = Settings & {
  ready: boolean;
  setTheme: (theme: ThemePreference) => void;
  setPalette: (palette: PaletteName) => void;
  setChart: (chart: ChartPreference) => void;
  setBalance: (balance: BalanceCurrency) => void;
};

const SettingsContext = createContext<SettingsContextValue | null>(null);

function isSettings(value: unknown): value is Partial<Settings> {
  return typeof value === 'object' && value !== null;
}

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<Settings>(DEFAULTS);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    AsyncStorage.getItem(STORAGE_KEY)
      .then((raw) => {
        if (!raw) return;
        const parsed: unknown = JSON.parse(raw);
        if (!isSettings(parsed)) return;
        setSettings({
          theme: ['system', ...THEME_NAMES].includes(String(parsed.theme))
            ? (parsed.theme as ThemePreference)
            : DEFAULTS.theme,
          palette: parsed.palette === 'blueOrange' ? 'blueOrange' : 'greenRed',
          chart: parsed.chart === 'candle' ? 'candle' : DEFAULTS.chart,
          balance: parsed.balance === 'USD' ? 'USD' : DEFAULTS.balance,
        });
      })
      .catch(() => undefined) // corrupted or unavailable storage -> defaults
      .finally(() => setReady(true));
  }, []);

  const value = useMemo<SettingsContextValue>(() => {
    const update = (patch: Partial<Settings>) =>
      setSettings((prev) => {
        const next = { ...prev, ...patch };
        AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(next)).catch(() => undefined);
        return next;
      });
    return {
      ...settings,
      ready,
      setTheme: (theme) => update({ theme }),
      setPalette: (palette) => update({ palette }),
      setChart: (chart) => update({ chart }),
      setBalance: (balance) => update({ balance }),
    };
  }, [settings, ready]);

  return <SettingsContext.Provider value={value}>{children}</SettingsContext.Provider>;
}

export function useSettings(): SettingsContextValue {
  const ctx = useContext(SettingsContext);
  if (!ctx) throw new Error('useSettings must be used inside <SettingsProvider>');
  return ctx;
}

export function useTheme(): Theme {
  const { theme, palette } = useSettings();
  const system = useColorScheme();
  const name = theme === 'system' ? (system === 'light' ? 'light' : 'dark') : theme;
  return useMemo(() => buildTheme(name, palette), [name, palette]);
}
