import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ScrollView, View } from 'react-native';

import { useTabBarSpace } from '@/components/tab-bar';
import { space } from '@/components/theme';
import {
  Badge,
  Button,
  Card,
  Divider,
  EmptyState,
  ErrorState,
  Field,
  Loading,
  MenuRow,
  Muted,
  Subtitle,
  SwitchRow,
} from '@/components/ui';
import { get, patch, post } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { errMsg, notify } from '@/lib/notify';
import type { OwnerSalon } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

export default function MySalon() {
  const { user } = useAuth();
  const { data, error, loading, reload, setData } = useRequest(
    () => (user ? get<OwnerSalon[]>('/owner/salons') : Promise.resolve([])),
    [user?.id],
  );
  useFocusEffect(useCallback(() => reload(), [reload]));

  if (!user) return <EmptyState icon="storefront-outline" title="Ingresá con tu cuenta de salón" />;
  if (loading && !data) return <Loading />;
  if (error && !data) return <ErrorState message={error} onRetry={reload} />;
  const salon = data?.[0];
  if (!salon) return <CreateSalon onCreated={(s) => setData([s])} />;
  return <Dashboard salon={salon} onChange={(s) => setData([s, ...(data ?? []).slice(1)])} />;
}

function CreateSalon({ onCreated }: { onCreated: (s: OwnerSalon) => void }) {
  const [name, setName] = useState('');
  const tabBarSpace = useTabBarSpace();
  const [loading, setLoading] = useState(false);
  async function create() {
    setLoading(true);
    try {
      onCreated(
        await post<OwnerSalon>('/owner/salons', {
          name: name.trim(),
          city: 'San Fernando',
          province: 'Buenos Aires',
        }),
      );
    } catch (e) {
      notify('No se pudo crear', errMsg(e));
    } finally {
      setLoading(false);
    }
  }
  return (
    <ScrollView contentContainerStyle={{ padding: space.lg, paddingBottom: tabBarSpace, gap: space.lg }}>
      <View style={{ gap: space.xs }}>
        <Subtitle>Sumá tu salón a Bella Studio</Subtitle>
        <Muted>Cargá tus servicios y empezá a recibir turnos. Podés completar el resto después.</Muted>
      </View>
      <Field
        label="Nombre del salón"
        value={name}
        onChangeText={setName}
        placeholder="Ej: Bella Uñas San Fernando"
      />
      <Button title="Crear salón" disabled={name.trim().length < 2} loading={loading} onPress={create} />
    </ScrollView>
  );
}

function Dashboard({ salon, onChange }: { salon: OwnerSalon; onChange: (s: OwnerSalon) => void }) {
  const [saving, setSaving] = useState(false);
  const base = `/panel/${salon.id}` as const;
  const tabBarSpace = useTabBarSpace();

  async function togglePublish(value: boolean) {
    setSaving(true);
    try {
      onChange(await patch<OwnerSalon>(`/owner/salons/${salon.id}`, { is_published: value }));
    } catch (e) {
      notify('No se pudo publicar', errMsg(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <ScrollView contentContainerStyle={{ padding: space.lg, paddingBottom: tabBarSpace, gap: space.lg }}>
      <Card style={{ gap: space.sm }}>
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
          <Subtitle style={{ flex: 1 }}>{salon.name}</Subtitle>
          <Badge
            label={salon.is_published ? 'Publicado' : 'Borrador'}
            tone={salon.is_published ? 'success' : 'warning'}
          />
        </View>
        <SwitchRow
          label="Visible para clientes"
          hint={saving ? 'Guardando…' : 'Necesitás al menos un servicio activo.'}
          value={salon.is_published}
          onChange={togglePublish}
        />
        {salon.is_published ? (
          <Button
            title="Ver como cliente"
            variant="secondary"
            icon="eye-outline"
            onPress={() => router.push(`/salon/${salon.slug}`)}
          />
        ) : null}
      </Card>

      <Card style={{ paddingVertical: space.xs }}>
        <MenuRow
          icon="calendar-outline"
          label="Agenda"
          hint="Turnos del día, señas y asistencia"
          onPress={() => router.push(`${base}/agenda`)}
        />
        <Divider />
        <MenuRow
          icon="pricetags-outline"
          label="Servicios"
          hint="Precios, duración, seña y fotos"
          onPress={() => router.push(`${base}/servicios`)}
        />
        <Divider />
        <MenuRow
          icon="people-outline"
          label="Equipo y horarios"
          hint="Quién atiende y cuándo"
          onPress={() => router.push(`${base}/equipo`)}
        />
        <Divider />
        <MenuRow icon="megaphone-outline" label="Promos" onPress={() => router.push(`${base}/promos`)} />
        <Divider />
        <MenuRow
          icon="gift-outline"
          label="Tarjeta de premios"
          hint="Tus clientas raspan un círculo por visita"
          onPress={() => router.push(`${base}/premios`)}
        />
        <Divider />
        <MenuRow
          icon="card-outline"
          label="Cobro de señas"
          hint="Vinculá Mercado Pago"
          onPress={() => router.push(`${base}/pagos`)}
        />
        <Divider />
        <MenuRow
          icon="sync-outline"
          label="Bella Studio Gestión"
          hint="Sincronizá turnos con tu sistema"
          onPress={() => router.push(`${base}/gestion`)}
        />
        <Divider />
        <MenuRow
          icon="storefront-outline"
          label="Perfil y contacto"
          hint="Fotos, dirección, WhatsApp, seña"
          onPress={() => router.push(`${base}/perfil`)}
        />
        <Divider />
        <MenuRow
          icon="eye-outline"
          label="Qué ven los clientes"
          hint="Mostrá u ocultá cada dato"
          onPress={() => router.push(`${base}/visibilidad`)}
        />
      </Card>
    </ScrollView>
  );
}
