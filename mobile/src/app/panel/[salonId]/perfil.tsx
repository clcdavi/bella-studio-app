import { Image } from 'expo-image';
import * as Location from 'expo-location';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { colors, radius, space } from '@/components/theme';
import { Body, Button, ErrorState, Field, Loading, Muted, Subtitle } from '@/components/ui';
import { get, patch } from '@/lib/api';
import { errMsg, notify } from '@/lib/notify';
import type { OwnerSalon } from '@/lib/types';
import { pickAndUpload } from '@/lib/upload';
import { useRequest } from '@/lib/use-request';

type Form = Record<
  | 'name'
  | 'description'
  | 'whatsapp'
  | 'phone'
  | 'email'
  | 'instagram'
  | 'address'
  | 'city'
  | 'default_deposit_percent'
  | 'cancellation_hours',
  string
>;

function toForm(s: OwnerSalon): Form {
  return {
    name: s.name,
    description: s.description ?? '',
    whatsapp: s.whatsapp ?? '',
    phone: s.phone ?? '',
    email: s.email ?? '',
    instagram: s.instagram ?? '',
    address: s.address ?? '',
    city: s.city ?? '',
    default_deposit_percent: String(s.default_deposit_percent),
    cancellation_hours: String(s.cancellation_hours),
  };
}

export default function Profile() {
  const { salonId } = useLocalSearchParams<{ salonId: string }>();
  const { data, error, loading, reload } = useRequest(
    () => get<OwnerSalon>(`/owner/salons/${salonId}`),
    [salonId],
  );
  if (loading && !data) return <Loading />;
  if (!data) return <ErrorState message={error ?? 'Error'} onRetry={reload} />;
  return <ProfileForm salon={data} />;
}

function ProfileForm({ salon }: { salon: OwnerSalon }) {
  const [form, setForm] = useState<Form>(() => toForm(salon));
  const [coords, setCoords] = useState({ latitude: salon.latitude, longitude: salon.longitude });
  const [images, setImages] = useState({ logo_url: salon.logo_url, cover_url: salon.cover_url });
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState<string | null>(null);
  const set = (k: keyof Form) => (v: string) => setForm((f) => ({ ...f, [k]: v }));

  async function upload(kind: 'logo_url' | 'cover_url') {
    setUploading(kind);
    try {
      const url = await pickAndUpload(salon.id, kind === 'logo_url' ? [1, 1] : [16, 9]);
      if (url) setImages((i) => ({ ...i, [kind]: url }));
    } catch (e) {
      notify('No se pudo subir', errMsg(e));
    } finally {
      setUploading(null);
    }
  }

  async function useMyLocation() {
    const { status } = await Location.requestForegroundPermissionsAsync();
    if (status !== 'granted') return notify('Permiso de ubicación denegado');
    const pos = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.High });
    setCoords({ latitude: pos.coords.latitude, longitude: pos.coords.longitude });
  }

  async function save() {
    const deposit = Number(form.default_deposit_percent || 0);
    const cancel = Number(form.cancellation_hours || 0);
    if (!Number.isInteger(deposit) || deposit < 0 || deposit > 100)
      return notify('Seña: un número de 0 a 100');
    if (!Number.isInteger(cancel) || cancel < 0 || cancel > 168)
      return notify('Cancelación: de 0 a 168 horas');
    setSaving(true);
    try {
      const empty = (v: string) => v.trim() || null;
      await patch(`/owner/salons/${salon.id}`, {
        name: form.name.trim(),
        description: empty(form.description),
        whatsapp: empty(form.whatsapp),
        phone: empty(form.phone),
        email: empty(form.email),
        instagram: empty(form.instagram.replace(/^@/, '')),
        address: empty(form.address),
        city: empty(form.city),
        default_deposit_percent: deposit,
        cancellation_hours: cancel,
        ...coords,
        ...images,
      });
      router.back();
    } catch (e) {
      notify('No se pudo guardar', errMsg(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <Stack.Screen options={{ title: 'Perfil y contacto' }} />
      <ScrollView
        style={{ backgroundColor: colors.background }}
        contentContainerStyle={{ padding: space.lg, paddingBottom: 48 }}>
        <Subtitle style={{ marginBottom: space.sm }}>Imágenes</Subtitle>
        <Pressable onPress={() => upload('cover_url')} style={s.cover}>
          {images.cover_url ? (
            <Image source={images.cover_url} style={StyleSheet.absoluteFill} contentFit="cover" />
          ) : (
            <Muted>{uploading === 'cover_url' ? 'Subiendo…' : 'Tocá para subir portada'}</Muted>
          )}
        </Pressable>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, marginVertical: space.md }}>
          <Pressable onPress={() => upload('logo_url')} style={s.logo}>
            {images.logo_url ? (
              <Image source={images.logo_url} style={StyleSheet.absoluteFill} contentFit="cover" />
            ) : (
              <Muted>{uploading === 'logo_url' ? '…' : 'Logo'}</Muted>
            )}
          </Pressable>
          <Muted style={{ flex: 1 }}>Portada 16:9 y logo cuadrado. JPG o PNG.</Muted>
        </View>

        <Subtitle style={{ marginVertical: space.sm }}>Datos</Subtitle>
        <Field label="Nombre" value={form.name} onChangeText={set('name')} />
        <Field
          label="Descripción"
          value={form.description}
          onChangeText={set('description')}
          multiline
          style={{ minHeight: 80, textAlignVertical: 'top', paddingTop: space.sm }}
        />

        <Subtitle style={{ marginVertical: space.sm }}>Contacto</Subtitle>
        <Field
          label="WhatsApp"
          value={form.whatsapp}
          onChangeText={set('whatsapp')}
          keyboardType="phone-pad"
          placeholder="11 5555-5555"
        />
        <Field label="Teléfono" value={form.phone} onChangeText={set('phone')} keyboardType="phone-pad" />
        <Field
          label="Email"
          value={form.email}
          onChangeText={set('email')}
          keyboardType="email-address"
          autoCapitalize="none"
        />
        <Field
          label="Instagram"
          value={form.instagram}
          onChangeText={set('instagram')}
          autoCapitalize="none"
          placeholder="@tusalon"
        />

        <Subtitle style={{ marginVertical: space.sm }}>Ubicación</Subtitle>
        <Field label="Dirección" value={form.address} onChangeText={set('address')} placeholder="Calle 123" />
        <Field label="Localidad" value={form.city} onChangeText={set('city')} />
        <Body style={{ marginBottom: space.sm }}>
          {coords.latitude !== null
            ? 'Ubicación cargada para "Cerca mío".'
            : 'Sin ubicación: no vas a aparecer en "Cerca mío".'}
        </Body>
        <Button title="Usar mi ubicación actual" variant="secondary" icon="locate" onPress={useMyLocation} />
        <Muted style={{ marginTop: space.xs, marginBottom: space.md }}>Hacelo estando en el salón.</Muted>

        <Subtitle style={{ marginVertical: space.sm }}>Reservas</Subtitle>
        <Field
          label="Seña por defecto (% del precio, 0 = sin seña)"
          value={form.default_deposit_percent}
          onChangeText={set('default_deposit_percent')}
          keyboardType="number-pad"
        />
        <Field
          label="Cancelación sin cargo hasta (horas antes)"
          value={form.cancellation_hours}
          onChangeText={set('cancellation_hours')}
          keyboardType="number-pad"
        />

        <Button title="Guardar" loading={saving} disabled={form.name.trim().length < 2} onPress={save} />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const s = StyleSheet.create({
  cover: {
    height: 160,
    borderRadius: radius.lg,
    backgroundColor: colors.primarySoft,
    alignItems: 'center',
    justifyContent: 'center',
    overflow: 'hidden',
  },
  logo: {
    width: 80,
    height: 80,
    borderRadius: 40,
    backgroundColor: colors.primarySoft,
    alignItems: 'center',
    justifyContent: 'center',
    overflow: 'hidden',
  },
});
