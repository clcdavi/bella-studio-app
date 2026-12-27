import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Alert, Platform, ScrollView, StyleSheet, View } from 'react-native';

import { colors, space } from '@/components/theme';
import { WeekCalendar } from '@/components/week-calendar';
import {
  Body,
  Button,
  Card,
  Chip,
  EmptyState,
  ErrorState,
  Field,
  Loading,
  Muted,
  Subtitle,
} from '@/components/ui';
import { get, post } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { formatDateLong, formatDuration, formatMoney, formatTime } from '@/lib/format';
import type { Booking, DayAvailability, PublicSalon, Slot } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

const DAYS_AHEAD = 28;

const PERIODS = [
  { label: 'Mañana', from: 0, to: 12 },
  { label: 'Tarde', from: 12, to: 19 },
  { label: 'Noche', from: 19, to: 24 },
];

function notify(title: string, msg: string) {
  if (Platform.OS === 'web') globalThis.alert?.(`${title}\n\n${msg}`);
  else Alert.alert(title, msg);
}

export default function BookScreen() {
  const { slug, serviceId } = useLocalSearchParams<{ slug: string; serviceId: string }>();
  const { user } = useAuth();
  const [picked, setPicked] = useState<string | null>(null);
  const [week, setWeek] = useState(0);
  const [staffId, setStaffId] = useState<string | null>(null);
  const [slot, setSlot] = useState<Slot | null>(null);
  const [notes, setNotes] = useState('');
  const [saving, setSaving] = useState(false);

  const salonReq = useRequest(() => get<PublicSalon>(`/salons/${slug}`), [slug]);
  const salon = salonReq.data;
  const service = salon?.services.find((x) => x.id === serviceId);

  const availReq = useRequest(
    () =>
      get<DayAvailability[]>(`/salons/${slug}/services/${serviceId}/availability`, {
        days: DAYS_AHEAD,
        staff_id: staffId ?? undefined,
      }),
    [slug, serviceId, staffId],
  );
  const days = (availReq.data ?? []).map((d) => ({ iso: d.date, free: d.free_slots }));
  // Día elegido, o el primero con lugar.
  const day =
    (picked && days.find((d) => d.iso === picked && d.free > 0)?.iso) ??
    days.find((d) => d.free > 0)?.iso ??
    null;

  // El precio puede cambiar según el día por las promos.
  const price = availReq.data?.find((d) => d.date === day) ?? service;

  const slotsReq = useRequest(
    () =>
      day
        ? get<Slot[]>(`/salons/${slug}/services/${serviceId}/slots`, {
            date: day,
            staff_id: staffId ?? undefined,
          })
        : Promise.resolve([]),
    [slug, serviceId, day, staffId],
  );

  if (salonReq.loading && !salon) return <Loading />;
  if (!salon || !service)
    return <ErrorState message={salonReq.error ?? 'Servicio no encontrado'} onRetry={salonReq.reload} />;

  // Un mismo horario puede estar libre con varias profesionales: mostramos uno por hora.
  const uniqueSlots = staffId
    ? (slotsReq.data ?? [])
    : Object.values(
        (slotsReq.data ?? []).reduce<Record<string, Slot>>((acc, sl) => {
          acc[sl.starts_at] ??= sl;
          return acc;
        }, {}),
      );

  async function confirm() {
    if (!slot) return;
    if (!user) {
      router.push('/login');
      return;
    }
    setSaving(true);
    try {
      const booking = await post<Booking>(`/salons/${slug}/bookings`, {
        service_id: serviceId,
        starts_at: slot.starts_at,
        staff_id: staffId ?? undefined,
        client_notes: notes.trim() || undefined,
      });
      const when = `${formatDateLong(booking.starts_at, salon!.timezone)} a las ${formatTime(booking.starts_at, salon!.timezone)}`;
      if (booking.status === 'pending_deposit') {
        const deposit = formatMoney(booking.deposit_cents);
        const until = booking.hold_expires_at
          ? ` antes del ${formatDateLong(booking.hold_expires_at, salon!.timezone).toLowerCase()} a las ${formatTime(booking.hold_expires_at, salon!.timezone)}`
          : '';
        notify(
          'Turno reservado',
          booking.deposit_online
            ? `${when}.\nPagá la seña de ${deposit} desde Mis turnos${until} para confirmarlo.`
            : `${when}.\nCoordiná la seña de ${deposit} con el salón${until} para confirmarlo.`,
        );
      } else {
        notify('¡Turno confirmado!', when);
      }
      router.dismissAll();
      router.push('/turnos');
    } catch (e) {
      notify('No se pudo reservar', e instanceof Error ? e.message : 'Probá con otro horario');
      setSlot(null);
      void slotsReq.reload();
    } finally {
      setSaving(false);
    }
  }

  return (
    <View style={{ flex: 1, backgroundColor: colors.background }}>
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: 120 }}>
        <Card style={{ gap: 2 }}>
          <Muted>{salon.name}</Muted>
          <Subtitle>{service.name}</Subtitle>
          <Muted>
            {formatDuration(service.duration_minutes)} · {formatMoney(price?.price_cents)}
            {price?.list_price_cents ? ` (antes ${formatMoney(price.list_price_cents)})` : ''}
            {price?.deposit_cents ? ` · Seña ${formatMoney(price.deposit_cents)}` : ''}
          </Muted>
        </Card>

        {salon.staff.length > 1 ? (
          <View style={{ gap: space.sm }}>
            <Body style={{ fontWeight: '600' }}>Profesional</Body>
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={{ gap: space.sm }}>
              <Chip
                label="Cualquiera"
                selected={!staffId}
                onPress={() => (setStaffId(null), setSlot(null))}
              />
              {salon.staff.map((m) => (
                <Chip
                  key={m.id}
                  label={m.name}
                  selected={staffId === m.id}
                  onPress={() => (setStaffId(m.id), setSlot(null))}
                />
              ))}
            </ScrollView>
          </View>
        ) : null}

        {availReq.loading && !availReq.data ? (
          <Loading />
        ) : availReq.error ? (
          <ErrorState message={availReq.error} onRetry={availReq.reload} />
        ) : !day ? (
          <EmptyState
            icon="moon-outline"
            title="Sin turnos libres"
            text="No hay horarios en las próximas 4 semanas."
          />
        ) : (
          <>
            <WeekCalendar
              days={days}
              week={week}
              onWeekChange={setWeek}
              selected={day}
              onSelect={(iso) => (setPicked(iso), setSlot(null))}
            />
            {slotsReq.loading ? (
              <Loading />
            ) : slotsReq.error ? (
              <ErrorState message={slotsReq.error} onRetry={slotsReq.reload} />
            ) : (
              PERIODS.map((p) => {
                const items = uniqueSlots.filter((sl) => {
                  const h = Number(formatTime(sl.starts_at, salon.timezone).slice(0, 2));
                  return h >= p.from && h < p.to;
                });
                if (!items.length) return null;
                return (
                  <View key={p.label} style={{ gap: space.sm }}>
                    <Muted style={{ fontWeight: '600', textTransform: 'uppercase', letterSpacing: 0.6 }}>
                      {p.label}
                    </Muted>
                    <View style={s.grid}>
                      {items.map((sl) => (
                        <Chip
                          key={`${sl.staff_id}-${sl.starts_at}`}
                          label={formatTime(sl.starts_at, salon.timezone)}
                          selected={slot?.starts_at === sl.starts_at}
                          onPress={() => setSlot(sl)}
                          style={s.slot}
                        />
                      ))}
                    </View>
                  </View>
                );
              })
            )}
          </>
        )}

        {slot ? (
          <Field
            label="Nota para el salón (opcional)"
            value={notes}
            onChangeText={setNotes}
            placeholder="Ej: diseño que quiero, alergias…"
            multiline
            maxLength={500}
          />
        ) : null}
      </ScrollView>

      <View style={s.footer}>
        <Button
          title={
            slot
              ? `${user ? 'Confirmar' : 'Ingresá para confirmar'} · ${formatTime(slot.starts_at, salon.timezone)}`
              : 'Elegí un horario'
          }
          disabled={!slot}
          loading={saving}
          onPress={confirm}
        />
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  slot: { width: '22.5%', minWidth: 0 },
  footer: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    padding: space.lg,
    paddingBottom: space.xl,
    backgroundColor: colors.surface,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
  },
});
