import { Ionicons } from '@expo/vector-icons';
import { Stack, useFocusEffect, useLocalSearchParams } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { useCallback, useState } from 'react';
import { ScrollView, View } from 'react-native';

import { colors, space } from '@/components/theme';
import { Badge, Body, Button, Card, ErrorState, Loading, Muted, Subtitle } from '@/components/ui';
import { del, get, post } from '@/lib/api';
import { confirmAsync, errMsg, notify } from '@/lib/notify';
import { useRequest } from '@/lib/use-request';

interface MPStatus {
  available: boolean;
  connected: boolean;
  mp_user_id: string | null;
  live_mode: boolean | null;
}

export default function Payments() {
  const { salonId } = useLocalSearchParams<{ salonId: string }>();
  const [busy, setBusy] = useState(false);
  const { data, error, loading, reload } = useRequest(
    () => get<MPStatus>(`/owner/salons/${salonId}/mercadopago`),
    [salonId],
  );
  useFocusEffect(useCallback(() => reload(), [reload]));
  if (loading && !data) return <Loading />;
  if (!data) return <ErrorState message={error ?? 'Error'} onRetry={reload} />;

  async function connect() {
    setBusy(true);
    try {
      const { authorization_url } = await post<{ authorization_url: string }>(
        `/owner/salons/${salonId}/mercadopago/connect`,
      );
      await WebBrowser.openBrowserAsync(authorization_url);
      reload();
    } catch (e) {
      notify('No se pudo vincular', errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  async function disconnect() {
    if (
      !(await confirmAsync(
        'Desvincular Mercado Pago',
        'Los clientes no podrán pagar la seña online.',
        'Desvincular',
      ))
    )
      return;
    try {
      await del(`/owner/salons/${salonId}/mercadopago`);
      reload();
    } catch (e) {
      notify('Error', errMsg(e));
    }
  }

  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
      <Stack.Screen options={{ title: 'Cobro de señas' }} />
      <Card style={{ gap: space.md }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md }}>
          <Ionicons name="card-outline" size={28} color={colors.text} />
          <View style={{ flex: 1 }}>
            <Subtitle>Mercado Pago</Subtitle>
            <Muted>La seña se acredita directo en tu cuenta.</Muted>
          </View>
          <Badge
            label={data.connected ? 'Vinculado' : 'Sin vincular'}
            tone={data.connected ? 'success' : 'neutral'}
          />
        </View>
        {!data.available ? (
          <Muted>El cobro online se activa pronto. Mientras tanto, coordiná la seña por WhatsApp.</Muted>
        ) : data.connected ? (
          <>
            <Body>Cuenta {data.mp_user_id}</Body>
            <Button title="Desvincular" variant="danger" onPress={disconnect} />
          </>
        ) : (
          <Button title="Vincular Mercado Pago" loading={busy} onPress={connect} />
        )}
      </Card>
      <Muted>
        {data.available && data.connected
          ? 'Cómo funciona: el cliente reserva y tiene 30 minutos para pagar la seña. Al acreditarse, el turno se confirma solo. Si no paga, el horario se libera.'
          : 'Cómo funciona: coordinás la seña con el cliente y tocás “Seña recibida” en la Agenda. Tenés 24 horas (o hasta el turno, si es antes); después el horario se libera.'}{' '}
        Configurá el % de seña en Perfil y contacto.
      </Muted>
    </ScrollView>
  );
}
