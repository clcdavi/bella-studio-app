import { router, Stack, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback } from 'react';
import { FlatList, Pressable, View } from 'react-native';

import { colors, space } from '@/components/theme';
import { Badge, Body, Button, Card, EmptyState, ErrorState, Loading, Muted } from '@/components/ui';
import { get } from '@/lib/api';
import { formatDuration, formatMoney } from '@/lib/format';
import type { OwnerService } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

export default function Services() {
  const { salonId } = useLocalSearchParams<{ salonId: string }>();
  const { data, error, loading, reload } = useRequest(
    () => get<OwnerService[]>(`/owner/salons/${salonId}/services`),
    [salonId],
  );
  useFocusEffect(useCallback(() => reload(), [reload]));
  if (loading && !data) return <Loading />;
  if (error && !data) return <ErrorState message={error} onRetry={reload} />;

  return (
    <View style={{ flex: 1, backgroundColor: colors.background }}>
      <Stack.Screen options={{ title: 'Servicios' }} />
      <FlatList
        contentContainerStyle={{ padding: space.lg, gap: space.md, flexGrow: 1 }}
        data={data ?? []}
        keyExtractor={(s) => s.id}
        ListEmptyComponent={
          <EmptyState
            icon="pricetags-outline"
            title="Sin servicios"
            text="Cargá tu primer servicio para publicar el salón."
          />
        }
        renderItem={({ item }) => (
          <Pressable onPress={() => router.push(`/panel/${salonId}/servicio?id=${item.id}`)}>
            <Card style={{ gap: 2, opacity: item.is_active ? 1 : 0.55 }}>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: space.sm }}>
                <Body style={{ fontWeight: '600', flex: 1 }}>{item.name}</Body>
                <Body style={{ fontWeight: '700' }}>{formatMoney(item.price_cents)}</Body>
              </View>
              <Muted>
                {formatDuration(item.duration_minutes)}
                {item.category ? ` · ${item.category}` : ''}
                {` · ${item.photos.length} foto${item.photos.length === 1 ? '' : 's'}`}
              </Muted>
              {!item.is_active ? <Badge label="Pausado" tone="warning" /> : null}
            </Card>
          </Pressable>
        )}
      />
      <View style={{ padding: space.lg }}>
        <Button title="Nuevo servicio" icon="add" onPress={() => router.push(`/panel/${salonId}/servicio`)} />
      </View>
    </View>
  );
}
