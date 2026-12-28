import { router } from 'expo-router';
import { useState } from 'react';
import { ScrollView, View } from 'react-native';

import { Avatar } from '@/components/photo';
import { useTabBarSpace } from '@/components/tab-bar';
import { space } from '@/components/theme';
import { Body, Button, Card, EmptyState, Loading, MenuRow, Muted, Subtitle } from '@/components/ui';
import { useAuth } from '@/lib/auth';
import { errMsg, notify } from '@/lib/notify';

const ROLE_LABEL = { client: 'Cuenta de cliente', owner: 'Cuenta de salón', admin: 'Administración' };

export default function Account() {
  const { user, loading, logout, becomeOwner } = useAuth();
  const [joining, setJoining] = useState(false);
  const tabBarSpace = useTabBarSpace();
  if (loading) return <Loading />;
  if (!user)
    return (
      <View style={{ flex: 1 }}>
        <EmptyState
          icon="person-circle-outline"
          title="Bienvenida a Bella Studio App"
          text="Reservá tus turnos de belleza en zona norte."
        />
        <View style={{ padding: space.lg, paddingBottom: tabBarSpace, gap: space.sm }}>
          <Button title="Ingresar" onPress={() => router.push('/login')} />
          <Button title="Crear cuenta" variant="secondary" onPress={() => router.push('/registro')} />
        </View>
      </View>
    );

  async function addSalon() {
    setJoining(true);
    try {
      await becomeOwner();
      router.push('/mi-salon');
    } catch (e) {
      notify('No se pudo continuar', errMsg(e));
    } finally {
      setJoining(false);
    }
  }

  return (
    <ScrollView contentContainerStyle={{ padding: space.lg, paddingBottom: tabBarSpace, gap: space.lg }}>
      <Card style={{ flexDirection: 'row', alignItems: 'center', gap: space.lg }}>
        <Avatar uri={null} name={user.full_name} size={60} />
        <View style={{ flex: 1, gap: 2 }}>
          <Subtitle>{user.full_name}</Subtitle>
          <Body>{user.email}</Body>
          {user.phone ? <Muted>{user.phone}</Muted> : null}
          <Muted>{ROLE_LABEL[user.role]}</Muted>
        </View>
      </Card>
      {user.role === 'admin' ? (
        <Card style={{ paddingVertical: space.xs }}>
          <MenuRow
            icon="shield-checkmark-outline"
            label="Administrar salones"
            hint="Aprobar, suspender y buscar"
            onPress={() => router.push('/administracion')}
          />
        </Card>
      ) : null}
      {user.role === 'client' ? (
        <Card style={{ gap: space.md }}>
          <View style={{ gap: space.xs }}>
            <Subtitle>¿Tenés un salón?</Subtitle>
            <Muted>Sumalo con esta misma cuenta. Tus turnos quedan igual.</Muted>
          </View>
          <Button title="Sumar mi salón" variant="secondary" loading={joining} onPress={addSalon} />
        </Card>
      ) : null}
      <Button title="Cerrar sesión" variant="danger" onPress={logout} />
      <Button title="Eliminar cuenta" variant="ghost" onPress={() => router.push('/eliminar-cuenta')} />
    </ScrollView>
  );
}
