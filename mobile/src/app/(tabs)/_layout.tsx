import { Ionicons } from '@expo/vector-icons';
import { Tabs } from 'expo-router/tabs';
import type { ColorValue } from 'react-native';

import { colors } from '@/components/theme';
import { useAuth } from '@/lib/auth';

type IconName = keyof typeof Ionicons.glyphMap;

function icon(name: IconName) {
  function TabIcon({ color, size }: { color: ColorValue; size: number }) {
    return <Ionicons name={name} color={color as string} size={size} />;
  }
  return TabIcon;
}

export default function TabsLayout() {
  const { user } = useAuth();
  const isOwner = user?.role === 'owner' || user?.role === 'admin';
  return (
    <Tabs
      screenOptions={{
        tabBarActiveTintColor: colors.primary,
        tabBarInactiveTintColor: colors.textMuted,
        headerTitleStyle: { color: colors.text },
      }}>
      <Tabs.Screen
        name="index"
        options={{ title: 'Explorar', headerShown: false, tabBarIcon: icon('search') }}
      />
      <Tabs.Screen name="turnos" options={{ title: 'Mis turnos', tabBarIcon: icon('calendar') }} />
      <Tabs.Screen name="tarjeta" options={{ title: 'Mi tarjeta', tabBarIcon: icon('gift') }} />
      <Tabs.Screen
        name="mi-salon"
        options={{ title: 'Mi salón', tabBarIcon: icon('storefront'), href: isOwner ? undefined : null }}
      />
      <Tabs.Screen name="cuenta" options={{ title: 'Cuenta', tabBarIcon: icon('person-circle') }} />
    </Tabs>
  );
}
