import { Manrope_300Light } from '@expo-google-fonts/manrope/300Light';
import { Manrope_400Regular } from '@expo-google-fonts/manrope/400Regular';
import { Manrope_500Medium } from '@expo-google-fonts/manrope/500Medium';
import { Manrope_600SemiBold } from '@expo-google-fonts/manrope/600SemiBold';
import { Manrope_700Bold } from '@expo-google-fonts/manrope/700Bold';
import { useFonts } from 'expo-font';
import { DefaultTheme, router, Stack, ThemeProvider } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';

import { ScreenFrame } from '@/components/screen';
import { colors } from '@/components/theme';
import { AuthProvider } from '@/lib/auth';
import { useNotificationRouting } from '@/lib/notification-routing';

void SplashScreen.preventAutoHideAsync();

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
  const [loaded, error] = useFonts({
    Manrope_300Light,
    Manrope_400Regular,
    Manrope_500Medium,
    Manrope_600SemiBold,
    Manrope_700Bold,
  });
  const ready = loaded || !!error; // si la letra falla, se usa la del sistema
  useEffect(() => {
    if (ready) void SplashScreen.hideAsync();
  }, [ready]);
  if (!ready) return null;
  return <App />;
}

function App() {
  useNotificationRouting();
  return (
    <AuthProvider>
      <ThemeProvider value={theme}>
        <StatusBar style="dark" />
        <Stack
          screenOptions={{ headerShown: false }}
          screenLayout={({ route, navigation, options, children }) =>
            route.name === '(tabs)' ? (
              <>{children}</>
            ) : (
              // Si se entró por un enlace no hay pantalla anterior: volver lleva al inicio.
              <ScreenFrame
                title={typeof options.headerTitle === 'string' ? options.headerTitle : options.title}
                modal={options.presentation === 'modal'}
                onBack={() => (navigation.canGoBack() ? navigation.goBack() : router.replace('/'))}>
                {children}
              </ScreenFrame>
            )
          }>
          <Stack.Screen name="(tabs)" />
          <Stack.Screen name="salon/[slug]" options={{ headerTitle: '' }} />
          <Stack.Screen name="reservar/[slug]/[serviceId]" options={{ title: 'Reservar turno' }} />
          <Stack.Screen name="login" options={{ title: 'Ingresar', presentation: 'modal' }} />
          <Stack.Screen name="registro" options={{ title: 'Crear cuenta', presentation: 'modal' }} />
          <Stack.Screen name="recuperar" options={{ title: 'Recuperar contraseña', presentation: 'modal' }} />
          <Stack.Screen name="administracion" options={{ title: 'Salones' }} />
          <Stack.Screen name="eliminar-cuenta" options={{ title: 'Eliminar cuenta' }} />
        </Stack>
      </ThemeProvider>
    </AuthProvider>
  );
}
