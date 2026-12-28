import { Ionicons } from '@expo/vector-icons';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Alert, Platform, Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Avatar } from '@/components/photo';
import { Text } from '@/components/text';
import { colors, MAX_WIDTH, radius, space } from '@/components/theme';
import { WeekCalendar } from '@/components/week-calendar';
import { Body, Button, Card, Chip, EmptyState, ErrorState, Field, Loading, Muted } from '@/components/ui';
import { get, post } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { formatDateLong, formatDuration, formatMoney, formatTime } from '@/lib/format';
import type { Booking, DayAvailability, PublicSalon, Slot } from '@/lib/types';
import { openLink } from '@/lib/open-link';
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
  const insets = useSafeAreaInsets();
  const [picked, setPicked] = useState<string | null>(null);
  const [week, setWeek] = useState(0);
  const [staffId, setStaffId] = useState<string | null>(null);
  const [slot, setSlot] = useState<Slot | null>(null);
  const [notes, setNotes] = useState('');
  const [payKind, setPayKind] = useState<'deposit' | 'total'>('deposit');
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

  const payNow = salon.online_payment && !!price?.requires_deposit;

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
    const reserve = () =>
      post<Booking>(`/salons/${slug}/bookings`, {
        service_id: serviceId,
        starts_at: slot.starts_at,
        staff_id: staffId ?? undefined,
        client_notes: notes.trim() || undefined,
      });
    if (payNow) {
      await reserveAndPay(reserve);
      return;
    }
    try {
      const booking = await reserve();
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

  /** Reserva y abre Mercado Pago. Si el pago no se abre, el turno queda guardado en Mis turnos. */
  async function reserveAndPay(reserve: () => Promise<Booking>) {
    let booking: Booking | null = null;
    try {
      await openLink(async () => {
        booking = await reserve();
        const body = { kind: payKind };
        return (await post<{ checkout_url: string }>(`/me/bookings/${booking.id}/pay`, body)).checkout_url;
      });
    } catch (e) {
      const msg = e instanceof Error ? e.message : 'Probá de nuevo';
      if (!booking) {
        notify('No se pudo reservar', msg);
        setSlot(null);
        void slotsReq.reload();
        return;
      }
      notify('Turno reservado, falta el pago', `${msg}\nPagalo desde Mis turnos para confirmarlo.`);
    } finally {
      setSaving(false);
    }
    router.dismissAll();
    router.push('/turnos');
  }

  return (
    <View style={{ flex: 1 }}>
      <ScrollView contentContainerStyle={s.page}>
        <Card style={s.summary}>
          <View style={{ flex: 1, gap: 2 }}>
            <Muted>{salon.name}</Muted>
            <Body style={{ fontWeight: '600', fontSize: 16 }}>{service.name}</Body>
            <Muted>
              {formatDuration(service.duration_minutes)}
              {price?.deposit_cents ? ` · Seña ${formatMoney(price.deposit_cents)}` : ''}
            </Muted>
          </View>
          <View style={{ alignItems: 'flex-end' }}>
            <Text style={s.price}>{formatMoney(price?.price_cents)}</Text>
            {price?.list_price_cents ? (
              <Muted style={{ textDecorationLine: 'line-through' }}>
                {formatMoney(price.list_price_cents)}
              </Muted>
            ) : null}
          </View>
        </Card>

        {price?.requires_deposit && !price.deposit_cents ? (
          <Card style={s.section}>
            <Body>Este turno pide seña para confirmarse.</Body>
            <Muted>El salón no publica precios. Consultale el monto o miralo al reservar.</Muted>
          </Card>
        ) : null}

        {salon.staff.length > 1 ? (
          <Card style={s.section}>
            <Text style={s.label}>Profesional</Text>
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={{ gap: space.sm, flexGrow: 1 }}>
              <StaffOption
                name="Cualquiera"
                selected={!staffId}
                onPress={() => (setStaffId(null), setSlot(null))}
              />
              {salon.staff.map((m) => (
                <StaffOption
                  key={m.id}
                  name={m.name}
                  photo={m.photo_url}
                  selected={staffId === m.id}
                  onPress={() => (setStaffId(m.id), setSlot(null))}
                />
              ))}
            </ScrollView>
          </Card>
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
          <Card style={s.section}>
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
                    <Text style={s.label}>{p.label}</Text>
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
          </Card>
        )}

        {slot && payNow ? (
          <Card style={s.section}>
            <Text style={s.label}>Pagás ahora</Text>
            <View style={{ flexDirection: 'row', gap: space.sm }}>
              <Chip
                label="Seña"
                sublabel={price?.deposit_cents ? formatMoney(price.deposit_cents) : undefined}
                selected={payKind === 'deposit'}
                onPress={() => setPayKind('deposit')}
                style={{ flex: 1 }}
              />
              <Chip
                label="Total"
                sublabel={price?.price_cents ? formatMoney(price.price_cents) : undefined}
                selected={payKind === 'total'}
                onPress={() => setPayKind('total')}
                style={{ flex: 1 }}
              />
            </View>
            <Muted>
              Con cualquiera confirmás el turno. Si pagás la seña, el resto lo podés pagar después desde Mis
              turnos o en el salón.
            </Muted>
          </Card>
        ) : null}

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

      <View style={[s.footer, { paddingBottom: Math.max(insets.bottom, space.lg) }]}>
        <View style={s.footerInner}>
          <Button
            title={
              slot
                ? `${!user ? 'Ingresá para confirmar' : payNow ? 'Reservar y pagar' : 'Confirmar'} · ${formatTime(slot.starts_at, salon.timezone)}`
                : 'Elegí un horario'
            }
            disabled={!slot}
            loading={saving}
            onPress={confirm}
          />
        </View>
      </View>
    </View>
  );
}

function StaffOption({
  name,
  photo,
  selected,
  onPress,
}: {
  name: string;
  photo?: string | null;
  selected: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected }}
      style={[s.staff, selected && { backgroundColor: colors.blush }]}>
      {photo === undefined ? (
        <View style={s.anyone}>
          <Ionicons name="people-outline" size={20} color={colors.text} />
        </View>
      ) : (
        <Avatar uri={photo} name={name} />
      )}
      <Text numberOfLines={1} style={s.staffName}>
        {name}
      </Text>
    </Pressable>
  );
}

const s = StyleSheet.create({
  page: {
    width: '100%',
    maxWidth: MAX_WIDTH,
    alignSelf: 'center',
    padding: space.lg,
    paddingTop: space.sm,
    paddingBottom: 130,
    gap: space.md,
  },
  summary: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  price: { fontSize: 21, fontWeight: '400', letterSpacing: -0.5, color: colors.text },
  section: { padding: space.md, gap: space.md },
  label: { fontSize: 13, fontWeight: '500', color: colors.textMuted },
  staff: {
    flexGrow: 1,
    minWidth: 92,
    alignItems: 'center',
    gap: 6,
    paddingVertical: space.md,
    paddingHorizontal: space.sm,
    borderRadius: radius.md,
    backgroundColor: colors.primarySoft,
  },
  staffName: { fontSize: 13, fontWeight: '600', color: colors.text },
  anyone: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
  },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  slot: { width: '22.5%', minWidth: 0, paddingHorizontal: 0 },
  footer: { position: 'absolute', left: 0, right: 0, bottom: 0, paddingHorizontal: space.lg },
  footerInner: {
    width: '100%',
    maxWidth: MAX_WIDTH - space.lg * 2,
    alignSelf: 'center',
    borderRadius: radius.pill,
    backgroundColor: colors.background,
  },
});
