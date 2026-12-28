import { Platform } from 'react-native';
import * as WebBrowser from 'expo-web-browser';

/**
 * Abre un enlace que primero hay que pedir al servidor. En la web la pestaña se abre antes de
 * esperar la respuesta: después el navegador la bloquea como ventana emergente.
 */
export async function openLink(getUrl: () => Promise<string>): Promise<void> {
  const tab = Platform.OS === 'web' ? globalThis.open('', '_blank') : null;
  try {
    const url = await getUrl();
    if (tab) tab.location.href = url;
    else if (Platform.OS === 'web') globalThis.location.assign(url);
    else await WebBrowser.openBrowserAsync(url);
  } catch (e) {
    tab?.close();
    throw e;
  }
}
