import * as Notifications from 'expo-notifications';
import { router } from 'expo-router';
import { useEffect } from 'react';

import { useAlertNotifications } from '@/api/notifications';
import { configureForeground } from '@/lib/notifications';

const SYMBOL = /^[A-Z]{2,10}:[A-Z0-9.]{1,16}$/;

/** Shows new alerts while the app runs and opens the right screen when a notification is tapped. */
export function NotificationsHost() {
  useAlertNotifications();
  const response = Notifications.useLastNotificationResponse();

  useEffect(configureForeground, []);

  useEffect(() => {
    if (!response) return;
    Notifications.clearLastNotificationResponse(); // a reload must not open it again
    const data = response.notification.request.content.data;
    if (typeof data?.symbol === 'string' && SYMBOL.test(data.symbol)) {
      router.push({ pathname: '/asset/[symbol]', params: { symbol: data.symbol } });
    } else if (data?.kind === 'digest') {
      router.push('/digest');
    } else if (data?.kind === 'summary') {
      router.navigate('/radar');
    }
  }, [response]);

  return null;
}
