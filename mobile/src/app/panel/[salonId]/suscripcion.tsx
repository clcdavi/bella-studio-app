import { Stack, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback, useState } from 'react';
import { Platform, ScrollView, View } from 'react-native';

import { space } from '@/components/theme';
import { Badge, Body, Button, Card, ErrorState, Field, Loading, Muted, Subtitle } from '@/components/ui';
import { api, get, post } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { formatDateLong, formatMoney } from '@/lib/format';
import { confirmAsync, errMsg, notify } from '@/lib/notify';
import type { Subscription } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

/**
 * El alta se ofrece solo en la web: las tiendas exigen su propio medio de pago para
 * suscripciones vendidas en la app, y no permiten mencionar otro.
 */
const CAN_SUBSCRIBE = Platform.OS === 'web';

function summary(sub: Subscription): { label: string; tone: 'success' | 'warning' | 'danger'; text: string } {
  const until = sub.access_until ? formatDateLong(sub.access_until).toLowerCase() : '';
  if (sub.status === 'active' && !sub.expired)
    return {
      label: 'Activa',
      tone: 'success',
      text: sub.paid_until
        ? `Pagada hasta el ${formatDateLong(sub.paid_until).toLowerCase()}. Se renueva sola.`
        : `Lista. El primer cobro es al terminar la prueba.`,
    };
  if (sub.expired)
    return sub.status === 'active'
      ? {
          label: 'Cobro en proceso',
          tone: 'warning',
          text: 'El salón vuelve a verse al acreditarse el pago.',
        }
      : { label: 'Vencida', tone: 'danger', text: 'Las clientas no ven tu salón ni pueden reservar.' };
  if (!sub.access_until)
    return {
      label: 'Prueba gratis',
      tone: 'warning',
      text: `Tenés ${sub.trial_days} días gratis. Empiezan al publicar tu salón.`,
    };
  if (sub.status === 'cancelled')
    return { label: 'Cancelada', tone: 'warning', text: `Tu salón se ve hasta el ${until}.` };
  if (sub.status === 'paused')
    return { label: 'Pago rechazado', tone: 'danger', text: `Tu salón se ve hasta el ${until}.` };
  if (sub.paid_until)
    return { label: 'Por vencer', tone: 'warning', text: `Tu salón se ve hasta el ${until}.` };
  return { label: 'Prueba gratis', tone: 'success', text: `Hasta el ${until}.` };
}

export default function SubscriptionScreen() {
  const { salonId } = useLocalSearchParams<{ salonId: string }>();
  const path = `/owner/salons/${salonId}/subscription`;
  const { user } = useAuth();
  const { data: sub, error, loading, reload } = useRequest(() => get<Subscription>(path), [path]);
  useFocusEffect(useCallback(() => reload(), [reload]));
  const [email, setEmail] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const payer = (email ?? user?.email ?? '').trim();

  if (loading && !sub) return <Loading />;
  if (!sub) return <ErrorState message={error ?? 'Error'} onRetry={reload} />;

  async function subscribe() {
    setBusy(true);
    try {
      const { checkout_url } = await post<{ checkout_url: string }>(path, { payer_email: payer });
      // Misma pestaña: Mercado Pago vuelve solo a Mi salón.
      globalThis.location.assign(checkout_url);
    } catch (e) {
      notify('No se pudo continuar', errMsg(e));
      setBusy(false);
      reload();
    }
  }

  async function cancel() {
    if (
      !(await confirmAsync(
        'Cancelar suscripción',
        'No se hacen más cobros. Tu salón se ve hasta el fin de lo ya pagado o de la prueba.',
        'Cancelar suscripción',
      ))
    )
      return;
    setBusy(true);
    try {
      await api('DELETE', path);
    } catch (e) {
      notify('No se pudo cancelar', errMsg(e));
    } finally {
      setBusy(false);
      reload();
    }
  }

  const info = summary(sub);
  const running = sub.status === 'active' || sub.status === 'paused';
  return (
    <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
      <Stack.Screen options={{ title: 'Suscripción' }} />
      <Card style={{ gap: space.md }}>
        <Badge label={info.label} tone={info.tone} />
        <Body>{info.text}</Body>
        {(CAN_SUBSCRIBE || running) && sub.price_cents ? (
          <View>
            <Subtitle>{formatMoney(sub.price_cents)} por mes</Subtitle>
            <Muted>Precio fijo por salón. Sin límite de profesionales ni de turnos.</Muted>
          </View>
        ) : null}
      </Card>

      {CAN_SUBSCRIBE && sub.enabled && sub.status !== 'active' ? (
        <Card>
          <Field
            label="Email de tu cuenta de Mercado Pago"
            value={email ?? user?.email ?? ''}
            onChangeText={setEmail}
            keyboardType="email-address"
            autoCapitalize="none"
          />
          <Muted style={{ marginBottom: space.md }}>
            Tiene que ser el de la cuenta con la que vas a pagar. Si no coincide, Mercado Pago rechaza el
            pago.
          </Muted>
          <Button
            title="Suscribirme con Mercado Pago"
            loading={busy}
            disabled={!payer.includes('@')}
            onPress={subscribe}
          />
        </Card>
      ) : null}

      {running ? (
        <Button title="Cancelar suscripción" variant="danger" loading={busy} onPress={cancel} />
      ) : null}
    </ScrollView>
  );
}
