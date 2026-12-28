import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ScrollView, View } from 'react-native';

import { useTabBarSpace } from '@/components/tab-bar';
import { colors, space } from '@/components/theme';
import {
  Badge,
  Button,
  Card,
  Chip,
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
import type { OwnerSalon, Subscription } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

export default function MySalon() {
  const [selected, setSelected] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const { user } = useAuth();
  const { data, error, loading, reload, setData } = useRequest(
    () => (user ? get<OwnerSalon[]>('/owner/salons') : Promise.resolve([])),
    [user?.id],
  );
  useFocusEffect(useCallback(() => reload(), [reload]));

  if (!user) return <EmptyState icon="storefront-outline" title="Ingresá con tu cuenta de salón" />;
  if (loading && !data) return <Loading />;
  if (error && !data) return <ErrorState message={error} onRetry={reload} />;
  const salons = data ?? [];
  const salon = salons.find((s) => s.id === selected) ?? salons[0];
  if (!salon || adding)
    return (
      <CreateSalon
        onCancel={salon ? () => setAdding(false) : undefined}
        onCreated={(s) => {
          setData([...salons, s]);
          setSelected(s.id);
          setAdding(false);
        }}
      />
    );
  return (
    <Dashboard
      key={salon.id}
      salon={salon}
      salons={salons}
      onSelect={setSelected}
      onAdd={() => setAdding(true)}
      onChange={(s) => setData(salons.map((x) => (x.id === s.id ? s : x)))}
    />
  );
}

function CreateSalon({ onCreated, onCancel }: { onCreated: (s: OwnerSalon) => void; onCancel?: () => void }) {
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
      {onCancel ? <Button title="Volver" variant="ghost" onPress={onCancel} /> : null}
    </ScrollView>
  );
}

function Dashboard({
  salon,
  salons,
  onSelect,
  onAdd,
  onChange,
}: {
  salon: OwnerSalon;
  salons: OwnerSalon[];
  onSelect: (id: string) => void;
  onAdd: () => void;
  onChange: (s: OwnerSalon) => void;
}) {
  const [saving, setSaving] = useState(false);
  const base = `/panel/${salon.id}` as const;
  const tabBarSpace = useTabBarSpace();
  // Si falla no bloquea el panel: solo no se muestra la fila.
  const { data: sub, reload: reloadSub } = useRequest(
    () => get<Subscription>(`/owner/salons/${salon.id}/subscription`),
    [salon.id, salon.is_published],
  );
  useFocusEffect(useCallback(() => reloadSub(), [reloadSub]));
  const suspended = salon.review_status === 'suspended';
  const waiting = salon.is_published && salon.review_status === 'pending';
  const expired = !suspended && !waiting && salon.is_published && !!sub?.expired;
  const visible = salon.is_published && !suspended && !waiting && !expired;
  const status: { label: string; tone: 'success' | 'warning' | 'danger' } = suspended
    ? { label: 'Suspendido', tone: 'danger' }
    : waiting
      ? { label: 'En revisión', tone: 'warning' }
      : expired
        ? { label: 'Vencido', tone: 'danger' }
        : salon.is_published
          ? { label: 'Publicado', tone: 'success' }
          : { label: 'Borrador', tone: 'warning' };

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
      {salons.length > 1 ? (
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          style={{ flexGrow: 0 }}
          contentContainerStyle={{ gap: space.sm }}>
          {salons.map((x) => (
            <Chip key={x.id} label={x.name} selected={x.id === salon.id} onPress={() => onSelect(x.id)} />
          ))}
        </ScrollView>
      ) : null}
      <Card style={{ gap: space.sm }}>
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
          <Subtitle style={{ flex: 1 }}>{salon.name}</Subtitle>
          <Badge label={status.label} tone={status.tone} />
        </View>
        <SwitchRow
          label="Visible para clientes"
          hint={saving ? 'Guardando…' : 'Necesitás un servicio y una profesional con horarios.'}
          value={salon.is_published}
          onChange={togglePublish}
        />
        {suspended ? (
          <Muted style={{ color: colors.danger }}>
            Bella Studio suspendió tu salón: las clientas no lo ven ni pueden reservar. Motivo:{' '}
            {salon.review_note}
          </Muted>
        ) : null}
        {waiting ? <Muted>Lo estamos revisando. Te avisamos cuando se vea en la app.</Muted> : null}
        {expired ? (
          <Muted style={{ color: colors.danger }}>
            Tu suscripción venció: las clientas no ven el salón ni pueden reservar.
          </Muted>
        ) : null}
        {visible ? (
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
          hint="Turnos, feriados y vacaciones"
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
        {sub?.enabled ? (
          <>
            <Divider />
            <MenuRow
              icon="ribbon-outline"
              label="Suscripción"
              hint="Estado y vencimiento"
              onPress={() => router.push(`${base}/suscripcion`)}
            />
          </>
        ) : null}
      </Card>
      <Button title="Agregar otro salón" variant="ghost" icon="add" onPress={onAdd} />
    </ScrollView>
  );
}
