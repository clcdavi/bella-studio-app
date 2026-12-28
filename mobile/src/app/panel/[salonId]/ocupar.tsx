import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, View } from 'react-native';

import { space } from '@/components/theme';
import { Button, Chip, ErrorState, Field, Loading, Muted, SwitchRow } from '@/components/ui';
import { get, post } from '@/lib/api';
import { isoDateInTz, parseDate, showDate } from '@/lib/format';
import { errMsg, notify } from '@/lib/notify';
import type { OwnerStaff } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

const TIME_RE = /^([01]?\d|2[0-3]):[0-5]\d$/;
const DAY_MS = 86_400_000;

/** Fecha y hora del salón (Argentina: UTC-3 fijo). NaN si la fecha no existe. */
function at(date: string, time = '00:00') {
  return new Date(`${date}T${time.padStart(5, '0')}:00-03:00`);
}

function typeTime(v: string) {
  const digits = v.replace(/\D/g, '').slice(0, 4);
  return digits.length > 2 ? `${digits.slice(0, 2)}:${digits.slice(2)}` : digits;
}

export default function BlockScreen() {
  const { salonId, day } = useLocalSearchParams<{ salonId: string; day?: string }>();
  const { data, error, loading, reload } = useRequest(
    () => get<OwnerStaff[]>(`/owner/salons/${salonId}/staff`),
    [salonId],
  );
  const [initial] = useState(() => showDate(day ?? isoDateInTz(new Date())));
  const [staffId, setStaffId] = useState<string | null>(null);
  const [allDay, setAllDay] = useState(false);
  const [form, setForm] = useState({ from: initial, to: initial, start: '', end: '', note: '' });
  const [saving, setSaving] = useState(false);
  const set = (k: keyof typeof form) => (v: string) => setForm((f) => ({ ...f, [k]: v }));

  if (loading && !data) return <Loading />;
  if (!data) return <ErrorState message={error ?? 'Error'} onRetry={reload} />;
  const staff = data.filter((m) => m.is_active);

  async function save() {
    const from = parseDate(form.from);
    const to = allDay ? parseDate(form.to) : from;
    if (!from || !to) return notify('Fechas en formato DD/MM/AAAA');
    if (!allDay && (!TIME_RE.test(form.start) || !TIME_RE.test(form.end)))
      return notify('Horarios en formato HH:MM');
    const starts = allDay ? at(from) : at(from, form.start);
    const ends = allDay ? new Date(at(to).getTime() + DAY_MS) : at(from, form.end);
    if (Number.isNaN(starts.getTime()) || Number.isNaN(ends.getTime())) return notify('Fecha inválida');
    if (ends <= starts) return notify('El fin debe ser después del inicio');
    setSaving(true);
    try {
      await post(`/owner/salons/${salonId}/blocks`, {
        staff_id: staffId,
        starts_at: starts.toISOString(),
        ends_at: ends.toISOString(),
        note: form.note.trim() || null,
      });
      router.back();
    } catch (e) {
      notify('No se pudo ocupar', errMsg(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <Stack.Screen options={{ title: 'Ocupar horario' }} />
      <ScrollView contentContainerStyle={{ padding: space.lg, paddingBottom: 48 }}>
        <Muted style={{ marginBottom: space.lg }}>
          Para turnos por teléfono, feriados o vacaciones. Las clientas no van a poder reservar ahí.
        </Muted>
        <Muted style={{ fontWeight: '600', marginBottom: space.xs }}>¿Quién?</Muted>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm, marginBottom: space.md }}>
          <Chip label="Todo el salón" selected={!staffId} onPress={() => setStaffId(null)} />
          {staff.map((m) => (
            <Chip key={m.id} label={m.name} selected={staffId === m.id} onPress={() => setStaffId(m.id)} />
          ))}
        </View>
        <SwitchRow label="Todo el día" hint="Feriados y vacaciones." value={allDay} onChange={setAllDay} />
        <View style={{ flexDirection: 'row', gap: space.md }}>
          <View style={{ flex: 1 }}>
            <Field
              label={allDay ? 'Desde' : 'Fecha'}
              value={form.from}
              onChangeText={set('from')}
              placeholder="DD/MM/AAAA"
            />
          </View>
          {allDay ? (
            <View style={{ flex: 1 }}>
              <Field
                label="Hasta (incluido)"
                value={form.to}
                onChangeText={set('to')}
                placeholder="DD/MM/AAAA"
              />
            </View>
          ) : null}
        </View>
        {allDay ? null : (
          <View style={{ flexDirection: 'row', gap: space.md }}>
            {(['start', 'end'] as const).map((k) => (
              <View key={k} style={{ flex: 1 }}>
                <Field
                  label={k === 'start' ? 'Empieza' : 'Termina'}
                  value={form[k]}
                  onChangeText={(v) => set(k)(typeTime(v))}
                  keyboardType="number-pad"
                  placeholder={k === 'start' ? '10:00' : '11:00'}
                />
              </View>
            ))}
          </View>
        )}
        <Field
          label="Detalle (opcional)"
          value={form.note}
          onChangeText={set('note')}
          placeholder="Ej: Laura, semipermanente"
          maxLength={200}
        />
        <Button title="Guardar" style={{ marginTop: space.md }} loading={saving} onPress={save} />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
