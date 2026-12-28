import { Ionicons } from '@expo/vector-icons';
import { Stack, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback, useState } from 'react';
import { ScrollView, View } from 'react-native';

import { colors, space } from '@/components/theme';
import { Badge, Body, Button, Card, ErrorState, Loading, Muted, Subtitle } from '@/components/ui';
import { del, get, patch, post } from '@/lib/api';
import { formatDateLong, formatTime } from '@/lib/format';
import { confirmAsync, errMsg, notify } from '@/lib/notify';
import { openLink } from '@/lib/open-link';
import { useRequest } from '@/lib/use-request';
import { useReloadOnReturn } from '@/lib/use-return';

interface IntegrationStatus {
  linked: boolean;
  is_active: boolean;
  last_used_at: string | null;
  last_delivery_at: string | null;
  last_error: string | null;
  pending_events: number;
  /** Gestión manda servicios y precios. */
  catalog_enabled: boolean;
}

const when = (iso: string) => `${formatDateLong(iso)} ${formatTime(iso)}`;

export default function GestionIntegration() {
  const { salonId } = useLocalSearchParams<{ salonId: string }>();
  const base = `/owner/salons/${salonId}/gestion`;
  const [busy, setBusy] = useState(false);
  const { data, error, loading, reload } = useRequest(() => get<IntegrationStatus>(base), [base]);
  useFocusEffect(useCallback(() => reload(), [reload]));
  useReloadOnReturn(reload);
  if (loading && !data) return <Loading />;
  if (!data) return <ErrorState message={error ?? 'Error'} onRetry={reload} />;

  async function connect() {
    setBusy(true);
    try {
      await openLink(async () => (await post<{ url: string }>(`${base}/connect`)).url);
      reload();
    } catch (e) {
      notify('No se pudo conectar', errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  async function toggle() {
    try {
      await patch(base, { is_active: !data?.is_active });
      reload();
    } catch (e) {
      notify('Error', errMsg(e));
    }
  }

  async function unlink() {
    if (
      !(await confirmAsync(
        'Desconectar Gestión',
        'Se borran los horarios ocupados importados y se dejan de enviar turnos.',
        'Desconectar',
      ))
    )
      return;
    try {
      await del(base);
      reload();
    } catch (e) {
      notify('Error', errMsg(e));
    }
  }

  return (
    <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
      <Stack.Screen options={{ title: 'Bella Studio Gestión' }} />
      <Card style={{ gap: space.md }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md }}>
          <Ionicons name="sync-outline" size={28} color={colors.text} />
          <View style={{ flex: 1 }}>
            <Subtitle>Una sola agenda</Subtitle>
            <Muted>
              {data.catalog_enabled ? 'Turnos, precios y pagos' : 'Turnos y pagos'} iguales en la app y en
              Gestión.
            </Muted>
          </View>
          <Badge
            label={!data.linked ? 'Sin conectar' : data.is_active ? 'Conectada' : 'Pausada'}
            tone={data.linked && data.is_active ? 'success' : 'neutral'}
          />
        </View>
        {data.linked ? null : (
          <>
            <Muted>Se abre Gestión. Ingresá con tu cuenta y confirmá. Tenés 10 minutos.</Muted>
            <Button title="Conectar" loading={busy} onPress={connect} />
          </>
        )}
      </Card>

      {data.linked ? (
        <Card style={{ gap: space.sm }}>
          <Subtitle>Estado</Subtitle>
          <Muted>Último uso de Gestión: {data.last_used_at ? when(data.last_used_at) : 'nunca'}</Muted>
          <Muted>
            Último envío a Gestión: {data.last_delivery_at ? when(data.last_delivery_at) : 'nunca'}
          </Muted>
          {data.pending_events ? <Muted>Avisos pendientes: {data.pending_events}</Muted> : null}
          {data.last_error ? (
            <Body style={{ color: colors.danger }}>Último error: {data.last_error}</Body>
          ) : null}
          <Button
            title={data.is_active ? 'Pausar' : 'Reanudar'}
            variant="secondary"
            style={{ marginTop: space.sm }}
            onPress={toggle}
          />
          <Button title="Volver a conectar" variant="secondary" loading={busy} onPress={connect} />
          <Button title="Desconectar" variant="danger" onPress={unlink} />
        </Card>
      ) : null}

      {data.catalog_enabled ? (
        <Muted>
          En Gestión se cambian el nombre, el precio y la duración de los servicios, y el nombre de las
          profesionales. Los servicios nuevos llegan ocultos: sumales foto, categoría y quién los hace, y
          después activalos.
        </Muted>
      ) : null}
      <Muted>El abono se paga en Bella Studio Gestión.</Muted>
    </ScrollView>
  );
}
