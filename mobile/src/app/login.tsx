import { router } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView } from 'react-native';

import { colors, space } from '@/components/theme';
import { Button, Field, Muted } from '@/components/ui';
import { useAuth } from '@/lib/auth';

export default function Login() {
  const { login } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function submit() {
    setError(null);
    setLoading(true);
    try {
      await login(email.trim(), password);
      router.back();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Error');
    } finally {
      setLoading(false);
    }
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView
        style={{ backgroundColor: colors.background }}
        contentContainerStyle={{ padding: space.lg }}>
        <Field
          label="Email"
          value={email}
          onChangeText={setEmail}
          autoCapitalize="none"
          keyboardType="email-address"
          autoComplete="email"
        />
        <Field
          label="Contraseña"
          value={password}
          onChangeText={setPassword}
          secureTextEntry
          autoComplete="password"
          onSubmitEditing={submit}
        />
        {error ? <Muted style={{ color: colors.danger, marginBottom: space.md }}>{error}</Muted> : null}
        <Button title="Ingresar" loading={loading} disabled={!email || !password} onPress={submit} />
        <Button
          title="Olvidé mi contraseña"
          variant="ghost"
          style={{ marginTop: space.sm }}
          onPress={() => router.push({ pathname: '/recuperar', params: { email: email.trim() } })}
        />
        <Button
          title="No tengo cuenta"
          variant="ghost"
          style={{ marginTop: space.sm }}
          onPress={() => router.replace('/registro')}
        />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
