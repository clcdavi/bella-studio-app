import * as Notifications from 'expo-notifications';
import { router } from 'expo-router';
import { useEffect } from 'react';

/** Al tocar una notificación de turno, abre la pantalla correspondiente. */
export function useNotificationRouting() {
  const response = Notifications.useLastNotificationResponse();
  useEffect(() => {
    const data = response?.notification.request.content.data as { salon_id?: string } | undefined;
    if (!data) return;
    if (data.salon_id) router.push(`/panel/${data.salon_id}/agenda`);
    else router.push('/turnos');
  }, [response]);
}
