import Constants from 'expo-constants';
import * as Device from 'expo-device';
import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';

import { api } from './api';
import { getItem, setItem } from './storage';

const PUSH_KEY = 'bella.push';

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
  }),
});

/**
 * Pide permiso y registra el token de Expo Push en el backend.
 * No hace nada en web, emuladores o sin projectId de EAS (requiere `eas init`).
 */
export async function registerForPush(): Promise<void> {
  if (Platform.OS === 'web' || !Device.isDevice) return;
  const projectId =
    Constants.expoConfig?.extra?.eas?.projectId ??
    (Constants as { easConfig?: { projectId?: string } }).easConfig?.projectId;
  if (!projectId) return;
  try {
    if (Platform.OS === 'android') {
      await Notifications.setNotificationChannelAsync('default', {
        name: 'Turnos',
        // eslint-disable-next-line import/namespace -- exportado vía `export *`
        importance: Notifications.AndroidImportance.HIGH,
      });
    }
    let { status } = await Notifications.getPermissionsAsync();
    if (status !== 'granted') status = (await Notifications.requestPermissionsAsync()).status;
    if (status !== 'granted') return;
    const { data: token } = await Notifications.getExpoPushTokenAsync({ projectId });
    await api('POST', '/auth/push-tokens', { body: { token, platform: Platform.OS } });
    await setItem(PUSH_KEY, token);
  } catch {
    // Las notificaciones son opcionales: nunca bloquean el uso de la app.
  }
}

/** Deja de recibir avisos de esta cuenta en el dispositivo. Llamar con la sesión todavía activa. */
export async function unregisterPush(): Promise<void> {
  try {
    const token = await getItem(PUSH_KEY);
    if (!token) return;
    await api('DELETE', '/auth/push-tokens', { body: { token } });
    await setItem(PUSH_KEY, null);
  } catch {
    // Sin conexión: cerrar sesión no puede quedar bloqueado por esto.
  }
}
