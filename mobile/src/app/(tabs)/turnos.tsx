import { router, useFocusEffect } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { useCallback, useState } from 'react';
import { Alert, FlatList, Platform, RefreshControl, View } from 'react-native';

import { useTabBarSpace } from '@/components/tab-bar';
import { colors, space } from '@/components/theme';
import { Badge, Body, Button, Card, EmptyState, ErrorState, Loading, Muted, Subtitle } from '@/components/ui';
import { get, post } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { formatDateLong, formatMoney, formatTime, STATUS_LABEL } from '@/lib/format';
import type { BookingDetail } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

function confirmAsync(title: string, msg: string): Promise<boolean> {
  if (Platform.OS === 'web') return Promise.resolve(globalThis.confirm?.(`${title}\n\n${msg}`) ?? false);
  return new Promise((resolve) =>
    Alert.alert(title, msg, [
      { text: 'No', style: 'cancel', onPress: () => resolve(false) },
      { text: 'Sí, cancelar', style: 'destructive', onPress: () => resolve(true) },
    ]),
  );
}

export default function MyBookings() {
  const { user, loading: authLoading } = useAuth();
  const tabBarSpace = useTabBarSpace();
  const [busy, setBusy] = useState<string | null>(null);
  const [paying, setPaying] = useState<string | null>(null);
  const { data, error, loading, reload } = useRequest(
    () => (user ? get<BookingDetail[]>('/me/bookings') : Promise.resolve([])),
    [user?.id],
  );
  useFocusEffect(
    useCallback(() => {
      if (user) void reload();
    }, [user, reload]),
  );

  if (authLoading) return <Loading />;
  if (!user)
    return (
      <View style={{ flex: 1 }}>
        <EmptyState
          icon="calendar-outline"
          title="Tus turnos"
          text="Ingresá para ver y gestionar tus reservas."
        />
        <View style={{ padding: space.lg, paddingBottom: tabBarSpace }}>
          <Button title="Ingresar" onPress={() => router.push('/login')} />
        </View>
      </View>
    );
  if (error && !data) return <ErrorState message={error} onRetry={reload} />;

  async function cancel(b: BookingDetail) {
    if (!(await confirmAsync('Cancelar turno', `${b.service_name} en ${b.salon_name}`))) return;
    setBusy(b.id);
    try {
      await post(`/me/bookings/${b.id}/cancel`);
      await reload();
    } catch (e) {
      const msg = e instanceof Error ? e.message : 'Error';
      if (Platform.OS === 'web') globalThis.alert?.(msg);
      else Alert.alert('No se pudo cancelar', msg);
    } finally {
      setBusy(null);
    }
  }

  async function payDeposit(b: BookingDetail) {
    setPaying(b.id);
    try {
      const { checkout_url } = await post<{ checkout_url: string }>(`/me/bookings/${b.id}/deposit`);
      await WebBrowser.openBrowserAsync(checkout_url);
      reload();
    } catch (e) {
      const msg = e instanceof Error ? e.message : 'Error';
      if (Platform.OS === 'web') globalThis.alert?.(msg);
      else Alert.alert('Seña', msg);
    } finally {
      setPaying(null);
    }
  }

  return (
    <FlatList
      contentContainerStyle={{ padding: space.lg, paddingBottom: tabBarSpace, gap: space.md, flexGrow: 1 }}
      data={data ?? []}
      keyExtractor={(b) => b.id}
      refreshControl={<RefreshControl refreshing={loading && !!data} onRefresh={reload} />}
      ListEmptyComponent={
        loading ? (
          <Loading />
        ) : (
          <EmptyState
            icon="sparkles-outline"
            title="No tenés turnos próximos"
            text="Explorá salones y reservá."
          />
        )
      }
      renderItem={({ item: b }) => {
        const active = b.status === 'confirmed' || b.status === 'pending_deposit';
        return (
          <Card style={{ gap: space.xs, opacity: active ? 1 : 0.6 }}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
              <Muted>{b.salon_name}</Muted>
              <Badge
                label={STATUS_LABEL[b.status]}
                tone={
                  b.status === 'confirmed' ? 'success' : b.status === 'pending_deposit' ? 'warning' : 'danger'
                }
              />
            </View>
            <Subtitle>{b.service_name}</Subtitle>
            <Body>
              {formatDateLong(b.starts_at, b.salon_timezone)} · {formatTime(b.starts_at, b.salon_timezone)} h
            </Body>
            <Muted>
              Con {b.staff_name} · {formatMoney(b.price_cents)}
            </Muted>
            {b.status === 'pending_deposit' ? (
              <Muted style={{ color: colors.warning }}>
                Seña pendiente: {formatMoney(b.deposit_cents)}
                {b.hold_expires_at
                  ? ` · reservado hasta el ${formatDateLong(b.hold_expires_at, b.salon_timezone).toLowerCase()}, ${formatTime(b.hold_expires_at, b.salon_timezone)} h`
                  : ''}
              </Muted>
            ) : null}
            {b.payment_status === 'refund_needed' ? (
              <Muted style={{ color: colors.danger }}>
                Pagaste la seña y el turno quedó cancelado. El salón te la tiene que devolver.
              </Muted>
            ) : null}
            {b.status === 'pending_deposit' && !b.deposit_online ? (
              <Muted>Coordinala con el salón: los datos de contacto están en su perfil.</Muted>
            ) : null}
            {b.status === 'pending_deposit' && b.deposit_online ? (
              <Button
                title={`Pagar seña ${formatMoney(b.deposit_cents)}`}
                icon="card-outline"
                style={{ marginTop: space.sm }}
                loading={paying === b.id}
                onPress={() => payDeposit(b)}
              />
            ) : null}
            {active ? (
              <View style={{ flexDirection: 'row', gap: space.sm, marginTop: space.sm }}>
                <Button
                  title="Ver salón"
                  variant="secondary"
                  style={{ flex: 1 }}
                  onPress={() => router.push(`/salon/${b.salon_slug}`)}
                />
                <Button
                  title="Cancelar"
                  variant="danger"
                  style={{ flex: 1 }}
                  loading={busy === b.id}
                  onPress={() => cancel(b)}
                />
              </View>
            ) : null}
          </Card>
        );
      }}
    />
  );
}
