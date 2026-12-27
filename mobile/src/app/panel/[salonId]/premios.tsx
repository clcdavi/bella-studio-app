import { Stack, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback, useState } from 'react';
import { Linking, ScrollView, View } from 'react-native';

import { LoyaltyCardView } from '@/components/loyalty-card';
import { colors, space } from '@/components/theme';
import { Body, Button, Card, ErrorState, Field, Loading, Muted, Subtitle, SwitchRow } from '@/components/ui';
import { get, patch, post } from '@/lib/api';
import { formatDateLong, whatsappUrl } from '@/lib/format';
import { errMsg, notify } from '@/lib/notify';
import type { OwnerReward, OwnerSalon } from '@/lib/types';
import { pickAndUpload } from '@/lib/upload';
import { useRequest } from '@/lib/use-request';

export default function Rewards() {
  const { salonId } = useLocalSearchParams<{ salonId: string }>();
  const salon = useRequest(() => get<OwnerSalon>(`/owner/salons/${salonId}`), [salonId]);
  const rewards = useRequest(() => get<OwnerReward[]>(`/owner/salons/${salonId}/rewards`), [salonId]);
  const reloadRewards = rewards.reload;
  useFocusEffect(useCallback(() => reloadRewards(), [reloadRewards]));

  if (salon.error && !salon.data) return <ErrorState message={salon.error} onRetry={salon.reload} />;
  if (!salon.data) return <Loading />;
  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={{ padding: space.lg, gap: space.lg }}
      keyboardShouldPersistTaps="handled">
      <Stack.Screen options={{ title: 'Tarjeta de premios' }} />
      <Pending
        salonId={salonId}
        prize={salon.data.loyalty_prize}
        rewards={rewards.data ?? []}
        error={rewards.error}
        onChange={rewards.setData}
      />
      <Settings key={salon.data.id} salon={salon.data} onChange={salon.setData} />
    </ScrollView>
  );
}

function Pending({
  salonId,
  prize,
  rewards,
  error,
  onChange,
}: {
  salonId: string;
  prize: string | null;
  rewards: OwnerReward[];
  error: string | null;
  onChange: (r: OwnerReward[]) => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  if (error) return <Muted style={{ color: colors.danger }}>{error}</Muted>;
  if (!rewards.length) return null;

  async function deliver(r: OwnerReward) {
    setBusy(r.id);
    try {
      await post(`/owner/salons/${salonId}/rewards/${r.id}/deliver`);
      onChange(rewards.filter((x) => x.id !== r.id));
    } catch (e) {
      notify('No se pudo guardar', errMsg(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <View style={{ gap: space.md }}>
      <Subtitle>Por entregar</Subtitle>
      {rewards.map((r) => (
        <Card key={r.id} style={{ gap: space.xs }}>
          <Body style={{ fontWeight: '600' }}>{r.client_name}</Body>
          <Body>{r.kind === 'bonus' ? 'Bella Dólar' : (prize ?? 'Premio')}</Body>
          <Muted>Raspado el {formatDateLong(r.scratched_at).toLowerCase()}</Muted>
          <View style={{ flexDirection: 'row', gap: space.sm, marginTop: space.sm }}>
            {r.client_phone ? (
              <Button
                title="WhatsApp"
                icon="logo-whatsapp"
                variant="secondary"
                style={{ flex: 1 }}
                onPress={() => Linking.openURL(whatsappUrl(r.client_phone!))}
              />
            ) : null}
            <Button
              title="Entregado"
              style={{ flex: 1 }}
              loading={busy === r.id}
              onPress={() => deliver(r)}
            />
          </View>
        </Card>
      ))}
    </View>
  );
}

function Settings({ salon, onChange }: { salon: OwnerSalon; onChange: (s: OwnerSalon) => void }) {
  const [prize, setPrize] = useState(salon.loyalty_prize ?? '');
  const [saving, setSaving] = useState<string | null>(null);

  async function save(what: string, changes: () => Promise<Partial<OwnerSalon> | null>) {
    setSaving(what);
    try {
      const body = await changes();
      if (body) onChange(await patch<OwnerSalon>(`/owner/salons/${salon.id}`, body));
    } catch (e) {
      notify('No se pudo guardar', errMsg(e));
    } finally {
      setSaving(null);
    }
  }

  return (
    <View style={{ gap: space.lg }}>
      <Card style={{ paddingVertical: space.xs }}>
        <SwitchRow
          label="Tarjeta activa"
          hint="Cada turno realizado habilita un círculo para raspar."
          value={salon.loyalty_enabled}
          onChange={(v) => save('active', async () => ({ loyalty_enabled: v }))}
        />
      </Card>

      <View>
        <Field
          label="Premio de la visita 10"
          value={prize}
          onChangeText={setPrize}
          maxLength={120}
          placeholder="Ej: Un semipermanente gratis"
        />
        <Button
          title="Guardar premio"
          loading={saving === 'prize'}
          disabled={prize.trim() === (salon.loyalty_prize ?? '')}
          onPress={() => save('prize', async () => ({ loyalty_prize: prize.trim() || null }))}
        />
      </View>

      <View style={{ gap: space.md }}>
        <Subtitle>Diseño</Subtitle>
        <LoyaltyCardView
          card={{
            salon_id: salon.id,
            salon_slug: salon.slug,
            salon_name: salon.name,
            art_url: salon.loyalty_art_url,
            card_number: 1,
            size: 10,
            bonus_at: 5,
            scratched: 3,
            available: 1,
            next_visit: 4,
            prize: salon.loyalty_prize,
            credit: null,
            rewards: [],
          }}
        />
        <Muted>Fondo propio: imagen horizontal, con tu logo en la mitad de arriba.</Muted>
        <Button
          title={salon.loyalty_art_url ? 'Cambiar fondo' : 'Subir fondo con mi logo'}
          variant="secondary"
          icon="image-outline"
          loading={saving === 'art'}
          onPress={() =>
            save('art', async () => {
              const url = await pickAndUpload(salon.id, [17, 11]);
              return url ? { loyalty_art_url: url } : null;
            })
          }
        />
        {salon.loyalty_art_url ? (
          <Button
            title="Quitar fondo"
            variant="ghost"
            onPress={() => save('art', async () => ({ loyalty_art_url: null }))}
          />
        ) : null}
      </View>
    </View>
  );
}
