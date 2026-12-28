import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { FlatList, View } from 'react-native';

import { colors, space } from '@/components/theme';
import {
  Badge,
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
import { confirmAsync, errMsg, notify } from '@/lib/notify';
import type { AdminSalon } from '@/lib/types';
import { usePages } from '@/lib/use-pages';

const VIEWS = [
  { id: 'all', label: 'Todos' },
  { id: 'pending', label: 'Por aprobar' },
  { id: 'published', label: 'Publicados' },
  { id: 'suspended', label: 'Suspendidos' },
] as const;

const SUBSCRIPTION = {
  trial: 'Prueba gratis',
  pending: 'Alta sin terminar',
  active: 'Suscripción activa',
  paused: 'Pago rechazado',
  cancelled: 'Suscripción cancelada',
};

export default function Administration() {
  const { user, loading } = useAuth();
  if (loading) return <Loading />;
  if (user?.role !== 'admin')
    return <EmptyState icon="lock-closed-outline" title="Solo para administración" />;
  return <SalonList />;
}

function SalonList() {
  const [view, setView] = useState<(typeof VIEWS)[number]['id']>('all');
  const [q, setQ] = useState('');
  const [submittedQ, setSubmittedQ] = useState('');
  const { data, error, loading, reload, hasMore, loadMore, loadingMore } = usePages(
    (offset, limit) => get<AdminSalon[]>('/admin/salons', { view, q: submittedQ, offset, limit }),
    [view, submittedQ],
  );
  useFocusEffect(useCallback(() => reload(), [reload]));
  const more = () => loadMore().catch((e) => notify('No se pudieron cargar más', errMsg(e)));

  if (error && !data) return <ErrorState message={error} onRetry={reload} />;
  return (
    <FlatList
      data={data ?? []}
      keyExtractor={(x) => x.id}
      contentContainerStyle={{ padding: space.lg, gap: space.md }}
      keyboardShouldPersistTaps="handled"
      ListHeaderComponent={
        <View>
          <Field
            label="Buscar"
            value={q}
            onChangeText={setQ}
            onSubmitEditing={() => setSubmittedQ(q.trim())}
            placeholder="Salón, dueña o email"
            returnKeyType="search"
            autoCapitalize="none"
          />
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
            {VIEWS.map((v) => (
              <Chip key={v.id} label={v.label} selected={view === v.id} onPress={() => setView(v.id)} />
            ))}
          </View>
        </View>
      }
      ListEmptyComponent={
        loading ? <Loading /> : <EmptyState icon="storefront-outline" title="No hay salones acá" />
      }
      ListFooterComponent={
        hasMore ? (
          <Button title="Ver más" variant="secondary" loading={loadingMore} onPress={more} />
        ) : undefined
      }
      renderItem={({ item }) => <SalonRow salon={item} onChange={reload} />}
    />
  );
}

function statusOf(x: AdminSalon): { label: string; tone: 'success' | 'warning' | 'danger' | 'neutral' } {
  if (x.review_status === 'suspended') return { label: 'Suspendido', tone: 'danger' };
  if (!x.is_published) return { label: 'Borrador', tone: 'neutral' };
  if (x.review_status === 'pending') return { label: 'Por aprobar', tone: 'warning' };
  return { label: 'Publicado', tone: 'success' };
}

function SalonRow({ salon, onChange }: { salon: AdminSalon; onChange: () => void }) {
  const [reason, setReason] = useState<string | null>(null); // null = formulario cerrado
  const [busy, setBusy] = useState(false);
  const status = statusOf(salon);
  const suspended = salon.review_status === 'suspended';
  const stillCharging =
    suspended && (salon.subscription_status === 'active' || salon.subscription_status === 'paused');

  async function review(next: 'approved' | 'suspended', note?: string) {
    setBusy(true);
    try {
      await post(`/admin/salons/${salon.id}/review`, { status: next, note });
      setReason(null);
      onChange();
    } catch (e) {
      notify('No se pudo guardar', errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  async function suspend(note: string) {
    const ok = await confirmAsync(
      `Suspender ${salon.name}`,
      'Deja de verse y se cortan los cobros de su suscripción. Los turnos ya reservados siguen en pie.',
      'Suspender',
    );
    if (ok) await review('suspended', note);
  }

  return (
    <Card style={{ gap: space.md }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
        <Subtitle style={{ flex: 1 }}>{salon.name}</Subtitle>
        <Badge label={status.label} tone={status.tone} />
      </View>
      <View style={{ gap: 2 }}>
        <Muted>{[salon.address, salon.city].filter(Boolean).join(' · ') || 'Sin dirección'}</Muted>
        <Muted>{[salon.owner_name, salon.owner_phone].filter(Boolean).join(' · ')}</Muted>
        <Muted>{salon.owner_email}</Muted>
        <Muted>
          Servicios: {salon.active_services} · Turnos próximos: {salon.upcoming_bookings}
        </Muted>
        {salon.subscription_status ? <Muted>{SUBSCRIPTION[salon.subscription_status]}</Muted> : null}
        {salon.access_expired ? (
          <Muted style={{ color: colors.danger }}>Abono vencido: no se ve</Muted>
        ) : null}
        {suspended ? <Muted>Motivo: {salon.review_note}</Muted> : null}
      </View>
      {stillCharging ? (
        <Button
          title="Sigue cobrando: reintentar corte"
          variant="danger"
          loading={busy}
          onPress={() => review('suspended', salon.review_note ?? undefined)}
        />
      ) : null}
      <View style={{ flexDirection: 'row', gap: space.sm }}>
        <Button
          title="Perfil"
          variant="secondary"
          style={{ flex: 1 }}
          onPress={() => router.push(`/panel/${salon.id}/perfil`)}
        />
        <Button
          title="Servicios"
          variant="secondary"
          style={{ flex: 1 }}
          onPress={() => router.push(`/panel/${salon.id}/servicios`)}
        />
      </View>
      {salon.review_status !== 'approved' ? (
        <Button
          title={suspended ? 'Levantar suspensión' : 'Aprobar'}
          loading={busy}
          onPress={() => review('approved')}
        />
      ) : null}
      {suspended ? null : reason === null ? (
        <Button title="Suspender" variant="ghost" onPress={() => setReason('')} />
      ) : (
        <View>
          <Field
            label="Motivo (lo ve la dueña)"
            value={reason}
            onChangeText={setReason}
            maxLength={300}
            multiline
          />
          <Button
            title="Suspender salón"
            variant="danger"
            loading={busy}
            disabled={!reason.trim()}
            onPress={() => suspend(reason.trim())}
          />
          <Button title="Volver" variant="ghost" onPress={() => setReason(null)} />
        </View>
      )}
    </Card>
  );
}
