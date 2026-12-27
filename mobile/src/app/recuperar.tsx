import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView } from 'react-native';

import { colors, space } from '@/components/theme';
import { Body, Button, Field, Muted } from '@/components/ui';
import { post } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { errMsg } from '@/lib/notify';

export default function ResetPassword() {
  const params = useLocalSearchParams<{ email?: string }>();
  const { resetPassword } = useAuth();
  const [email, setEmail] = useState(params.email ?? '');
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function run(action: () => Promise<void>) {
    setError(null);
    setLoading(true);
    try {
      await action();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }

  const sendCode = () =>
    run(async () => {
      await post('/auth/password/forgot', { email: email.trim() });
      setCode('');
      setSent(true);
    });

  function submit() {
    if (code.length !== 6) return setError('El código tiene 6 números');
    if (password.length < 8) return setError('La contraseña necesita al menos 8 caracteres');
    void run(async () => {
      await resetPassword(email.trim(), code, password);
      router.dismissTo('/cuenta');
    });
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView
        style={{ backgroundColor: colors.background }}
        contentContainerStyle={{ padding: space.lg }}
        keyboardShouldPersistTaps="handled">
        <Body style={{ marginBottom: space.lg }}>
          {sent
            ? `Si ${email.trim()} tiene cuenta, te enviamos un código. Vence en 15 minutos. Mirá también en spam.`
            : 'Te enviamos un código por email para elegir otra contraseña.'}
        </Body>
        {sent ? (
          <>
            <Field
              label="Código"
              value={code}
              onChangeText={(v) => setCode(v.replace(/\D/g, '').slice(0, 6))}
              keyboardType="number-pad"
              autoComplete="one-time-code"
              textContentType="oneTimeCode"
            />
            <Field
              label="Contraseña nueva"
              value={password}
              onChangeText={setPassword}
              secureTextEntry
              autoComplete="new-password"
              onSubmitEditing={submit}
            />
          </>
        ) : (
          <Field
            label="Email"
            value={email}
            onChangeText={setEmail}
            autoCapitalize="none"
            keyboardType="email-address"
            autoComplete="email"
            onSubmitEditing={sendCode}
          />
        )}
        {error ? <Muted style={{ color: colors.danger, marginBottom: space.md }}>{error}</Muted> : null}
        {sent ? (
          <>
            <Button
              title="Cambiar contraseña"
              loading={loading}
              disabled={!code || !password}
              onPress={submit}
            />
            <Button
              title="Usar otro email o pedir otro código"
              variant="ghost"
              disabled={loading}
              style={{ marginTop: space.sm }}
              onPress={() => {
                setError(null);
                setSent(false);
              }}
            />
          </>
        ) : (
          <Button title="Enviar código" loading={loading} disabled={!email.trim()} onPress={sendCode} />
        )}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
