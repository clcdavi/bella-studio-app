import { router } from 'expo-router';
import { ScrollView, View } from 'react-native';

import { Avatar } from '@/components/photo';
import { useTabBarSpace } from '@/components/tab-bar';
import { space } from '@/components/theme';
import { Body, Button, Card, EmptyState, Loading, Muted, Subtitle } from '@/components/ui';
import { useAuth } from '@/lib/auth';

export default function Account() {
  const { user, loading, logout } = useAuth();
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
  return (
    <ScrollView contentContainerStyle={{ padding: space.lg, paddingBottom: tabBarSpace, gap: space.lg }}>
      <Card style={{ flexDirection: 'row', alignItems: 'center', gap: space.lg }}>
        <Avatar uri={null} name={user.full_name} size={60} />
        <View style={{ flex: 1, gap: 2 }}>
          <Subtitle>{user.full_name}</Subtitle>
          <Body>{user.email}</Body>
          {user.phone ? <Muted>{user.phone}</Muted> : null}
          <Muted>{user.role === 'owner' ? 'Cuenta de salón' : 'Cuenta de cliente'}</Muted>
        </View>
      </Card>
      <Button title="Cerrar sesión" variant="danger" onPress={logout} />
      <Button title="Eliminar cuenta" variant="ghost" onPress={() => router.push('/eliminar-cuenta')} />
    </ScrollView>
  );
}
