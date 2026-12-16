import { Ionicons } from '@expo/vector-icons';
import { Image } from 'expo-image';
import * as Location from 'expo-location';
import { router } from 'expo-router';
import { useState } from 'react';
import { FlatList, Pressable, RefreshControl, StyleSheet, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Wordmark } from '@/components/brand';

import { colors, radius, space } from '@/components/theme';
import { Body, Card, Chip, EmptyState, ErrorState, Loading, Muted, Subtitle } from '@/components/ui';
import { get } from '@/lib/api';
import type { SalonSummary } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

const CATEGORIES = ['uñas', 'pestañas', 'cejas', 'pelo', 'depilación', 'masajes'];

type Coords = { lat: number; lng: number };

export default function Explore() {
  const [q, setQ] = useState('');
  const [submittedQ, setSubmittedQ] = useState('');
  const [category, setCategory] = useState<string | null>(null);
  const [coords, setCoords] = useState<Coords | null>(null);
  const [locError, setLocError] = useState<string | null>(null);
  const insets = useSafeAreaInsets();

  const { data, error, loading, reload } = useRequest(
    () =>
      get<SalonSummary[]>('/salons', {
        q: submittedQ,
        category: category ?? undefined,
        lat: coords?.lat,
        lng: coords?.lng,
        radius_km: coords ? 15 : undefined,
      }),
    [submittedQ, category, coords],
  );

  async function toggleNearby() {
    if (coords) return setCoords(null);
    setLocError(null);
    const { status } = await Location.requestForegroundPermissionsAsync();
    if (status !== 'granted') {
      setLocError('Activá la ubicación para ver salones cerca tuyo.');
      return;
    }
    const pos = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced });
    setCoords({ lat: pos.coords.latitude, lng: pos.coords.longitude });
  }

  const header = (
    <View style={{ gap: space.md, marginBottom: space.md }}>
      <View style={{ gap: space.xs, marginBottom: space.sm }}>
        <Wordmark />
        <Muted style={{ fontSize: 15 }}>Reservá tu turno de belleza en zona norte.</Muted>
      </View>
      <View style={s.search}>
        <Ionicons name="search" size={18} color={colors.textMuted} />
        <TextInput
          value={q}
          onChangeText={setQ}
          onSubmitEditing={() => setSubmittedQ(q.trim())}
          placeholder="Buscar salón o servicio"
          placeholderTextColor={colors.textMuted}
          returnKeyType="search"
          style={s.searchInput}
        />
      </View>
      <FlatList
        horizontal
        showsHorizontalScrollIndicator={false}
        data={['cerca', ...CATEGORIES]}
        keyExtractor={(i) => i}
        contentContainerStyle={{ gap: space.sm }}
        renderItem={({ item }) =>
          item === 'cerca' ? (
            <Chip label="Cerca mío" selected={!!coords} onPress={toggleNearby} />
          ) : (
            <Chip
              label={item.charAt(0).toUpperCase() + item.slice(1)}
              selected={category === item}
              onPress={() => setCategory(category === item ? null : item)}
            />
          )
        }
      />
      {locError ? <Muted style={{ color: colors.danger }}>{locError}</Muted> : null}
    </View>
  );

  if (error && !data) return <ErrorState message={error} onRetry={reload} />;

  return (
    <FlatList
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={{
        padding: space.lg,
        paddingTop: insets.top + space.xl,
        gap: space.md,
        flexGrow: 1,
      }}
      data={data ?? []}
      keyExtractor={(i) => i.id}
      ListHeaderComponent={header}
      refreshControl={<RefreshControl refreshing={loading && !!data} onRefresh={reload} />}
      ListEmptyComponent={
        loading ? (
          <Loading />
        ) : (
          <EmptyState
            icon="sparkles-outline"
            title="Sin resultados"
            text={coords ? 'No hay salones a menos de 15 km.' : 'Probá con otra búsqueda.'}
          />
        )
      }
      renderItem={({ item }) => <SalonCard salon={item} />}
    />
  );
}

function SalonCard({ salon }: { salon: SalonSummary }) {
  return (
    <Pressable onPress={() => router.push(`/salon/${salon.slug}`)} accessibilityRole="link">
      <Card style={{ padding: 0, overflow: 'hidden' }}>
        {salon.cover_url ? (
          <Image source={salon.cover_url} style={s.cover} contentFit="cover" />
        ) : (
          <View style={[s.cover, s.coverPlaceholder]}>
            <Ionicons name="sparkles-outline" size={28} color={colors.textMuted} />
          </View>
        )}
        <View style={{ padding: space.lg, gap: 2 }}>
          <Subtitle>{salon.name}</Subtitle>
          <Body style={{ color: colors.textMuted }}>
            {[salon.address, salon.city].filter(Boolean).join(' · ') || 'Zona norte'}
          </Body>
          {salon.distance_km !== null ? (
            <Muted>
              <Ionicons name="navigate" size={12} /> {salon.distance_km.toFixed(1)} km
            </Muted>
          ) : null}
        </View>
      </Card>
    </Pressable>
  );
}

const s = StyleSheet.create({
  search: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.border,
    paddingHorizontal: space.md,
  },
  searchInput: { flex: 1, minHeight: 46, fontSize: 16, color: colors.text },
  cover: { width: '100%', height: 140 },
  coverPlaceholder: { backgroundColor: colors.primarySoft, alignItems: 'center', justifyContent: 'center' },
});
