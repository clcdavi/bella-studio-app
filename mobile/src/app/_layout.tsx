import { DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { colors } from '@/components/theme';
import { AuthProvider } from '@/lib/auth';
import { useNotificationRouting } from '@/lib/notification-routing';

const theme = {
  ...DefaultTheme,
  colors: {
    ...DefaultTheme.colors,
    primary: colors.primary,
    background: colors.background,
    card: colors.surface,
    text: colors.text,
    border: colors.border,
  },
};

export default function RootLayout() {
  useNotificationRouting();
  return (
    <AuthProvider>
      <ThemeProvider value={theme}>
        <StatusBar style="dark" />
        <Stack
          screenOptions={{
            headerTintColor: colors.primary,
            headerTitleStyle: { color: colors.text },
            headerBackButtonDisplayMode: 'minimal',
          }}>
          <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
          <Stack.Screen name="salon/[slug]" options={{ title: '' }} />
          <Stack.Screen name="reservar/[slug]/[serviceId]" options={{ title: 'Reservar turno' }} />
          <Stack.Screen name="login" options={{ title: 'Ingresar', presentation: 'modal' }} />
          <Stack.Screen name="registro" options={{ title: 'Crear cuenta', presentation: 'modal' }} />
          <Stack.Screen name="recuperar" options={{ title: 'Recuperar contraseña', presentation: 'modal' }} />
          <Stack.Screen name="eliminar-cuenta" options={{ title: 'Eliminar cuenta' }} />
        </Stack>
      </ThemeProvider>
    </AuthProvider>
  );
}
