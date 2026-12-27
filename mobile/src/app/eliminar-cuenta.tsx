import { router } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, View } from 'react-native';

import { colors, space } from '@/components/theme';
import { Body, Button, Card, EmptyState, Field, Loading, Muted, Subtitle } from '@/components/ui';
import { useAuth } from '@/lib/auth';
import { confirmAsync, errMsg } from '@/lib/notify';

const CLIENT_ITEMS = [
  'Borramos tu nombre, email, celular y notas.',
  'Cancelamos tus turnos futuros. Fuera de plazo, la seña no se devuelve.',
  'Perdés tus premios y saldos de fidelidad.',
];
const OWNER_ITEMS = [
  'Tu salón deja de verse en la app.',
  'Borramos contacto, fotos, promos y vínculos con Mercado Pago y Gestión.',
  'Con turnos de clientas por atender, primero tenés que atenderlos o cancelarlos.',
];
const KEPT =
  'Turnos y pagos pasados quedan sin tus datos personales. Las copias de seguridad se borran en 14 días.';

/** También es la página web que piden las tiendas para solicitar la baja (/eliminar-cuenta). */
export default function DeleteAccount() {
  const { user, loading, deleteAccount } = useAuth();
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [done, setDone] = useState(false);

  async function submit() {
    setError(null);
    if (!(await confirmAsync('¿Eliminar tu cuenta?', 'No se puede deshacer.', 'Eliminar'))) return;
    setDeleting(true);
    try {
      await deleteAccount(password);
      setDone(true);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setDeleting(false);
    }
  }

  if (loading) return <Loading />;
  if (done)
    return (
      <View style={{ flex: 1, backgroundColor: colors.background }}>
        <EmptyState icon="checkmark-circle-outline" title="Cuenta eliminada" text="Borramos tus datos." />
        <View style={{ padding: space.lg }}>
          <Button title="Volver al inicio" onPress={() => router.dismissTo('/')} />
        </View>
      </View>
    );

  const items = user?.role === 'owner' ? [...CLIENT_ITEMS, ...OWNER_ITEMS] : CLIENT_ITEMS;
  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView
        style={{ backgroundColor: colors.background }}
        contentContainerStyle={{ padding: space.lg, gap: space.lg }}
        keyboardShouldPersistTaps="handled">
        <Card style={{ gap: space.sm }}>
          <Subtitle>Qué pasa al eliminar tu cuenta</Subtitle>
          {items.map((item) => (
            <Body key={item}>• {item}</Body>
          ))}
          {user ? null : (
            <>
              <Subtitle>Si tenés un salón</Subtitle>
              {OWNER_ITEMS.map((item) => (
                <Body key={item}>• {item}</Body>
              ))}
            </>
          )}
          <Muted>{KEPT}</Muted>
        </Card>
        {user ? (
          <View>
            <Muted style={{ marginBottom: space.md }}>Cuenta: {user.email}</Muted>
            <Field
              label="Contraseña"
              value={password}
              onChangeText={setPassword}
              secureTextEntry
              autoComplete="current-password"
            />
            {error ? <Muted style={{ color: colors.danger, marginBottom: space.md }}>{error}</Muted> : null}
            <Button
              title="Eliminar mi cuenta"
              variant="danger"
              loading={deleting}
              disabled={!password}
              onPress={submit}
            />
          </View>
        ) : (
          <Button title="Ingresar para eliminar" onPress={() => router.push('/login')} />
        )}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
