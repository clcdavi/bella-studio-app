import { router, Stack, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback } from 'react';
import { FlatList, Pressable, View } from 'react-native';

import { colors, space } from '@/components/theme';
import { Badge, Body, Button, Card, EmptyState, ErrorState, Loading, Muted } from '@/components/ui';
import { get } from '@/lib/api';
import type { OwnerStaff } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

const DAYS = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];

export function summarizeSchedule(staff: OwnerStaff): string {
  const days = [...new Set(staff.schedule.map((b) => b.weekday))].sort();
  if (!days.length) return 'Sin horarios';
  return days.map((d) => DAYS[d]).join(' · ');
}

export default function Team() {
  const { salonId } = useLocalSearchParams<{ salonId: string }>();
  const { data, error, loading, reload } = useRequest(
    () => get<OwnerStaff[]>(`/owner/salons/${salonId}/staff`),
    [salonId],
  );
  useFocusEffect(useCallback(() => reload(), [reload]));
  if (loading && !data) return <Loading />;
  if (error && !data) return <ErrorState message={error} onRetry={reload} />;

  return (
    <View style={{ flex: 1, backgroundColor: colors.background }}>
      <Stack.Screen options={{ title: 'Equipo y horarios' }} />
      <FlatList
        contentContainerStyle={{ padding: space.lg, gap: space.md, flexGrow: 1 }}
        data={data ?? []}
        keyExtractor={(s) => s.id}
        ListEmptyComponent={
          <EmptyState
            icon="people-outline"
            title="Sin profesionales"
            text="Sumá a quien atiende (puede ser solo vos) con sus horarios."
          />
        }
        renderItem={({ item }) => (
          <Pressable onPress={() => router.push(`/panel/${salonId}/profesional?id=${item.id}`)}>
            <Card style={{ gap: 2, opacity: item.is_active ? 1 : 0.55 }}>
              <Body style={{ fontWeight: '600' }}>{item.name}</Body>
              <Muted>{summarizeSchedule(item)}</Muted>
              <Muted>
                {item.service_ids.length} servicio{item.service_ids.length === 1 ? '' : 's'}
              </Muted>
              {!item.is_active ? <Badge label="Inactiva" tone="warning" /> : null}
            </Card>
          </Pressable>
        )}
      />
      <View style={{ padding: space.lg }}>
        <Button
          title="Sumar profesional"
          icon="person-add-outline"
          onPress={() => router.push(`/panel/${salonId}/profesional`)}
        />
      </View>
    </View>
  );
}
