import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, View } from 'react-native';

import { colors, space } from '@/components/theme';
import { Button, Chip, ErrorState, Field, Loading, Muted, SwitchRow } from '@/components/ui';
import { del, get, post, put } from '@/lib/api';
import { WEEKDAYS } from '@/lib/format';
import { confirmAsync, errMsg, notify } from '@/lib/notify';
import type { OwnerService, Promotion } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

/** "25/12/2026" o "2026-12-25" → "2026-12-25". */
function parseDate(v: string): string | null | undefined {
  const t = v.trim();
  if (!t) return null;
  if (DATE_RE.test(t)) return t;
  const m = t.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
  if (!m) return undefined;
  return `${m[3]}-${m[2].padStart(2, '0')}-${m[1].padStart(2, '0')}`;
}

function showDate(d: string | null) {
  if (!d) return '';
  const [y, m, day] = d.split('-');
  return `${day}/${m}/${y}`;
}

export default function PromoEditor() {
  const { salonId, id } = useLocalSearchParams<{ salonId: string; id?: string }>();
  const { data, error, loading, reload } = useRequest(async () => {
    const [services, promos] = await Promise.all([
      get<OwnerService[]>(`/owner/salons/${salonId}/services`),
      id ? get<Promotion[]>(`/owner/salons/${salonId}/promotions`) : Promise.resolve([]),
    ]);
    return { services, promo: promos.find((p) => p.id === id) ?? null };
  }, [salonId, id]);
  if (loading && !data) return <Loading />;
  if (!data || (id && !data.promo)) return <ErrorState message={error ?? 'No encontrada'} onRetry={reload} />;
  return <PromoForm salonId={salonId} promo={data.promo} services={data.services} />;
}

function PromoForm({
  salonId,
  promo,
  services,
}: {
  salonId: string;
  promo: Promotion | null;
  services: OwnerService[];
}) {
  const [form, setForm] = useState({
    title: promo?.title ?? '',
    description: promo?.description ?? '',
    discount: promo?.discount_percent ? String(promo.discount_percent) : '',
    starts: showDate(promo?.starts_on ?? null),
    ends: showDate(promo?.ends_on ?? null),
  });
  const [serviceId, setServiceId] = useState<string | null>(promo?.service_id ?? null);
  const [weekdays, setWeekdays] = useState<number[]>(promo?.weekdays ?? []);
  const [autoApply, setAutoApply] = useState(promo?.auto_apply ?? true);
  const [active, setActive] = useState(promo?.is_active ?? true);
  const [saving, setSaving] = useState(false);
  const set = (k: keyof typeof form) => (v: string) => setForm((f) => ({ ...f, [k]: v }));
  const base = `/owner/salons/${salonId}/promotions`;

  async function save() {
    const discount = form.discount ? Number(form.discount) : null;
    if (discount !== null && (!Number.isInteger(discount) || discount < 1 || discount > 100))
      return notify('Descuento: de 1 a 100 %');
    const starts_on = parseDate(form.starts);
    const ends_on = parseDate(form.ends);
    if (starts_on === undefined || ends_on === undefined) return notify('Fechas en formato DD/MM/AAAA');
    setSaving(true);
    const body = {
      title: form.title.trim(),
      description: form.description.trim() || null,
      discount_percent: discount,
      service_id: serviceId,
      starts_on,
      ends_on,
      weekdays,
      auto_apply: autoApply,
      is_active: active,
    };
    try {
      if (promo) await put(`${base}/${promo.id}`, body);
      else await post(base, body);
      router.back();
    } catch (e) {
      notify('No se pudo guardar', errMsg(e));
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!promo || !(await confirmAsync('Borrar promo', promo.title, 'Borrar'))) return;
    try {
      await del(`${base}/${promo.id}`);
      router.back();
    } catch (e) {
      notify('No se pudo borrar', errMsg(e));
    }
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <Stack.Screen options={{ title: promo ? 'Editar promo' : 'Nueva promo' }} />
      <ScrollView
        style={{ backgroundColor: colors.background }}
        contentContainerStyle={{ padding: space.lg, paddingBottom: 48 }}>
        <Field
          label="Título"
          value={form.title}
          onChangeText={set('title')}
          placeholder="Ej: 20% off en semi"
        />
        <Field
          label="Descuento % (opcional)"
          value={form.discount}
          onChangeText={set('discount')}
          keyboardType="number-pad"
        />
        <Field
          label="Detalle (opcional)"
          value={form.description}
          onChangeText={set('description')}
          multiline
          style={{ minHeight: 70, textAlignVertical: 'top', paddingTop: space.sm }}
        />
        <Muted style={{ fontWeight: '600', marginBottom: space.xs }}>Servicio (opcional)</Muted>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm, marginBottom: space.md }}>
          <Chip label="Todos" selected={!serviceId} onPress={() => setServiceId(null)} />
          {services.map((s) => (
            <Chip
              key={s.id}
              label={s.name}
              selected={serviceId === s.id}
              onPress={() => setServiceId(s.id)}
            />
          ))}
        </View>
        <View style={{ flexDirection: 'row', gap: space.md }}>
          <View style={{ flex: 1 }}>
            <Field label="Desde" value={form.starts} onChangeText={set('starts')} placeholder="DD/MM/AAAA" />
          </View>
          <View style={{ flex: 1 }}>
            <Field label="Hasta" value={form.ends} onChangeText={set('ends')} placeholder="DD/MM/AAAA" />
          </View>
        </View>
        <Muted style={{ fontWeight: '600', marginBottom: space.xs }}>Días del turno (ninguno = todos)</Muted>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm, marginBottom: space.md }}>
          {WEEKDAYS.map((label, d) => (
            <Chip
              key={label}
              label={label}
              selected={weekdays.includes(d)}
              onPress={() =>
                setWeekdays((w) => (w.includes(d) ? w.filter((x) => x !== d) : [...w, d].sort()))
              }
            />
          ))}
        </View>
        {form.discount ? (
          <SwitchRow
            label="Descontar automáticamente"
            hint="En turnos de esas fechas y días. Apagado: solo se anuncia."
            value={autoApply}
            onChange={setAutoApply}
          />
        ) : null}
        <SwitchRow label="Activa" value={active} onChange={setActive} />
        <Button
          title="Guardar"
          style={{ marginTop: space.xl }}
          loading={saving}
          disabled={form.title.trim().length < 2}
          onPress={save}
        />
        {promo ? (
          <Button title="Borrar promo" variant="danger" style={{ marginTop: space.sm }} onPress={remove} />
        ) : null}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
