import AsyncStorage from '@react-native-async-storage/async-storage';
import * as BackgroundTask from 'expo-background-task';
import * as Notifications from 'expo-notifications';
import * as TaskManager from 'expo-task-manager';
import { Platform } from 'react-native';

import { type Alert, fetchClient } from '@/api/client';
import { getDeviceId } from '@/api/device';
import { loadServer } from '@/api/server';

import { codeOf } from './format';
import { RADAR_WORD, triggerText } from './labels';

/**
 * Local notifications for GET /alerts. The app asks the server while it is open, and about every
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
const NOTE = 'Bilgi amaçlıdır; yatırım danışmanlığı değildir.';

const CHANNELS = { radar: 'Radar sinyalleri', negative_kap: 'Olumsuz KAP bildirimleri', test: 'Deneme bildirimi' } as const;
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

function presentAlert(a: Alert) {
  const code = codeOf(a.symbol);
  return a.kind === 'radar'
    ? present('radar', a.id, `${code}: ${RADAR_WORD[a.direction]}`, `${triggerText(a.triggers, a.direction)}. ${NOTE}`, {
        kind: 'radar',
        symbol: a.symbol,
      })
    : present('negative_kap', a.id, `${code}: Olumsuz KAP bildirimi`, `${a.title ?? ''}\nYapay zeka değerlendirmesi. ${NOTE}`, {
        kind: 'negative_kap',
        symbol: a.symbol,
      });
}

export async function presentTest(): Promise<void> {
  await setUpChannels();
  await present('test', 'test', 'Bildirimler çalışıyor', 'Yeni radar sinyali ve olumsuz KAP bildirimleri böyle görünecek.', {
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
  const { data, error } = await fetchClient.GET('/api/v1/alerts', {
    params: { header: { 'X-Device-Id': await getDeviceId() } },
  });
  if (error || !data) throw error ?? new Error('empty response');
  const shown = await shownIds();
  const known = new Set(shown);
  const fresh = data.items.filter((a) => !known.has(a.id));
  if (!fresh.length) return 0;
  if (fresh.length <= MAX_AT_ONCE) {
    for (const a of fresh) await presentAlert(a);
  } else {
    const codes = [...new Set(fresh.map((a) => codeOf(a.symbol)))].join(', ');
    await present('radar', 'summary', `${fresh.length} yeni uyarı`, `${codes}. ${NOTE}`, { kind: 'summary' });
  }
  // After presenting: a failure above is retried, and a repeat only replaces the notification.
  await AsyncStorage.setItem(SHOWN_KEY, JSON.stringify([...fresh.map((a) => a.id), ...shown].slice(0, SHOWN_MAX)));
  return fresh.length;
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
