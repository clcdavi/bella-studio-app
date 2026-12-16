import { router, useLocalSearchParams } from 'expo-router';
import { useMemo, useState } from 'react';
import { Alert, FlatList, Platform, ScrollView, StyleSheet, View } from 'react-native';

import { colors, space } from '@/components/theme';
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
import { formatDateLong, formatDuration, formatMoney, formatTime, nextDays } from '@/lib/format';
import type { Booking, PublicSalon, Slot } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

const DAYS_AHEAD = 21;

function notify(title: string, msg: string) {
  if (Platform.OS === 'web') globalThis.alert?.(`${title}\n\n${msg}`);
  else Alert.alert(title, msg);
}

export default function BookScreen() {
  const { slug, serviceId } = useLocalSearchParams<{ slug: string; serviceId: string }>();
  const { user } = useAuth();
  const days = useMemo(() => nextDays(DAYS_AHEAD), []);
  const [day, setDay] = useState(days[0].iso);
  const [staffId, setStaffId] = useState<string | null>(null);
  const [slot, setSlot] = useState<Slot | null>(null);
  const [notes, setNotes] = useState('');
  const [saving, setSaving] = useState(false);

  const salonReq = useRequest(() => get<PublicSalon>(`/salons/${slug}`), [slug]);
  const salon = salonReq.data;
  const service = salon?.services.find((x) => x.id === serviceId);

  const slotsReq = useRequest(
    () =>
      get<Slot[]>(`/salons/${slug}/services/${serviceId}/slots`, {
        date: day,
        staff_id: staffId ?? undefined,
      }),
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
        notify(
          'Turno reservado',
          `${when}.\nPara confirmarlo aboná la seña de ${formatMoney(booking.deposit_cents)} dentro de los próximos 15 minutos. El salón te va a indicar cómo.`,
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
            {formatDuration(service.duration_minutes)} · {formatMoney(service.price_cents)}
            {service.deposit_cents ? ` · Seña ${formatMoney(service.deposit_cents)}` : ''}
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

        <View style={{ gap: space.sm }}>
          <Body style={{ fontWeight: '600' }}>Día</Body>
          <FlatList
            horizontal
            data={days}
            keyExtractor={(d) => d.iso}
            showsHorizontalScrollIndicator={false}
            contentContainerStyle={{ gap: space.sm }}
            renderItem={({ item }) => (
              <Chip
                label={item.day}
                sublabel={item.weekday}
                selected={item.iso === day}
                onPress={() => (setDay(item.iso), setSlot(null))}
              />
            )}
          />
        </View>

        <View style={{ gap: space.sm }}>
          <Body style={{ fontWeight: '600' }}>Horario</Body>
          {slotsReq.loading ? (
            <Loading />
          ) : slotsReq.error ? (
            <ErrorState message={slotsReq.error} onRetry={slotsReq.reload} />
          ) : uniqueSlots.length === 0 ? (
            <EmptyState icon="moon-outline" title="Sin horarios libres" text="Probá otro día." />
          ) : (
            <View style={s.grid}>
              {uniqueSlots.map((sl) => (
                <Chip
                  key={`${sl.staff_id}-${sl.starts_at}`}
                  label={formatTime(sl.starts_at, salon.timezone)}
                  selected={slot?.starts_at === sl.starts_at}
                  onPress={() => setSlot(sl)}
                  style={s.slot}
                />
              ))}
            </View>
          )}
        </View>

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
