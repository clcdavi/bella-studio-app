import { Ionicons } from '@expo/vector-icons';
import { Image } from 'expo-image';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import { Linking, Pressable, ScrollView, StyleSheet, useWindowDimensions, View } from 'react-native';

import { ArchPhoto, CategoryIcon } from '@/components/photo';
import { Text } from '@/components/text';
import { colors, MAX_WIDTH, radius, space } from '@/components/theme';
import { Body, Button, Card, ErrorState, Loading, Muted, Subtitle, Title } from '@/components/ui';
import { get } from '@/lib/api';
import { formatDuration, formatMoney, formatWeekdays, whatsappUrl } from '@/lib/format';
import type { PublicSalon, PublicService } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

export default function SalonScreen() {
  const { slug } = useLocalSearchParams<{ slug: string }>();
  const { width } = useWindowDimensions();
  const content = Math.min(width, MAX_WIDTH) - space.lg * 2;
  const {
    data: salon,
    error,
    loading,
    reload,
  } = useRequest(() => get<PublicSalon>(`/salons/${slug}`), [slug]);

  if (loading && !salon) return <Loading />;
  if (error || !salon) return <ErrorState message={error ?? 'Salón no encontrado'} onRetry={reload} />;

  const contacts = [
    salon.whatsapp && {
      icon: 'logo-whatsapp' as const,
      label: 'WhatsApp',
      url: whatsappUrl(salon.whatsapp, `Hola ${salon.name}! Te escribo desde Bella Studio.`),
    },
    salon.phone && { icon: 'call-outline' as const, label: 'Llamar', url: `tel:${salon.phone}` },
    salon.instagram && {
      icon: 'logo-instagram' as const,
      label: 'Instagram',
      url: `https://instagram.com/${salon.instagram.replace('@', '')}`,
    },
    salon.latitude !== null &&
      salon.longitude !== null && {
        icon: 'navigate-outline' as const,
        label: 'Cómo llegar',
        url: `https://www.google.com/maps/search/?api=1&query=${salon.latitude},${salon.longitude}`,
      },
  ].filter(Boolean) as { icon: keyof typeof Ionicons.glyphMap; label: string; url: string }[];

  const byCategory = salon.services.reduce<Record<string, PublicService[]>>((acc, svc) => {
    const key = svc.category ? svc.category.charAt(0).toUpperCase() + svc.category.slice(1) : 'Servicios';
    (acc[key] ??= []).push(svc);
    return acc;
  }, {});

  return (
    <ScrollView contentContainerStyle={s.page}>
      <Stack.Screen options={{ title: salon.name }} />
      <Card style={s.hero}>
        <ArchPhoto uri={salon.cover_url} name={salon.name} width={content - space.md * 2 - 2} height={190} />
        <View style={{ gap: space.xs, paddingHorizontal: space.xs }}>
          <Title>{salon.name}</Title>
          {salon.address ? (
            <Muted>
              {salon.address}
              {salon.city ? `, ${salon.city}` : ''}
            </Muted>
          ) : null}
          {salon.description ? <Body style={{ marginTop: space.xs }}>{salon.description}</Body> : null}
        </View>
        {contacts.length ? (
          <View style={s.contacts}>
            {contacts.map((c) => (
              <Pressable
                key={c.label}
                accessibilityRole="link"
                style={({ pressed }) => [s.contact, pressed && { opacity: 0.6 }]}
                onPress={() => Linking.openURL(c.url)}>
                <Ionicons name={c.icon} size={16} color={colors.text} />
                <Text style={s.contactText}>{c.label}</Text>
              </Pressable>
            ))}
          </View>
        ) : null}
      </Card>

      {salon.promotions.map((p) => (
        <View key={p.id} style={s.promo}>
          <Ionicons name="sparkles-outline" size={18} color={colors.text} />
          <View style={{ flex: 1 }}>
            <Body style={{ fontWeight: '600' }}>{p.title}</Body>
            {p.weekdays.length ? <Muted style={s.promoText}>{formatWeekdays(p.weekdays)}</Muted> : null}
            {p.description ? <Muted style={s.promoText}>{p.description}</Muted> : null}
          </View>
          {p.discount_percent ? <Text style={s.promoPercent}>-{p.discount_percent}%</Text> : null}
        </View>
      ))}

      {Object.entries(byCategory).map(([cat, services]) => (
        <View key={cat} style={{ gap: space.md }}>
          <Subtitle style={s.category}>{cat}</Subtitle>
          <View style={s.grid}>
            {services.map((svc, i) => {
              // Si queda uno solo en la última fila, ocupa todo el ancho.
              const full = services.length % 2 === 1 && i === services.length - 1;
              return (
                <ServiceCard
                  key={svc.id}
                  svc={svc}
                  slug={salon.slug}
                  width={full ? content : (content - space.md) / 2}
                />
              );
            })}
          </View>
        </View>
      ))}

      <Muted style={{ textAlign: 'center' }}>
        Cancelación sin cargo hasta {salon.cancellation_hours} h antes del turno.
      </Muted>
    </ScrollView>
  );
}

function ServiceCard({ svc, slug, width }: { svc: PublicService; slug: string; width: number }) {
  const photo = width - space.sm * 2 - 2;
  const height = Math.min(photo, 170);
  return (
    <Card style={[s.service, { width }]}>
      {svc.photos.length ? (
        <ScrollView
          horizontal
          pagingEnabled
          showsHorizontalScrollIndicator={false}
          style={[s.photos, { width: photo, height }]}>
          {svc.photos.map((url) => (
            <Image key={url} source={url} style={{ width: photo, height }} contentFit="cover" />
          ))}
        </ScrollView>
      ) : (
        <View style={[s.photos, s.noPhoto, { width: photo, height }]}>
          <CategoryIcon category={svc.category} size={34} />
        </View>
      )}
      <View style={{ flex: 1, gap: 2, paddingHorizontal: space.xs }}>
        <Body style={{ fontWeight: '600' }}>{svc.name}</Body>
        <Muted>
          {formatDuration(svc.duration_minutes)}
          {svc.deposit_cents
            ? ` · seña ${formatMoney(svc.deposit_cents)}`
            : svc.requires_deposit
              ? ' · pide seña'
              : ''}
        </Muted>
        {svc.description ? <Muted>{svc.description}</Muted> : null}
      </View>
      <View style={s.priceRow}>
        <Text style={s.price}>{formatMoney(svc.price_cents)}</Text>
        {svc.list_price_cents ? (
          <Muted style={{ textDecorationLine: 'line-through' }}>{formatMoney(svc.list_price_cents)}</Muted>
        ) : null}
      </View>
      <Button
        title="Reservar"
        accessibilityLabel={`Reservar ${svc.name}`}
        style={{ minHeight: 44 }}
        onPress={() => router.push(`/reservar/${slug}/${svc.id}`)}
      />
    </Card>
  );
}

const s = StyleSheet.create({
  page: {
    width: '100%',
    maxWidth: MAX_WIDTH,
    alignSelf: 'center',
    padding: space.lg,
    paddingTop: space.sm,
    paddingBottom: space.xxl,
    gap: space.lg,
  },
  hero: { padding: space.md, gap: space.md },
  contacts: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  contact: {
    flexGrow: 1,
    minHeight: 44,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    paddingHorizontal: 10,
    borderRadius: radius.pill,
    backgroundColor: colors.primarySoft,
  },
  contactText: { fontSize: 12, fontWeight: '500', color: colors.text },
  promo: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
    borderRadius: radius.lg,
    backgroundColor: colors.blush,
  },
  promoText: { color: colors.text },
  promoPercent: { fontSize: 20, fontWeight: '400', color: colors.text },
  category: { fontSize: 22, lineHeight: 28, fontWeight: '300' },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space.md },
  service: { padding: space.sm, gap: space.sm },
  photos: { flexGrow: 0, borderRadius: radius.md, backgroundColor: colors.primarySoft },
  noPhoto: { alignItems: 'center', justifyContent: 'center', backgroundColor: colors.blush },
  priceRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'baseline',
    columnGap: space.sm,
    paddingHorizontal: space.xs,
  },
  price: { fontSize: 19, fontWeight: '400', letterSpacing: -0.4, color: colors.text },
});
