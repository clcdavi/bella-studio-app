import { Ionicons } from '@expo/vector-icons';
import { Image } from 'expo-image';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { colors, radius, space } from '@/components/theme';
import { Button, Chip, ErrorState, Field, Loading, Muted, Subtitle, SwitchRow } from '@/components/ui';
import { api, del, get, patch, post } from '@/lib/api';
import { errMsg, notify } from '@/lib/notify';
import type { OwnerService, Photo } from '@/lib/types';
import { pickAndUpload } from '@/lib/upload';
import { useRequest } from '@/lib/use-request';

const CATEGORIES = ['uñas', 'pestañas', 'cejas', 'pelo', 'depilación', 'masajes', 'maquillaje', 'facial'];

export default function ServiceEditor() {
  const { salonId, id } = useLocalSearchParams<{ salonId: string; id?: string }>();
  const { data, error, loading, reload } = useRequest(
    () =>
      id
        ? get<OwnerService[]>(`/owner/salons/${salonId}/services`).then(
            (l) => l.find((s) => s.id === id) ?? null,
          )
        : Promise.resolve(null),
    [salonId, id],
  );
  if (id && loading) return <Loading />;
  if (id && !data) return <ErrorState message={error ?? 'Servicio no encontrado'} onRetry={reload} />;
  return <ServiceForm salonId={salonId} service={data} />;
}

function ServiceForm({ salonId, service }: { salonId: string; service: OwnerService | null }) {
  const [form, setForm] = useState({
    name: service?.name ?? '',
    description: service?.description ?? '',
    category: service?.category ?? '',
    duration: String(service?.duration_minutes ?? 60),
    price: service ? String(Math.round(service.price_cents / 100)) : '',
    deposit: service?.deposit_percent === null || !service ? '' : String(service.deposit_percent),
    is_active: service?.is_active ?? true,
  });
  const [photos, setPhotos] = useState<Photo[]>(service?.photos ?? []);
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState(false);
  const set = (k: keyof typeof form) => (v: string | boolean) => setForm((f) => ({ ...f, [k]: v }));
  const base = `/owner/salons/${salonId}/services`;
  const locked = !!service?.from_gestion;

  async function save() {
    const duration = Number(form.duration);
    const price = Number(form.price.replace(/\./g, '').replace(',', '.'));
    const deposit = form.deposit === '' ? null : Number(form.deposit);
    if (!Number.isInteger(duration) || duration <= 0) return notify('Duración en minutos inválida');
    if (!Number.isFinite(price) || price < 0) return notify('Precio inválido');
    if (deposit !== null && (!Number.isInteger(deposit) || deposit < 0 || deposit > 100))
      return notify('Seña: de 0 a 100 %');
    setSaving(true);
    const own = {
      name: form.name.trim(),
      duration_minutes: duration,
      price_cents: Math.round(price * 100),
    };
    const body = {
      ...(locked ? {} : own),
      description: form.description.trim() || null,
      category: form.category || null,
      deposit_percent: deposit,
      is_active: form.is_active,
    };
    try {
      if (service) await patch(`${base}/${service.id}`, body);
      else {
        const created = await post<OwnerService>(base, body);
        router.replace(`/panel/${salonId}/servicio?id=${created.id}`);
        return;
      }
      router.back();
    } catch (e) {
      notify('No se pudo guardar', errMsg(e));
    } finally {
      setSaving(false);
    }
  }

  async function addPhoto() {
    if (!service) return;
    setUploading(true);
    try {
      const url = await pickAndUpload(salonId, [1, 1]);
      if (url) {
        const photo = await api<Photo>('POST', `${base}/${service.id}/photos`, {
          body: { url, position: photos.length },
        });
        setPhotos((p) => [...p, photo]);
      }
    } catch (e) {
      notify('No se pudo subir', errMsg(e));
    } finally {
      setUploading(false);
    }
  }

  async function removePhoto(photo: Photo) {
    if (!service) return;
    try {
      await del(`${base}/${service.id}/photos/${photo.id}`);
      setPhotos((p) => p.filter((x) => x.id !== photo.id));
    } catch (e) {
      notify('No se pudo borrar', errMsg(e));
    }
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <Stack.Screen options={{ title: service ? 'Editar servicio' : 'Nuevo servicio' }} />
      <ScrollView contentContainerStyle={{ padding: space.lg, paddingBottom: 48 }}>
        <Field
          label="Nombre"
          value={form.name}
          onChangeText={set('name')}
          placeholder="Ej: Esmaltado semipermanente"
          editable={!locked}
        />
        <Muted style={{ marginBottom: space.xs, fontWeight: '600' }}>Categoría</Muted>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm, marginBottom: space.md }}>
          {CATEGORIES.map((c) => (
            <Chip
              key={c}
              label={c}
              selected={form.category === c}
              onPress={() => set('category')(form.category === c ? '' : c)}
            />
          ))}
        </View>
        <View style={{ flexDirection: 'row', gap: space.md }}>
          <View style={{ flex: 1 }}>
            <Field
              label="Precio ($)"
              value={form.price}
              onChangeText={set('price')}
              keyboardType="decimal-pad"
              placeholder="15000"
              editable={!locked}
            />
          </View>
          <View style={{ flex: 1 }}>
            <Field
              label="Duración (min)"
              value={form.duration}
              onChangeText={set('duration')}
              keyboardType="number-pad"
              editable={!locked}
            />
          </View>
        </View>
        {locked ? (
          <Muted style={{ marginBottom: space.md }}>Nombre, precio y duración se cambian en Gestión.</Muted>
        ) : null}
        <Field
          label="Seña % (vacío = la del salón)"
          value={form.deposit}
          onChangeText={set('deposit')}
          keyboardType="number-pad"
        />
        <Field
          label="Descripción"
          value={form.description}
          onChangeText={set('description')}
          multiline
          style={{ minHeight: 80, textAlignVertical: 'top', paddingTop: space.sm }}
        />
        <SwitchRow
          label="Activo"
          hint="Pausalo para ocultarlo sin borrarlo."
          value={form.is_active}
          onChange={set('is_active')}
        />

        <Subtitle style={{ marginTop: space.lg, marginBottom: space.sm }}>Fotos</Subtitle>
        {service ? (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
            {photos.map((p) => (
              <View key={p.id} style={s.photo}>
                <Image source={p.url} style={StyleSheet.absoluteFill} contentFit="cover" />
                <Pressable style={s.remove} onPress={() => removePhoto(p)} accessibilityLabel="Borrar foto">
                  <Ionicons name="close" size={16} color="#fff" />
                </Pressable>
              </View>
            ))}
            {photos.length < 10 ? (
              <Pressable style={[s.photo, s.add]} onPress={addPhoto} disabled={uploading}>
                <Ionicons
                  name={uploading ? 'hourglass-outline' : 'camera-outline'}
                  size={26}
                  color={colors.primary}
                />
              </Pressable>
            ) : null}
          </View>
        ) : (
          <Muted>Guardá el servicio para cargar fotos.</Muted>
        )}

        <Button
          title="Guardar"
          style={{ marginTop: space.xl }}
          loading={saving}
          disabled={form.name.trim().length < 2 || !form.price}
          onPress={save}
        />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const s = StyleSheet.create({
  photo: {
    width: 96,
    height: 96,
    borderRadius: radius.md,
    overflow: 'hidden',
    backgroundColor: colors.primarySoft,
  },
  add: {
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1,
    borderStyle: 'dashed',
    borderColor: colors.primary,
  },
  remove: {
    position: 'absolute',
    top: 4,
    right: 4,
    width: 24,
    height: 24,
    borderRadius: 12,
    backgroundColor: 'rgba(0,0,0,0.55)',
    alignItems: 'center',
    justifyContent: 'center',
  },
});
