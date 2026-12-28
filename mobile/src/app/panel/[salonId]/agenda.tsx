import { Ionicons } from '@expo/vector-icons';
import { router, Stack, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback, useState } from 'react';
import { FlatList, Linking, Pressable, RefreshControl, StyleSheet, View } from 'react-native';

import { Text } from '@/components/text';
import { colors, radius, space } from '@/components/theme';
import { Badge, Body, Button, Card, EmptyState, ErrorState, Loading, Muted } from '@/components/ui';
import { del, get, patch } from '@/lib/api';
import {
  formatDateLong,
  formatMoney,
  formatTime,
  isoDateInTz,
  SALON_TZ,
  STATUS_LABEL,
  whatsappUrl,
} from '@/lib/format';
import { confirmAsync, errMsg, notify } from '@/lib/notify';
import type { BookingDetail, BookingStatus, OwnerBlock } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

const DAY_MS = 86_400_000;

/** Límites del día en la zona del salón (Argentina no tiene horario de verano: UTC-3 fijo). */
function dayRange(iso: string) {
  return { from: `${iso}T00:00:00-03:00`, to: `${iso}T23:59:59-03:00` };
}

const TONE: Record<BookingStatus, 'success' | 'warning' | 'danger' | 'neutral'> = {
  confirmed: 'success',
  pending_deposit: 'warning',
  cancelled: 'danger',
  completed: 'neutral',
  no_show: 'danger',
};

export default function Agenda() {
  const { salonId } = useLocalSearchParams<{ salonId: string }>();
  const [today] = useState(() => Date.now());
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const day = isoDateInTz(new Date(today + offset * DAY_MS), SALON_TZ);
  const { data, error, loading, reload, setData } = useRequest(
    () => get<BookingDetail[]>(`/owner/salons/${salonId}/bookings`, dayRange(day)),
    [salonId, day],
  );
  const blocksReq = useRequest(
    () => get<OwnerBlock[]>(`/owner/salons/${salonId}/blocks`, dayRange(day)),
    [salonId, day],
  );
  const reloadBlocks = blocksReq.reload;
  useFocusEffect(
    useCallback(() => {
      reload();
      reloadBlocks();
    }, [reload, reloadBlocks]),
  );
  const blocks = blocksReq.loading ? [] : (blocksReq.data ?? []);

  async function freeBlock(b: OwnerBlock) {
    if (!(await confirmAsync('Liberar horario', b.note ?? 'Vuelve a estar disponible', 'Liberar'))) return;
    try {
      await del(`/owner/salons/${salonId}/blocks/${b.id}`);
    } catch (e) {
      notify('No se pudo liberar', errMsg(e));
    }
    reloadBlocks();
  }

  async function setStatus(b: BookingDetail, status: BookingStatus, ask?: string) {
    if (ask && !(await confirmAsync(ask, `${b.client_name ?? 'Cliente'} · ${b.service_name}`))) return;
    setBusy(b.id);
    try {
      const updated = await patch<BookingDetail>(`/owner/salons/${salonId}/bookings/${b.id}`, { status });
      setData((data ?? []).map((x) => (x.id === b.id ? { ...x, ...updated } : x)));
      if (status === 'cancelled' || status === 'confirmed') reload(); // trae los pagos al día
    } catch (e) {
      notify('No se pudo actualizar', errMsg(e));
    } finally {
      setBusy(null);
    }
  }

  const active = (data ?? []).filter((b) => b.status !== 'cancelled');
  const total = active.reduce((sum, b) => sum + b.price_cents, 0);

  return (
    <View style={{ flex: 1 }}>
      <Stack.Screen options={{ title: 'Agenda' }} />
      <View style={s.nav}>
        <Pressable onPress={() => setOffset(offset - 1)} style={s.arrow} accessibilityLabel="Día anterior">
          <Ionicons name="chevron-back" size={18} color={colors.text} />
        </Pressable>
        <Pressable onPress={() => setOffset(0)} style={{ alignItems: 'center', flex: 1 }}>
          <Text style={s.day}>{offset === 0 ? 'Hoy' : formatDateLong(`${day}T12:00:00-03:00`)}</Text>
          <Muted>
            {active.length} turno{active.length === 1 ? '' : 's'} · {formatMoney(total)}
          </Muted>
        </Pressable>
        <Pressable onPress={() => setOffset(offset + 1)} style={s.arrow} accessibilityLabel="Día siguiente">
          <Ionicons name="chevron-forward" size={18} color={colors.text} />
        </Pressable>
      </View>
      {error && !data ? (
        <ErrorState message={error} onRetry={reload} />
      ) : (
        <FlatList
          contentContainerStyle={{ padding: space.lg, gap: space.md, flexGrow: 1 }}
          data={data ?? []}
          keyExtractor={(b) => b.id}
          refreshControl={
            <RefreshControl
              refreshing={loading && !!data}
              onRefresh={() => {
                reload();
                reloadBlocks();
              }}
            />
          }
          ListHeaderComponent={
            <View style={{ gap: space.md }}>
              <Button
                title="Ocupar horario"
                icon="add"
                variant="secondary"
                onPress={() => router.push(`/panel/${salonId}/ocupar?day=${day}`)}
              />
              {blocksReq.error ? (
                <Muted style={{ color: colors.danger }}>No se cargaron los horarios ocupados.</Muted>
              ) : null}
              {blocks.map((b) => (
                <BlockCard key={b.id} block={b} day={day} onFree={() => freeBlock(b)} />
              ))}
            </View>
          }
          ListEmptyComponent={
            loading ? (
              <Loading />
            ) : blocks.length ? undefined : (
              <EmptyState icon="cafe-outline" title="Sin turnos este día" />
            )
          }
          renderItem={({ item: b }) => (
            <Card style={{ gap: space.xs, opacity: b.status === 'cancelled' ? 0.5 : 1 }}>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                <Text style={s.time}>
                  {formatTime(b.starts_at, b.salon_timezone)}–{formatTime(b.ends_at, b.salon_timezone)}
                </Text>
                <Badge label={STATUS_LABEL[b.status]} tone={TONE[b.status]} />
              </View>
              <Body style={{ fontWeight: '600' }}>{b.client_name ?? 'Cliente'}</Body>
              <Muted>
                {b.service_name} · {b.staff_name} · {formatMoney(b.price_cents)}
              </Muted>
              {b.status === 'pending_deposit' ? (
                <Muted style={{ color: colors.warning }}>
                  Seña {formatMoney(b.deposit_cents)} sin confirmar
                </Muted>
              ) : null}
              {b.status !== 'pending_deposit' && b.status !== 'cancelled' ? (
                <PaymentLine booking={b} />
              ) : null}
              {b.payment_status === 'refund_needed' ? (
                <Muted style={{ color: colors.danger }}>
                  Turno cancelado con un pago hecho. Devolvelo desde Mercado Pago.
                </Muted>
              ) : null}
              {b.client_notes ? <Muted>“{b.client_notes}”</Muted> : null}
              <View style={s.actions}>
                {b.client_phone ? (
                  <Button
                    title="WhatsApp"
                    icon="logo-whatsapp"
                    variant="secondary"
                    style={s.action}
                    onPress={() => Linking.openURL(whatsappUrl(b.client_phone!))}
                  />
                ) : null}
                {b.status === 'pending_deposit' ? (
                  <Button
                    title="Seña recibida"
                    style={s.action}
                    loading={busy === b.id}
                    onPress={() => setStatus(b, 'confirmed')}
                  />
                ) : null}
                {b.status === 'confirmed' ? (
                  <>
                    <Button
                      title="Realizado"
                      style={s.action}
                      loading={busy === b.id}
                      onPress={() => setStatus(b, 'completed')}
                    />
                    <Button
                      title="No vino"
                      variant="secondary"
                      style={s.action}
                      onPress={() => setStatus(b, 'no_show', 'Marcar ausente')}
                    />
                  </>
                ) : null}
                {b.status === 'pending_deposit' || b.status === 'confirmed' ? (
                  <Button
                    title="Cancelar"
                    variant="danger"
                    style={s.action}
                    onPress={() => setStatus(b, 'cancelled', 'Cancelar turno')}
                  />
                ) : null}
              </View>
            </Card>
          )}
        />
      )}
    </View>
  );
}

function PaymentLine({ booking: b }: { booking: BookingDetail }) {
  if (b.settled) return <Muted style={{ color: colors.success }}>Cobrado</Muted>;
  const advance = b.paid_cents + b.collected_cents;
  if (!advance) return null;
  const extra = advance - b.price_cents;
  const parts = [
    b.paid_cents ? `Mercado Pago ${formatMoney(b.paid_cents)}` : null,
    b.collected_cents ? `En el salón ${formatMoney(b.collected_cents)}` : null,
  ].filter(Boolean);
  return (
    <>
      <Muted style={{ color: colors.success }}>
        {parts.join(' · ')}
        {b.due_cents ? ` · Falta ${formatMoney(b.due_cents)}` : ' · Pagado'}
      </Muted>
      {extra > 0 ? (
        <Muted style={{ color: colors.danger }}>Pagó {formatMoney(extra)} de más. Devolvelo.</Muted>
      ) : null}
    </>
  );
}

function BlockCard({ block: b, day, onFree }: { block: OwnerBlock; day: string; onFree: () => void }) {
  const { from, to } = dayRange(day);
  const allDay = new Date(b.starts_at) <= new Date(from) && new Date(b.ends_at) >= new Date(to);
  // En un bloqueo de varios días, la hora suelta confunde: se aclara la fecha.
  const edge = (iso: string) =>
    isoDateInTz(new Date(iso)) === day ? formatTime(iso) : `${formatDateLong(iso)} ${formatTime(iso)}`;
  return (
    <Card style={{ gap: space.xs, backgroundColor: colors.primarySoft }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
        <Text style={[s.time, { flex: 1 }]}>
          {allDay ? 'Todo el día' : `${edge(b.starts_at)}–${edge(b.ends_at)}`}
        </Text>
        <Badge label="Ocupado" />
      </View>
      <Body style={{ fontWeight: '600' }}>{b.note ?? 'Sin detalle'}</Body>
      <Muted>{b.staff_name ?? 'Todo el salón'}</Muted>
      {b.from_gestion ? (
        <Muted>Cargado en Gestión. Se libera desde ahí.</Muted>
      ) : (
        <Button title="Liberar" variant="secondary" style={{ marginTop: space.sm }} onPress={onFree} />
      )}
    </Card>
  );
}

const s = StyleSheet.create({
  nav: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
  },
  arrow: {
    width: 44,
    height: 44,
    backgroundColor: colors.surface,
    borderRadius: radius.pill,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: 'center',
    justifyContent: 'center',
  },
  day: { fontSize: 17, fontWeight: '500', color: colors.text },
  time: { fontSize: 20, fontWeight: '400', color: colors.text, letterSpacing: -0.3 },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm, marginTop: space.sm },
  action: { flexGrow: 1, minHeight: 44 },
});
