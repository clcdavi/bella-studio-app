import * as ImagePicker from 'expo-image-picker';
import { Platform } from 'react-native';

import { api } from './api';

/** Abre la galería y sube la imagen elegida. Devuelve la URL o null si se canceló. */
export async function pickAndUpload(salonId: string, aspect?: [number, number]): Promise<string | null> {
  const res = await ImagePicker.launchImageLibraryAsync({
    mediaTypes: ['images'],
    allowsEditing: !!aspect,
    aspect,
    quality: 0.85,
  });
  if (res.canceled || !res.assets?.length) return null;
  const asset = res.assets[0];
  const form = new FormData();
  if (Platform.OS === 'web' && asset.file) {
    form.append('file', asset.file);
  } else {
    // React Native acepta este objeto como archivo en FormData.
    form.append('file', {
      uri: asset.uri,
      name: asset.fileName ?? 'foto.jpg',
      type: asset.mimeType ?? 'image/jpeg',
    } as unknown as Blob);
  }
  const { url } = await api<{ url: string }>('POST', `/owner/salons/${salonId}/uploads`, { form });
  return url;
}
