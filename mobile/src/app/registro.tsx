import { router } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, View } from 'react-native';

import { colors, space } from '@/components/theme';
import { Body, Button, Chip, Field, Muted } from '@/components/ui';
import { useAuth } from '@/lib/auth';
import type { Role } from '@/lib/types';

export default function Register() {
  const { register } = useAuth();
  const [form, setForm] = useState({ full_name: '', email: '', phone: '', password: '' });
  const [role, setRole] = useState<Role>('client');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const set = (k: keyof typeof form) => (v: string) => setForm((f) => ({ ...f, [k]: v }));

  async function submit() {
    setError(null);
    if (form.password.length < 8) return setError('La contraseña necesita al menos 8 caracteres');
    setLoading(true);
    try {
      await register({
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        phone: form.phone.trim() || undefined,
        password: form.password,
        role,
      });
      router.back();
      if (role === 'owner') router.push('/mi-salon');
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
        <Body style={{ fontWeight: '600', marginBottom: space.sm }}>¿Cómo vas a usar Bella Studio?</Body>
        <View style={{ flexDirection: 'row', gap: space.sm, marginBottom: space.lg }}>
          <Chip label="Quiero reservar" selected={role === 'client'} onPress={() => setRole('client')} />
          <Chip label="Tengo un salón" selected={role === 'owner'} onPress={() => setRole('owner')} />
        </View>
        <Field
          label="Nombre y apellido"
          value={form.full_name}
          onChangeText={set('full_name')}
          autoComplete="name"
        />
        <Field
          label="Email"
          value={form.email}
          onChangeText={set('email')}
          autoCapitalize="none"
          keyboardType="email-address"
          autoComplete="email"
        />
        <Field
          label="Celular (opcional)"
          value={form.phone}
          onChangeText={set('phone')}
          keyboardType="phone-pad"
          autoComplete="tel"
          placeholder="11 5555-5555"
        />
        <Field
          label="Contraseña"
          value={form.password}
          onChangeText={set('password')}
          secureTextEntry
          autoComplete="new-password"
        />
        {error ? <Muted style={{ color: colors.danger, marginBottom: space.md }}>{error}</Muted> : null}
        <Button
          title="Crear cuenta"
          loading={loading}
          disabled={!form.full_name || !form.email || !form.password}
          onPress={submit}
        />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
