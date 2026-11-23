import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { checkAlerts, enabledChoice, permission, presentTest, requestPermission, resume, setEnabled, supported } from '@/lib/notifications';

import { usePortfolio, usePriceAlerts, useWatchlist } from './hooks';

const STATE_KEY = ['notifications', 'state'] as const;
const ALERTS_KEY = ['notifications', 'alerts'] as const;

export type NotificationState = { choice: boolean | null; permission: 'granted' | 'undetermined' | 'denied' };

/** Permission can change in the system settings, so it is read again whenever the app gets focus. */
export function useNotificationState() {
  return useQuery<NotificationState>({
    queryKey: STATE_KEY,
    queryFn: async () => ({ choice: await enabledChoice(), permission: await permission() }),
    enabled: supported,
    staleTime: 0,
    refetchOnWindowFocus: true,
  });
}

/** Turning on asks for the system permission; returns whether notifications are now on. */
export function useToggleNotifications() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (on: boolean) => {
      if (on && (await requestPermission()) !== 'granted') {
        await setEnabled(false);
        return false;
      }
      await setEnabled(on);
      return on;
    },
    onSettled: async (on) => {
      await qc.invalidateQueries({ queryKey: STATE_KEY });
      if (on) await qc.invalidateQueries({ queryKey: ALERTS_KEY });
    },
  });
}

export function useTestNotification() {
  return useMutation({ mutationFn: presentTest });
}

/**
 * Foreground checks. The system permission is asked once, as soon as the user follows or holds
 * something or sets an alarm (before that a notification could not mean anything).
 */
export function useAlertNotifications() {
  const state = useNotificationState().data;
  const toggle = useToggleNotifications();
  const watched = useWatchlist().data?.items.length ?? 0;
  const held = usePortfolio().data?.positions.length ?? 0;
  const followed = watched + held + (usePriceAlerts().data?.items.length ?? 0);

  const ask = state?.choice === null && followed > 0;
  useQuery({
    queryKey: ['notifications', 'ask'],
    queryFn: () => toggle.mutateAsync(true),
    enabled: ask,
    staleTime: Infinity,
    retry: false,
  });
  useQuery({ queryKey: ['notifications', 'resume'], queryFn: resume, enabled: state?.choice === true, staleTime: Infinity, retry: false });
  useQuery({
    queryKey: ALERTS_KEY,
    queryFn: checkAlerts,
    enabled: state?.choice === true && state.permission === 'granted',
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
    refetchOnWindowFocus: true,
    retry: false,
  });
}
