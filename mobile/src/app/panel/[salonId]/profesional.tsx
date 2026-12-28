import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, TextInput, View } from 'react-native';

import { colors, radius, space } from '@/components/theme';
import {
  Body,
  Button,
  Card,
  Chip,
  ErrorState,
  Field,
  Loading,
  Muted,
  Subtitle,
  SwitchRow,
} from '@/components/ui';
import { get, post, put } from '@/lib/api';
import { errMsg, notify } from '@/lib/notify';
import type { OwnerService, OwnerStaff, ScheduleBlock } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

const DAYS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'];
const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/;

interface DayRow {
  on: boolean;
  start: string;
  end: string;
}

function toRows(schedule: ScheduleBlock[]): DayRow[] {
  return DAYS.map((_, wd) => {
    const b = schedule.find((x) => x.weekday === wd);
    return b
      ? { on: true, start: b.start_time.slice(0, 5), end: b.end_time.slice(0, 5) }
      : { on: false, start: '09:00', end: wd === 5 ? '14:00' : '19:00' };
  });
}

export default function StaffEditor() {
  const { salonId, id } = useLocalSearchParams<{ salonId: string; id?: string }>();
  const { data, error, loading, reload } = useRequest(async () => {
    const [services, staff] = await Promise.all([
      get<OwnerService[]>(`/owner/salons/${salonId}/services`),
      id ? get<OwnerStaff[]>(`/owner/salons/${salonId}/staff`) : Promise.resolve([]),
    ]);
    return { services, member: staff.find((m) => m.id === id) ?? null };
  }, [salonId, id]);
  if (loading && !data) return <Loading />;
  if (!data || (id && !data.member))
    return <ErrorState message={error ?? 'No encontrada'} onRetry={reload} />;
  return <StaffForm salonId={salonId} member={data.member} services={data.services} />;
}

function StaffForm({
  salonId,
  member,
  services,
}: {
  salonId: string;
  member: OwnerStaff | null;
  services: OwnerService[];
}) {
  const [name, setName] = useState(member?.name ?? '');
  const [active, setActive] = useState(member?.is_active ?? true);
  const [externalRef, setExternalRef] = useState(member?.external_ref ?? '');
  // Nueva profesional: hace todos los servicios por defecto.
  const [serviceIds, setServiceIds] = useState<string[]>(member?.service_ids ?? services.map((s) => s.id));
  // Una franja por día (simple). Cortes al mediodía: pendiente para más adelante.
  const [rows, setRows] = useState<DayRow[]>(() =>
    member
      ? toRows(member.schedule)
      : toRows([0, 1, 2, 3, 4].map((wd) => ({ weekday: wd, start_time: '09:00', end_time: '19:00' }))),
  );
  const [saving, setSaving] = useState(false);

  const setRow = (i: number, patch: Partial<DayRow>) =>
    setRows((r) => r.map((row, j) => (j === i ? { ...row, ...patch } : row)));
  const toggleService = (sid: string) =>
    setServiceIds((ids) => (ids.includes(sid) ? ids.filter((x) => x !== sid) : [...ids, sid]));

  async function save() {
    const schedule: ScheduleBlock[] = [];
    for (const [wd, r] of rows.entries()) {
      if (!r.on) continue;
      if (!TIME_RE.test(r.start) || !TIME_RE.test(r.end)) return notify(`${DAYS[wd]}: usá formato HH:MM`);
      if (r.end <= r.start) return notify(`${DAYS[wd]}: la salida debe ser después de la entrada`);
      schedule.push({ weekday: wd, start_time: r.start, end_time: r.end });
    }
    setSaving(true);
    const body = {
      name: name.trim(),
      is_active: active,
      service_ids: serviceIds,
      schedule,
      external_ref: externalRef.trim() || null,
    };
    try {
      if (member) await put(`/owner/salons/${salonId}/staff/${member.id}`, body);
      else await post(`/owner/salons/${salonId}/staff`, body);
      router.back();
    } catch (e) {
      notify('No se pudo guardar', errMsg(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <Stack.Screen options={{ title: member ? member.name : 'Nueva profesional' }} />
      <ScrollView contentContainerStyle={{ padding: space.lg, paddingBottom: 48 }}>
        <Field
          label="Nombre"
          value={name}
          onChangeText={setName}
          placeholder="Ej: Ana"
          editable={!member?.from_gestion}
        />
        {member?.from_gestion ? <Muted>Se cambia en Gestión.</Muted> : null}
        <SwitchRow
          label="Activa"
          hint="Si la desactivás, no recibe turnos nuevos."
          value={active}
          onChange={setActive}
        />
        <Field
          label="ID en Bella Studio Gestión (opcional)"
          value={externalRef}
          onChangeText={setExternalRef}
          placeholder="Solo si usás Gestión"
          autoCapitalize="none"
        />

        <Subtitle style={{ marginTop: space.lg, marginBottom: space.sm }}>Servicios que hace</Subtitle>
        {services.length ? (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
            {services.map((s) => (
              <Chip
                key={s.id}
                label={s.name}
                selected={serviceIds.includes(s.id)}
                onPress={() => toggleService(s.id)}
              />
            ))}
          </View>
        ) : (
          <Muted>Primero cargá servicios.</Muted>
        )}

        <Subtitle style={{ marginTop: space.lg, marginBottom: space.sm }}>Horarios</Subtitle>
        <Card style={{ paddingVertical: space.xs }}>
          {rows.map((r, i) => (
            <View key={DAYS[i]} style={[st.dayRow, i > 0 && st.border]}>
              <View style={{ flex: 1 }}>
                <SwitchRow label={DAYS[i]} value={r.on} onChange={(on) => setRow(i, { on })} />
              </View>
              {r.on ? (
                <View style={st.times}>
                  <TimeInput value={r.start} onChange={(start) => setRow(i, { start })} />
                  <Body style={{ color: colors.textMuted }}>a</Body>
                  <TimeInput value={r.end} onChange={(end) => setRow(i, { end })} />
                </View>
              ) : null}
            </View>
          ))}
        </Card>

        <Button
          title="Guardar"
          style={{ marginTop: space.xl }}
          loading={saving}
          disabled={name.trim().length < 2}
          onPress={save}
        />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

function TimeInput({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <TextInput
      value={value}
      onChangeText={(t) => {
        const digits = t.replace(/\D/g, '').slice(0, 4);
        onChange(digits.length > 2 ? `${digits.slice(0, 2)}:${digits.slice(2)}` : digits);
      }}
      keyboardType="number-pad"
      maxLength={5}
      style={[st.time, !TIME_RE.test(value) && { borderColor: colors.danger }]}
    />
  );
}

const st = StyleSheet.create({
  dayRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  border: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border },
  times: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  time: {
    width: 64,
    height: 38,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.sm,
    textAlign: 'center',
    fontSize: 15,
    color: colors.text,
  },
});
