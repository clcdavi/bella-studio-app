import { Stack, useLocalSearchParams } from 'expo-router';
import { ScrollView } from 'react-native';

import { colors, space } from '@/components/theme';
import { Card, Divider, ErrorState, Loading, Muted, SwitchRow } from '@/components/ui';
import { get, put } from '@/lib/api';
import { errMsg, notify } from '@/lib/notify';
import type { OwnerSalon, VisibilityField } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

const FIELDS: { key: VisibilityField; label: string; hint?: string }[] = [
  { key: 'prices', label: 'Precios', hint: 'Si lo ocultás, se muestra "Consultar".' },
  { key: 'whatsapp', label: 'WhatsApp' },
  { key: 'phone', label: 'Teléfono' },
  { key: 'email', label: 'Email' },
  { key: 'instagram', label: 'Instagram' },
  { key: 'address', label: 'Dirección y mapa', hint: 'Oculta también la distancia en búsquedas.' },
  { key: 'staff', label: 'Nombres del equipo', hint: 'Los clientes no podrán elegir profesional.' },
];

export default function Visibility() {
  const { salonId } = useLocalSearchParams<{ salonId: string }>();
  const { data, error, loading, reload, setData } = useRequest(
    () => get<OwnerSalon>(`/owner/salons/${salonId}`),
    [salonId],
  );
  if (loading && !data) return <Loading />;
  if (!data) return <ErrorState message={error ?? 'Error'} onRetry={reload} />;

  async function toggle(key: VisibilityField, value: boolean) {
    const prev = data!;
    setData({ ...prev, visibility: { ...prev.visibility, [key]: value } });
    try {
      setData(await put<OwnerSalon>(`/owner/salons/${salonId}/visibility`, { [key]: value }));
    } catch (e) {
      setData(prev);
      notify('No se pudo guardar', errMsg(e));
    }
  }

  return (
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={{ padding: space.lg, gap: space.md }}>
      <Stack.Screen options={{ title: 'Qué ven los clientes' }} />
      <Muted>Elegí qué datos de tu salón se muestran en la app. Los cambios se guardan al instante.</Muted>
      <Card style={{ paddingVertical: space.xs }}>
        {FIELDS.map((f, i) => (
          <SwitchRowWithDivider key={f.key} first={i === 0}>
            <SwitchRow
              label={f.label}
              hint={f.hint}
              value={data.visibility[f.key] ?? true}
              onChange={(v) => toggle(f.key, v)}
            />
          </SwitchRowWithDivider>
        ))}
      </Card>
    </ScrollView>
  );
}

function SwitchRowWithDivider({ first, children }: { first: boolean; children: React.ReactNode }) {
  return (
    <>
      {first ? null : <Divider />}
      {children}
    </>
  );
}
