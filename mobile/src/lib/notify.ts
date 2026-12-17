import { Alert, Platform } from 'react-native';

export function notify(title: string, msg?: string) {
  if (Platform.OS === 'web') globalThis.alert?.(msg ? `${title}\n\n${msg}` : title);
  else Alert.alert(title, msg);
}

export function confirmAsync(title: string, msg: string, ok = 'Sí'): Promise<boolean> {
  if (Platform.OS === 'web') return Promise.resolve(globalThis.confirm?.(`${title}\n\n${msg}`) ?? false);
  return new Promise((resolve) =>
    Alert.alert(title, msg, [
      { text: 'No', style: 'cancel', onPress: () => resolve(false) },
      { text: ok, style: 'destructive', onPress: () => resolve(true) },
    ]),
  );
}

export function errMsg(e: unknown) {
  return e instanceof Error ? e.message : 'Error inesperado';
}
