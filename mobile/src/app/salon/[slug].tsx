import { Ionicons } from '@expo/vector-icons';
import { Image } from 'expo-image';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import { Linking, Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { colors, radius, space } from '@/components/theme';
import { Badge, Body, Button, Card, ErrorState, Loading, Muted, Subtitle, Title } from '@/components/ui';
import { get } from '@/lib/api';
import { formatDuration, formatMoney, formatWeekdays, whatsappUrl } from '@/lib/format';
import type { PublicSalon, PublicService } from '@/lib/types';
import { useRequest } from '@/lib/use-request';

export default function SalonScreen() {
  const { slug } = useLocalSearchParams<{ slug: string }>();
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
    salon.phone && { icon: 'call' as const, label: 'Llamar', url: `tel:${salon.phone}` },
    salon.instagram && {
      icon: 'logo-instagram' as const,
      label: 'Instagram',
      url: `https://instagram.com/${salon.instagram.replace('@', '')}`,
    },
    salon.latitude !== null &&
      salon.longitude !== null && {
        icon: 'map' as const,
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
    <ScrollView
      style={{ backgroundColor: colors.background }}
      contentContainerStyle={{ paddingBottom: space.xxl }}>
      <Stack.Screen options={{ title: salon.name }} />
      {salon.cover_url ? (
        <Image source={salon.cover_url} style={s.cover} contentFit="cover" />
      ) : (
        <View style={[s.cover, { backgroundColor: colors.primarySoft }]} />
      )}
      <View style={{ padding: space.lg, gap: space.lg }}>
        <View style={{ gap: space.xs }}>
          <Title>{salon.name}</Title>
          {salon.address ? (
            <Muted>
              {salon.address}
              {salon.city ? `, ${salon.city}` : ''}
            </Muted>
          ) : null}
          {salon.description ? <Body style={{ marginTop: space.sm }}>{salon.description}</Body> : null}
        </View>

        {contacts.length ? (
          <View style={s.contacts}>
            {contacts.map((c) => (
              <Pressable key={c.label} style={s.contact} onPress={() => Linking.openURL(c.url)}>
                <Ionicons name={c.icon} size={22} color={colors.primary} />
                <Muted style={{ color: colors.text }}>{c.label}</Muted>
              </Pressable>
            ))}
          </View>
        ) : null}

        {salon.promotions.length ? (
          <View style={{ gap: space.sm }}>
            <Subtitle>Promos</Subtitle>
            {salon.promotions.map((p) => (
              <Card
                key={p.id}
                style={{ backgroundColor: colors.primarySoft, borderColor: colors.primarySoft }}>
                <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: space.sm }}>
                  <Body style={{ fontWeight: '700', flex: 1 }}>{p.title}</Body>
                  {p.discount_percent ? <Badge label={`-${p.discount_percent}%`} tone="accent" /> : null}
                </View>
                {p.weekdays.length ? <Muted>{formatWeekdays(p.weekdays)}</Muted> : null}
                {p.description ? <Muted style={{ marginTop: space.xs }}>{p.description}</Muted> : null}
              </Card>
            ))}
          </View>
        ) : null}

        {Object.entries(byCategory).map(([cat, services]) => (
          <View key={cat} style={{ gap: space.sm }}>
            <Subtitle>{cat}</Subtitle>
            {services.map((svc) => (
              <ServiceCard key={svc.id} svc={svc} slug={salon.slug} />
            ))}
          </View>
        ))}

        <Muted style={{ textAlign: 'center' }}>
          Cancelación sin cargo hasta {salon.cancellation_hours} h antes del turno.
        </Muted>
      </View>
    </ScrollView>
  );
}

function ServiceCard({ svc, slug }: { svc: PublicService; slug: string }) {
  return (
    <Card style={{ gap: space.sm }}>
      {svc.photos.length ? (
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={{ gap: space.sm }}>
          {svc.photos.map((url) => (
            <Image key={url} source={url} style={s.photo} contentFit="cover" />
          ))}
        </ScrollView>
      ) : null}
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: space.md }}>
        <View style={{ flex: 1, gap: 2 }}>
          <Body style={{ fontWeight: '600' }}>{svc.name}</Body>
          <Muted>
            {formatDuration(svc.duration_minutes)}
            {svc.deposit_cents ? ` · Seña ${formatMoney(svc.deposit_cents)}` : ''}
          </Muted>
          {svc.description ? <Muted>{svc.description}</Muted> : null}
        </View>
        <View style={{ alignItems: 'flex-end' }}>
          {svc.list_price_cents ? (
            <Muted style={{ textDecorationLine: 'line-through' }}>{formatMoney(svc.list_price_cents)}</Muted>
          ) : null}
          <Body style={{ fontWeight: '700' }}>{formatMoney(svc.price_cents)}</Body>
        </View>
      </View>
      <Button
        title="Reservar"
        icon="calendar-outline"
        onPress={() => router.push(`/reservar/${slug}/${svc.id}`)}
      />
    </Card>
  );
}

const s = StyleSheet.create({
  cover: { width: '100%', height: 200 },
  contacts: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  contact: {
    flexGrow: 1,
    minWidth: 76,
    alignItems: 'center',
    gap: space.xs,
    paddingVertical: space.md,
    borderRadius: radius.md,
    backgroundColor: colors.surface,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  photo: { width: 120, height: 120, borderRadius: radius.md },
});
