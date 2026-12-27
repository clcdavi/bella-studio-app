import { Ionicons } from '@expo/vector-icons';
import { Tabs } from 'expo-router/tabs';
import type { ColorValue } from 'react-native';

import { ScreenFrame } from '@/components/screen';
import { TabBar } from '@/components/tab-bar';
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
      tabBar={(props) => <TabBar {...props} hidden={isOwner ? [] : ['mi-salon']} />}
      screenOptions={{ headerShown: false }}
      screenLayout={({ route, options, children }) => (
        <ScreenFrame title={options.title} header={route.name !== 'index'}>
          {children}
        </ScreenFrame>
      )}>
      <Tabs.Screen name="index" options={{ title: 'Explorar', tabBarIcon: icon('compass-outline') }} />
      <Tabs.Screen name="turnos" options={{ title: 'Mis turnos', tabBarIcon: icon('calendar-outline') }} />
      <Tabs.Screen name="tarjeta" options={{ title: 'Mi tarjeta', tabBarIcon: icon('gift-outline') }} />
      <Tabs.Screen
        name="mi-salon"
        options={{
          title: 'Mi salón',
          tabBarIcon: icon('storefront-outline'),
          href: isOwner ? undefined : null,
        }}
      />
      <Tabs.Screen name="cuenta" options={{ title: 'Cuenta', tabBarIcon: icon('person-outline') }} />
    </Tabs>
  );
}
