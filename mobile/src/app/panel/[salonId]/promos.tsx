import { router, Stack, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback } from 'react';
import { FlatList, Pressable, View } from 'react-native';

import { colors, space } from '@/components/theme';
import { Badge, Body, Button, Card, EmptyState, ErrorState, Loading, Muted } from '@/components/ui';
import { get } from '@/lib/api';
import { formatWeekdays } from '@/lib/format';
import type { Promotion } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

function fmt(d: string | null) {
  if (!d) return null;
  const [, m, day] = d.split('-');
  return `${Number(day)}/${Number(m)}`;
}

export default function Promos() {
  const { salonId } = useLocalSearchParams<{ salonId: string }>();
  const { data, error, loading, reload } = useRequest(
    () => get<Promotion[]>(`/owner/salons/${salonId}/promotions`),
    [salonId],
  );
  useFocusEffect(useCallback(() => reload(), [reload]));
  if (loading && !data) return <Loading />;
  if (error && !data) return <ErrorState message={error} onRetry={reload} />;

  return (
    <View style={{ flex: 1, backgroundColor: colors.background }}>
      <Stack.Screen options={{ title: 'Promos' }} />
      <FlatList
        contentContainerStyle={{ padding: space.lg, gap: space.md, flexGrow: 1 }}
        data={data ?? []}
        keyExtractor={(p) => p.id}
        ListEmptyComponent={
          <EmptyState
            icon="megaphone-outline"
            title="Sin promos"
            text="Atraé clientes con descuentos por día o servicio."
          />
        }
        renderItem={({ item }) => {
          const from = fmt(item.starts_on);
          const to = fmt(item.ends_on);
          return (
            <Pressable onPress={() => router.push(`/panel/${salonId}/promo?id=${item.id}`)}>
              <Card style={{ gap: 2, opacity: item.is_active ? 1 : 0.55 }}>
                <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: space.sm }}>
                  <Body style={{ fontWeight: '600', flex: 1 }}>{item.title}</Body>
                  {item.discount_percent ? (
                    <Badge label={`-${item.discount_percent}%`} tone="accent" />
                  ) : null}
                </View>
                <Muted>
                  {from || to ? `${from ?? 'hoy'} → ${to ?? 'sin fin'}` : 'Sin fecha de fin'}
                  {item.weekdays.length ? ` · ${formatWeekdays(item.weekdays)}` : ''}
                  {item.discount_percent && !item.auto_apply ? ' · solo aviso' : ''}
                  {item.is_active ? '' : ' · pausada'}
                </Muted>
              </Card>
            </Pressable>
          );
        }}
      />
      <View style={{ padding: space.lg }}>
        <Button title="Nueva promo" icon="add" onPress={() => router.push(`/panel/${salonId}/promo`)} />
      </View>
    </View>
  );
}
