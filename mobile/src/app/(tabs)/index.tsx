import { Ionicons } from '@expo/vector-icons';
import * as Location from 'expo-location';
import { router } from 'expo-router';
import { useState } from 'react';
import {
  FlatList,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  TextInput,
  useWindowDimensions,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Wordmark } from '@/components/brand';
import { ArchPhoto, CategoryIcon } from '@/components/photo';
import { useTabBarSpace } from '@/components/tab-bar';
import { font, Text } from '@/components/text';
import { colors, radius, space } from '@/components/theme';
import { Button, Card, EmptyState, ErrorState, Loading, Muted, Title } from '@/components/ui';
import { get } from '@/lib/api';
import type { SalonSummary } from '@/lib/types';
import { errMsg, notify } from '@/lib/notify';
import { usePages } from '@/lib/use-pages';

const CATEGORIES = ['uñas', 'pestañas', 'cejas', 'pelo', 'depilación', 'masajes'];

type Coords = { lat: number; lng: number };

export default function Explore() {
  const [q, setQ] = useState('');
  const [submittedQ, setSubmittedQ] = useState('');
  const [category, setCategory] = useState<string | null>(null);
  const [coords, setCoords] = useState<Coords | null>(null);
  const [locError, setLocError] = useState<string | null>(null);
  const insets = useSafeAreaInsets();
  const tabBarSpace = useTabBarSpace();
  const { width } = useWindowDimensions();

  const { data, error, loading, reload, hasMore, loadMore, loadingMore } = usePages(
    (offset, limit) =>
      get<SalonSummary[]>('/salons', {
        q: submittedQ,
        category: category ?? undefined,
        lat: coords?.lat,
        lng: coords?.lng,
        radius_km: coords ? 15 : undefined,
        offset,
        limit,
      }),
    [submittedQ, category, coords],
  );

  const more = () => loadMore().catch((e) => notify('No se pudieron cargar más salones', errMsg(e)));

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

  if (error && !data) return <ErrorState message={error} onRetry={reload} />;

  const salons = data ?? [];
  // En el celular se desliza de a un salón y asoma el siguiente; en pantallas anchas van en grilla.
  const wide = width >= 700;
  const cardWidth = Math.min(Math.round(width * 0.78), 320);

  return (
    <ScrollView
      contentContainerStyle={{
        paddingTop: insets.top + space.lg,
        paddingBottom: tabBarSpace,
        gap: space.lg,
        flexGrow: 1,
      }}
      keyboardShouldPersistTaps="handled"
      refreshControl={<RefreshControl refreshing={loading && !!data} onRefresh={reload} />}>
      <View style={s.top}>
        <Wordmark />
        {width >= 350 ? (
          <View style={s.zone}>
            <Text style={s.zoneText}>Zona norte</Text>
          </View>
        ) : null}
      </View>

      <View style={s.search}>
        <Ionicons name="search-outline" size={18} color={colors.textMuted} />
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

      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        style={{ flexGrow: 0 }}
        contentContainerStyle={s.filters}>
        <Filter id="cerca" label="Cerca mío" selected={!!coords} onPress={toggleNearby} />
        {CATEGORIES.map((c) => (
          <Filter
            key={c}
            id={c}
            label={c.charAt(0).toUpperCase() + c.slice(1)}
            selected={category === c}
            onPress={() => setCategory(category === c ? null : c)}
          />
        ))}
      </ScrollView>
      {locError ? <Muted style={s.locError}>{locError}</Muted> : null}

      {!salons.length ? (
        loading ? (
          <Loading />
        ) : (
          <EmptyState
            icon="sparkles-outline"
            title="Sin resultados"
            text={coords ? 'No hay salones a menos de 15 km.' : 'Probá con otra búsqueda.'}
          />
        )
      ) : wide ? (
        <>
          <View style={s.wideGrid}>
            {salons.map((item) => (
              <SalonCard key={item.id} salon={item} width={cardWidth} />
            ))}
          </View>
          {hasMore ? (
            <Button
              title="Ver más salones"
              variant="secondary"
              loading={loadingMore}
              onPress={more}
              style={{ alignSelf: 'center' }}
            />
          ) : null}
        </>
      ) : (
        <FlatList
          horizontal
          data={salons}
          keyExtractor={(i) => i.id}
          showsHorizontalScrollIndicator={false}
          onEndReached={more}
          onEndReachedThreshold={2}
          ListFooterComponent={loadingMore ? <Loading /> : undefined}
          snapToInterval={cardWidth + space.md}
          decelerationRate="fast"
          style={{ flexGrow: 0 }}
          contentContainerStyle={{ paddingHorizontal: space.lg, gap: space.md }}
          renderItem={({ item }) => <SalonCard salon={item} width={cardWidth} />}
        />
      )}
    </ScrollView>
  );
}

function Filter({
  id,
  label,
  selected,
  onPress,
}: {
  id: string;
  label: string;
  selected: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected }}
      style={({ pressed }) => [s.filter, pressed && { opacity: 0.6 }]}>
      <View style={[s.filterIcon, selected && s.filterIconOn]}>
        <CategoryIcon category={id} color={selected ? '#FFFFFF' : colors.text} />
      </View>
      <Text numberOfLines={1} style={[s.filterText, selected && { color: colors.text, fontWeight: '600' }]}>
        {label}
      </Text>
    </Pressable>
  );
}

function SalonCard({ salon, width }: { salon: SalonSummary; width: number }) {
  const photo = width - space.md * 2 - 2;
  return (
    <Pressable
      onPress={() => router.push(`/salon/${salon.slug}`)}
      accessibilityRole="link"
      accessibilityLabel={`Ver ${salon.name}`}
      style={({ pressed }) => pressed && { opacity: 0.85 }}>
      <Card style={[s.card, { width }]}>
        <ArchPhoto uri={salon.cover_url} name={salon.name} width={photo} height={Math.round(photo * 0.98)} />
        <View style={{ flex: 1, gap: space.xs }}>
          <Title style={s.cardTitle} numberOfLines={2}>
            {salon.name}
          </Title>
          <Muted numberOfLines={2}>
            {[salon.address, salon.city].filter(Boolean).join(' · ') || 'Zona norte'}
          </Muted>
          {salon.distance_km !== null ? <Muted>A {salon.distance_km.toFixed(1)} km</Muted> : null}
        </View>
        <View style={s.cardButton}>
          <Text style={s.cardButtonText}>Ver salón</Text>
        </View>
      </Card>
    </Pressable>
  );
}

const s = StyleSheet.create({
  top: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: space.md,
    paddingHorizontal: space.lg,
  },
  zone: {
    backgroundColor: colors.blush,
    borderRadius: radius.pill,
    paddingHorizontal: space.md,
    paddingVertical: 5,
  },
  zoneText: { fontSize: 12, fontWeight: '500', color: colors.text },
  search: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    marginHorizontal: space.lg,
    backgroundColor: colors.surface,
    borderRadius: radius.pill,
    borderWidth: 1,
    borderColor: colors.border,
    paddingHorizontal: space.lg,
  },
  searchInput: { ...font('400'), flex: 1, minHeight: 48, fontSize: 16, color: colors.text },
  filters: { paddingHorizontal: space.sm },
  filter: { width: 74, alignItems: 'center', gap: 6 },
  filterIcon: {
    width: 50,
    height: 50,
    borderRadius: 25,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: 'center',
    justifyContent: 'center',
  },
  filterIconOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  filterText: { fontSize: 12, fontWeight: '500', color: colors.textMuted },
  locError: { color: colors.danger, paddingHorizontal: space.lg },
  wideGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: space.lg, paddingHorizontal: space.lg },
  card: { flexGrow: 1, padding: space.md, gap: space.md },
  cardTitle: { fontSize: 23, lineHeight: 29 },
  cardButton: {
    minHeight: 46,
    borderRadius: radius.pill,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  cardButtonText: { fontSize: 15, fontWeight: '600', color: '#FFFFFF' },
});
