import { Ionicons } from '@expo/vector-icons';
import { Stack, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback, useState } from 'react';
import { ScrollView, Text, View } from 'react-native';

import { colors, radius, space } from '@/components/theme';
import { Badge, Body, Button, Card, ErrorState, Field, Loading, Muted, Subtitle } from '@/components/ui';
import { del, get, patch, post } from '@/lib/api';
import { formatDateLong, formatTime } from '@/lib/format';
import { confirmAsync, errMsg, notify } from '@/lib/notify';
import { useRequest } from '@/lib/use-request';

interface IntegrationStatus {
  linked: boolean;
  api_key_prefix: string | null;
  webhook_url: string | null;
  is_active: boolean;
  last_used_at: string | null;
  last_delivery_at: string | null;
  last_error: string | null;
  pending_events: number;
}

interface Credentials extends IntegrationStatus {
  api_key: string;
  webhook_secret: string;
}

const when = (iso: string) => `${formatDateLong(iso)} ${formatTime(iso)}`;

function Secret({ label, value }: { label: string; value: string }) {
  return (
    <View style={{ gap: 4 }}>
      <Muted>{label}</Muted>
      <Text
        selectable
        style={{
          fontFamily: 'monospace',
          fontSize: 13,
          color: colors.text,
          backgroundColor: colors.primarySoft,
          borderRadius: radius.sm,
          padding: space.sm,
        }}>
        {value}
      </Text>
    </View>
  );
}

export default function GestionIntegration() {
  const { salonId } = useLocalSearchParams<{ salonId: string }>();
  const base = `/owner/salons/${salonId}/gestion`;
  const [creds, setCreds] = useState<Credentials | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { data, error, loading, reload } = useRequest(() => get<IntegrationStatus>(base), [base]);
  useFocusEffect(useCallback(() => reload(), [reload]));
  if (loading && !data) return <Loading />;
  if (!data) return <ErrorState message={error ?? 'Error'} onRetry={reload} />;
  const webhook = url ?? data.webhook_url ?? '';

  async function generate() {
    if (
      data?.linked &&
      !(await confirmAsync(
        'Generar claves nuevas',
        'Las claves actuales dejan de funcionar. Tendrás que cargar las nuevas en Gestión.',
        'Generar',
      ))
    )
      return;
    setBusy(true);
    try {
      setCreds(await post<Credentials>(base, webhook ? { webhook_url: webhook } : {}));
      setUrl(null);
      reload();
    } catch (e) {
      notify('No se pudo vincular', errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  async function saveUrl() {
    setBusy(true);
    try {
      await patch(base, { webhook_url: webhook.trim() || null });
      setUrl(null);
      reload();
      notify('Guardado', 'Dirección de Gestión actualizada.');
    } catch (e) {
      notify('Error', errMsg(e));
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
        'Desvincular Gestión',
        'Se borran los horarios ocupados importados y se dejan de enviar turnos.',
        'Desvincular',
      ))
    )
      return;
    try {
      await del(base);
      setCreds(null);
      reload();
    } catch (e) {
      notify('Error', errMsg(e));
    }
  }

  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
      <Stack.Screen options={{ title: 'Bella Studio Gestión' }} />
      <Card style={{ gap: space.md }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md }}>
          <Ionicons name="sync-outline" size={28} color={colors.text} />
          <View style={{ flex: 1 }}>
            <Subtitle>Sincronización de turnos</Subtitle>
            <Muted>Los turnos de la app aparecen en tu agenda de Gestión, y viceversa.</Muted>
          </View>
          <Badge
            label={!data.linked ? 'Sin vincular' : data.is_active ? 'Activa' : 'Pausada'}
            tone={data.linked && data.is_active ? 'success' : 'neutral'}
          />
        </View>

        <Field
          label="Dirección de tu Gestión (webhook)"
          value={webhook}
          onChangeText={setUrl}
          placeholder="https://tusalon.pedidosrf.com/api/marketplace/webhook"
          autoCapitalize="none"
          keyboardType="url"
        />
        {data.linked && url !== null ? (
          <Button title="Guardar dirección" variant="secondary" loading={busy} onPress={saveUrl} />
        ) : null}

        {creds ? (
          <View style={{ gap: space.sm }}>
            <Body style={{ fontWeight: '600' }}>Copiá estas claves en Gestión. No se vuelven a mostrar.</Body>
            <Secret label="Clave de API" value={creds.api_key} />
            <Secret label="Secreto del webhook" value={creds.webhook_secret} />
          </View>
        ) : null}

        <Button
          title={data.linked ? 'Generar claves nuevas' : 'Vincular Gestión'}
          variant={data.linked ? 'secondary' : 'primary'}
          loading={busy}
          onPress={generate}
        />
      </Card>

      {data.linked ? (
        <Card style={{ gap: space.sm }}>
          <Subtitle>Estado</Subtitle>
          <Body>Clave: {data.api_key_prefix}…</Body>
          <Muted>Último uso de Gestión: {data.last_used_at ? when(data.last_used_at) : 'nunca'}</Muted>
          <Muted>
            Último envío a Gestión: {data.last_delivery_at ? when(data.last_delivery_at) : 'nunca'}
          </Muted>
          {data.pending_events ? <Muted>Avisos pendientes: {data.pending_events}</Muted> : null}
          {data.last_error ? (
            <Body style={{ color: colors.danger }}>Último error: {data.last_error}</Body>
          ) : null}
          <Button
            title={data.is_active ? 'Pausar sincronización' : 'Reanudar sincronización'}
            variant="secondary"
            onPress={toggle}
          />
          <Button title="Desvincular" variant="danger" onPress={unlink} />
        </Card>
      ) : null}

      <Muted>
        Cómo funciona: cada reserva, pago o cancelación de la app se envía a Gestión. Los turnos que cargás en
        Gestión (teléfono, mostrador) bloquean esos horarios en la app. Para que se asignen a la profesional
        correcta, cargá su ID de Gestión en Equipo y horarios.
      </Muted>
    </ScrollView>
  );
}
