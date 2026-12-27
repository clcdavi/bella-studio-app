import { Ionicons } from '@expo/vector-icons';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { RefreshControl, ScrollView, StyleSheet, View } from 'react-native';

import { copper, LoyaltyCardView, useCardFont } from '@/components/loyalty-card';
import { ScratchDisc } from '@/components/scratch-disc';
import { useTabBarSpace } from '@/components/tab-bar';
import { Text } from '@/components/text';
import { radius, space } from '@/components/theme';
import { Body, Button, EmptyState, ErrorState, Loading, Muted, Subtitle } from '@/components/ui';
import { get, post } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { formatMoney } from '@/lib/format';
import { errMsg, notify } from '@/lib/notify';
import type { LoyaltyCard, ScratchResult } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

export default function MyCards() {
  const { user, loading: authLoading } = useAuth();
  const tabBarSpace = useTabBarSpace();
  const [scratching, setScratching] = useState(false);
  const { data, error, loading, reload, setData } = useRequest(
    () => (user ? get<LoyaltyCard[]>('/me/cards') : Promise.resolve([])),
    [user?.id],
  );
  useFocusEffect(
    useCallback(() => {
      if (user) reload();
    }, [user, reload]),
  );

  if (authLoading) return <Loading />;
  if (!user)
    return (
      <View style={{ flex: 1 }}>
        <EmptyState icon="gift-outline" title="Tu tarjeta de premios" text="Ingresá para ver tus premios." />
        <View style={{ padding: space.lg, paddingBottom: tabBarSpace }}>
          <Button title="Ingresar" onPress={() => router.push('/login')} />
        </View>
      </View>
    );
  if (error && !data) return <ErrorState message={error} onRetry={reload} />;
  if (!data) return <Loading />;
  if (!data.length)
    return (
      <View style={{ flex: 1 }}>
        <EmptyState
          icon="gift-outline"
          title="Todavía no tenés tarjeta"
          text="Aparece al reservar en un salón con premios."
        />
        <View style={{ padding: space.lg, paddingBottom: tabBarSpace }}>
          <Button title="Explorar salones" onPress={() => router.push('/')} />
        </View>
      </View>
    );

  return (
    <ScrollView
      contentContainerStyle={[s.page, { paddingBottom: tabBarSpace }]}
      scrollEnabled={!scratching}
      refreshControl={<RefreshControl refreshing={false} onRefresh={reload} />}>
      {data.map((card) => (
        <CardSection
          key={card.salon_id}
          card={card}
          busy={loading}
          onScratching={setScratching}
          onChange={(next) => setData(data.map((c) => (c.salon_id === next.salon_id ? next : c)))}
        />
      ))}
    </ScrollView>
  );
}

function CardSection({
  card,
  busy,
  onScratching,
  onChange,
}: {
  card: LoyaltyCard;
  busy: boolean;
  onScratching: (active: boolean) => void;
  onChange: (card: LoyaltyCard) => void;
}) {
  // Resultado del último raspado: queda a la vista hasta que la clienta sigue.
  const [result, setResult] = useState<ScratchResult | null>(null);
  const [saving, setSaving] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const font = useCardFont();
  const visit = card.next_visit;
  const position = result?.position ?? (visit ? ((visit - 1) % card.size) + 1 : null);

  async function reveal() {
    if (saving || !visit) return;
    setSaving(true);
    try {
      const r = await post<ScratchResult>(`/me/cards/${card.salon_id}/scratch`, { visit });
      setResult(r);
      onChange(r.card);
    } catch (e) {
      notify('No se pudo raspar', errMsg(e));
      setAttempt((n) => n + 1); // vuelve a cubrir el círculo
    } finally {
      setSaving(false);
      onScratching(false);
    }
  }

  const left = (target: number) => target - card.scratched;
  const missing = left(card.bonus_at) > 0 ? left(card.bonus_at) : left(card.size);
  const goal = left(card.bonus_at) > 0 ? 'tu Bella Dólar' : 'tu premio';
  const owed = (kind: 'bonus' | 'prize') => card.rewards.some((r) => r.kind === kind);

  return (
    <View style={{ gap: space.lg }}>
      <View style={{ gap: space.sm }}>
        {card.art_url ? <Subtitle>{card.salon_name}</Subtitle> : null}
        <LoyaltyCardView card={card} />
      </View>

      {position ? (
        <View style={s.panel}>
          <Subtitle style={s.center}>
            {result ? RESULT_TITLE[result.kind] : `Raspá tu círculo ${position}`}
          </Subtitle>
          <ScratchDisc
            key={`${result ? 'r' : visit}-${attempt}`}
            open={!!result}
            onScratching={onScratching}
            onEnough={reveal}>
            {position === card.bonus_at ? (
              <Text style={[s.symbol, { fontFamily: font }]}>B$</Text>
            ) : (
              <Ionicons name={position === card.size ? 'gift' : 'heart'} size={84} color={copper.metal} />
            )}
          </ScratchDisc>
          {result ? (
            <>
              <Body style={s.center}>{resultText(result, missing, goal)}</Body>
              <Button
                title={card.available ? 'Raspar el siguiente' : 'Listo'}
                variant={card.available ? 'primary' : 'secondary'}
                style={{ alignSelf: 'stretch' }}
                onPress={() => setResult(null)}
              />
            </>
          ) : (
            <Button
              title="Descubrir sin raspar"
              variant="ghost"
              loading={saving}
              disabled={busy}
              onPress={reveal}
            />
          )}
        </View>
      ) : (
        <Body style={s.center}>
          {missing > 0
            ? `Te ${missing === 1 ? 'falta 1 visita' : `faltan ${missing} visitas`} para ${goal}.`
            : 'Completaste la tarjeta. En tu próxima visita empieza otra.'}
        </Body>
      )}

      {card.credit ? (
        <Reward
          icon="wallet"
          title={`Tu Bella Dólar: ${creditText(card.credit)}`}
          text="Pedí usarlo en tu próxima visita."
        />
      ) : null}
      {owed('bonus') ? (
        <Reward icon="cash" title="Ganaste un Bella Dólar" text="El salón te carga el saldo." />
      ) : null}
      {owed('prize') ? (
        <Reward
          icon="gift"
          title={card.prize ?? 'Ganaste tu premio'}
          text="Mostrá esta pantalla en el salón."
        />
      ) : null}

      <Button
        title="Reservar turno"
        variant="secondary"
        onPress={() => router.push(`/salon/${card.salon_slug}`)}
      />
    </View>
  );
}

const RESULT_TITLE = {
  heart: '¡Gracias por venir!',
  bonus: '¡Ganaste un Bella Dólar!',
  prize: '¡Ganaste tu premio!',
} as const;

function resultText({ kind, card }: ScratchResult, missing: number, goal: string) {
  if (kind === 'bonus')
    return card.credit ? `Tenés ${creditText(card.credit)}.` : 'El salón te carga el saldo.';
  if (kind === 'prize') return card.prize ?? 'Mostrá esta pantalla en el salón.';
  return `Te ${missing === 1 ? 'falta 1 visita' : `faltan ${missing} visitas`} para ${goal}.`;
}

function creditText(credit: NonNullable<LoyaltyCard['credit']>) {
  if (credit.kind === 'pesos') return formatMoney(credit.amount);
  return `${(credit.amount / 100).toLocaleString('es-AR')} % de descuento`;
}

function Reward({
  icon,
  title,
  text,
}: {
  icon: keyof typeof Ionicons.glyphMap;
  title: string;
  text: string;
}) {
  return (
    <View style={s.reward}>
      <Ionicons name={icon} size={24} color={copper.metal} />
      <View style={{ flex: 1 }}>
        <Text style={s.rewardTitle}>{title}</Text>
        <Muted style={{ color: copper.text }}>{text}</Muted>
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  page: {
    padding: space.lg,
    gap: space.xxl,
    width: '100%',
    maxWidth: 560,
    alignSelf: 'center',
  },
  center: { textAlign: 'center' },
  panel: { alignItems: 'center', gap: space.sm },
  symbol: { fontSize: 84, color: copper.metal },
  reward: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    padding: space.lg,
    borderRadius: radius.lg,
    backgroundColor: copper.plaster,
  },
  rewardTitle: { fontSize: 16, fontWeight: '600', color: copper.ink },
});
