import AsyncStorage from '@react-native-async-storage/async-storage';
import * as BackgroundTask from 'expo-background-task';
import * as Notifications from 'expo-notifications';
import * as TaskManager from 'expo-task-manager';
import { Platform } from 'react-native';

import { type Alert, fetchClient, type MorningDigest } from '@/api/client';
import { getDeviceId } from '@/api/device';
import { loadServer } from '@/api/server';
import { loadLang, localized, tx } from '@/i18n';

import { codeOf } from './format';
import { RADAR_WORD, triggerText } from './labels';
import { alertValue, conditionText } from './priceAlerts';

/**
 * Local notifications for GET /alerts (radar, negative KAP, own alarms, morning digest). The app asks the server while it is open, and about every
 * 15 minutes in the background (WorkManager decides the exact moment). There is no push server.
 */
export const supported = true;

const TASK = 'finance.alerts';
const ENABLED_KEY = 'finance.notifications.enabled';
const SHOWN_KEY = 'finance.notifications.shown';
const SHOWN_MAX = 300;
const INTERVAL_MINUTES = 15;
/** More than this at once becomes one summary notification. */
const MAX_AT_ONCE = 3;
const NOTE = () => tx('Bilgi amaçlıdır; yatırım danışmanlığı değildir.', 'For information only; not investment advice.');

const CHANNELS = localized({
  tr: {
    radar: 'Radar sinyalleri',
    negative_kap: 'Olumsuz KAP bildirimleri',
    price_alert: 'Fiyat ve RSI alarmları',
    digest: 'Sabah bülteni',
    test: 'Deneme bildirimi',
  },
  en: {
    radar: 'Radar signals',
    negative_kap: 'Negative KAP disclosures',
    price_alert: 'Price and RSI alerts',
    digest: 'Morning brief',
    test: 'Test notification',
  },
});
type Channel = keyof typeof CHANNELS;

export type PermissionState = 'granted' | 'undetermined' | 'denied';

/** How notifications look while the app is open; called once a screen exists. */
export function configureForeground(): void {
  try {
    Notifications.setNotificationHandler({
      handleNotification: async (notification) => {
        // The app's own band announces radar signals: no second banner on top of it.
        const radar = notification.request.content.data?.kind === 'radar';
        return { shouldShowBanner: !radar, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false };
      },
    });
  } catch (error) {
    console.warn('Notification handler unavailable', error);
  }
}

async function setUpChannels(): Promise<void> {
  if (Platform.OS !== 'android') return;
  for (const [id, name] of Object.entries(CHANNELS)) {
    await Notifications.setNotificationChannelAsync(id, {
      name,
      importance: Notifications.AndroidImportance.HIGH,
    });
  }
}

export async function permission(): Promise<PermissionState> {
  const p = await Notifications.getPermissionsAsync();
  return p.granted ? 'granted' : p.canAskAgain ? 'undetermined' : 'denied';
}

/** Android 13+ only shows the system prompt after a channel exists. */
export async function requestPermission(): Promise<PermissionState> {
  await setUpChannels();
  const p = await Notifications.requestPermissionsAsync();
  return p.granted ? 'granted' : p.canAskAgain ? 'undetermined' : 'denied';
}

/** The user's own switch; null until they have chosen. */
export async function enabledChoice(): Promise<boolean | null> {
  const raw = await AsyncStorage.getItem(ENABLED_KEY).catch(() => null);
  return raw === null ? null : raw === '1';
}

export async function setEnabled(on: boolean): Promise<void> {
  await AsyncStorage.setItem(ENABLED_KEY, on ? '1' : '0');
  await syncBackgroundTask(on);
}

/** Not available in Expo Go: there alerts only arrive while the app is open. Never fails the caller. */
async function syncBackgroundTask(on: boolean): Promise<void> {
  try {
    if (!(await TaskManager.isAvailableAsync())) return;
    const status = await BackgroundTask.getStatusAsync();
    if (status !== BackgroundTask.BackgroundTaskStatus.Available) return;
    if (on) await BackgroundTask.registerTaskAsync(TASK, { minimumInterval: INTERVAL_MINUTES });
    else await BackgroundTask.unregisterTaskAsync(TASK);
  } catch (error) {
    console.warn('Background checks unavailable', error);
  }
}

/** Re-registers the task on start (an update or a data wipe can drop it). */
export async function resume(): Promise<boolean> {
  const on = (await enabledChoice()) === true && (await permission()) === 'granted';
  if (on) {
    await setUpChannels();
    await syncBackgroundTask(true);
  }
  return on;
}

async function present(channel: Channel, id: string, title: string, body: string, data: Record<string, string>) {
  await Notifications.scheduleNotificationAsync({
    identifier: id, // the same alert replaces itself instead of appearing twice
    content: { title, body, data },
    trigger: Platform.OS === 'android' ? { channelId: channel } : null,
  });
}

function alertText(a: Alert): [title: string, body: string] | null {
  const code = codeOf(a.symbol);
  switch (a.kind) {
    case 'radar':
      return [`${code}: ${RADAR_WORD[a.direction]}`, `${triggerText(a.triggers, a.direction)}. ${NOTE()}`];
    case 'negative_kap':
      return [
        `${code}: ${tx('Olumsuz KAP bildirimi', 'Negative KAP disclosure')}`,
        `${a.title ?? ''}\n${tx('Yapay zeka değerlendirmesi.', 'AI assessment.')} ${NOTE()}`,
      ];
    case 'price_alert': {
      const own = a.price_alert;
      if (!own) return null;
      const value = own.triggered_value === null ? '' : ` ${tx('Son değer', 'Last value')}: ${alertValue(own, own.triggered_value)}.`;
      return [`${code}: ${tx('Alarm gerçekleşti', 'Alert triggered')}`, `${conditionText(own)}.${value} ${NOTE()}`];
    }
    default:
      return null; // a kind of a newer server
  }
}

async function presentAlert(a: Alert): Promise<void> {
  const text = alertText(a);
  if (text) await present(a.kind, a.id, text[0], text[1], { kind: a.kind, symbol: a.symbol });
}

async function presentDigest(d: MorningDigest): Promise<void> {
  const bullets = d.bullets.map((b) => `• ${b}`).join('\n');
  const origin = d.ai_generated ? `${tx('Yapay zeka özeti.', 'AI summary.')} ` : '';
  await present('digest', d.id, tx('Sabah bülteni', 'Morning brief'), `${bullets}\n${origin}${NOTE()}`, { kind: 'digest' });
}

export async function presentTest(): Promise<void> {
  await setUpChannels();
  await present(
    'test',
    'test',
    tx('Esvex bildirimleri çalışıyor', 'Esvex notifications work'),
    tx(
      'Radar sinyalleri, KAP bildirimleri, alarmlarınız ve sabah bülteni böyle görünecek.',
      'Radar signals, KAP disclosures, your alerts and the morning brief will look like this.',
    ),
    {
    kind: 'test',
  });
}

async function shownIds(): Promise<string[]> {
  try {
    const raw: unknown = JSON.parse((await AsyncStorage.getItem(SHOWN_KEY)) ?? '[]');
    return Array.isArray(raw) ? raw.filter((x) => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

async function check(): Promise<number> {
  if ((await enabledChoice()) !== true || (await permission()) !== 'granted') return 0;
  await loadServer();
  await loadLang(); // a background run starts without the app: texts in the chosen language
  const { data, error } = await fetchClient.GET('/api/v1/alerts', {
    params: { header: { 'X-Device-Id': await getDeviceId() } },
  });
  if (error || !data) throw error ?? new Error('empty response');
  const shown = await shownIds();
  const known = new Set(shown);
  const fresh = data.items.filter((a) => !known.has(a.id));
  const digest = data.digest && !known.has(data.digest.id) ? data.digest : null;
  if (!fresh.length && !digest) return 0;
  if (digest) await presentDigest(digest);
  // Alarms the user has set are never hidden in a summary.
  for (const a of fresh) if (a.kind === 'price_alert') await presentAlert(a);
  const found = fresh.filter((a) => a.kind !== 'price_alert');
  if (found.length <= MAX_AT_ONCE) {
    for (const a of found) await presentAlert(a);
  } else {
    const codes = [...new Set(found.map((a) => codeOf(a.symbol)))].join(', ');
    await present('radar', 'summary', tx(`${found.length} yeni uyarı`, `${found.length} new alerts`), `${codes}. ${NOTE()}`, { kind: 'summary' });
  }
  // After presenting: a failure above is retried, and a repeat only replaces the notification.
  const ids = [...(digest ? [digest.id] : []), ...fresh.map((a) => a.id)];
  await AsyncStorage.setItem(SHOWN_KEY, JSON.stringify([...ids, ...shown].slice(0, SHOWN_MAX)));
  return ids.length;
}

let running: Promise<number> | null = null;

/** Shows what is new and returns how many alerts that were. Concurrent calls share one run. */
export function checkAlerts(): Promise<number> {
  running ??= check().finally(() => {
    running = null;
  });
  return running;
}

/** Must run while the bundle loads (index.ts): a background start has no screens. */
export function defineBackgroundTask(): void {
  TaskManager.defineTask(TASK, async () => {
    try {
      await checkAlerts();
      return BackgroundTask.BackgroundTaskResult.Success;
    } catch {
      return BackgroundTask.BackgroundTaskResult.Failed; // offline or away from the server's network
    }
  });
}
