import { Ionicons } from '@expo/vector-icons';
import { useFonts } from 'expo-font';
import { Image } from 'expo-image';
import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import type { LoyaltyCard } from '@/lib/types';

import { Text } from './text';

export const copper = {
  ink: '#5A2D22',
  text: '#6E3D30',
  metal: '#B97663',
  soft: '#C9A79C',
  plaster: '#FBF6F0',
  wall: '#E9DFD3',
} as const;

export const DISC = {
  copper: require('../../assets/card/cobre.png'),
  plaster: require('../../assets/card/yeso.png'),
} as const;
const WALL = require('../../assets/card/fondo.jpg');

/** Los discos se dibujaron en 440×440, con centro en (210, 210) y radio 180 para dejar lugar a la sombra. */
export function discBox(radius: number) {
  const k = radius / 180;
  return { size: 440 * k, offset: 210 * k };
}

export function useCardFont() {
  const [ready] = useFonts({ Marcellus: require('../../assets/fonts/Marcellus-Regular.ttf') });
  return ready ? 'Marcellus' : undefined;
}

// Medidas del diseño original (1020 × 660).
const W = 1020;
const H = 660;
const R = 62;

export function LoyaltyCardView({ card }: { card: LoyaltyCard }) {
  const [width, setWidth] = useState(0);
  const font = useCardFont();
  const k = width / W;
  const ready = Math.min(card.available, card.size - card.scratched);

  return (
    <View
      accessible
      accessibilityRole="image"
      accessibilityLabel={`Tarjeta de ${card.salon_name}: ${card.scratched} de ${card.size} círculos raspados`}
      onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
      style={s.card}>
      <Image source={card.art_url ?? WALL} style={StyleSheet.absoluteFill} contentFit="cover" />
      {width ? (
        <>
          {card.art_url ? null : (
            <View style={[s.name, { height: 250 * k, paddingHorizontal: 60 * k }]}>
              <Text
                numberOfLines={2}
                adjustsFontSizeToFit
                style={[s.nameText, { fontFamily: font, fontSize: nameSize(card.salon_name) * k }]}>
                {card.salon_name}
              </Text>
            </View>
          )}
          {Array.from({ length: card.size }, (_, i) => (
            <Disc
              key={i}
              position={i + 1}
              card={card}
              font={font}
              k={k}
              state={i < card.scratched ? 'done' : i < card.scratched + ready ? 'ready' : 'locked'}
            />
          ))}
          <View style={[s.legend, { left: 70 * k, right: 70 * k, bottom: 36 * k }]}>
            <Text style={[s.legendText, { fontSize: Math.max(11, 27 * k) }]}>
              Visita {card.bonus_at}: un Bella Dólar
            </Text>
            <Text style={[s.legendText, { fontSize: Math.max(11, 27 * k) }]}>
              Visita {card.size}: tu premio
            </Text>
          </View>
        </>
      ) : null}
    </View>
  );
}

function nameSize(name: string) {
  if (name.length <= 10) return 128;
  if (name.length <= 16) return 92;
  return 72;
}

function Disc({
  position,
  card,
  state,
  font,
  k,
}: {
  position: number;
  card: LoyaltyCard;
  state: 'done' | 'ready' | 'locked';
  font?: string;
  k: number;
}) {
  const row = Math.floor((position - 1) / 5);
  const col = (position - 1) % 5;
  const cx = (132 + 189 * col) * k;
  const cy = (332 + 150 * row) * k;
  const box = discBox(R * k);
  const special = position === card.bonus_at || position === card.size;
  const metal = state === 'locked' && special;
  const label = position === card.bonus_at ? 'B$' : String(position);

  return (
    <>
      {state === 'ready' ? (
        <View
          style={[
            s.ring,
            {
              left: cx - 72 * k,
              top: cy - 72 * k,
              width: 144 * k,
              height: 144 * k,
              borderRadius: 72 * k,
            },
          ]}
        />
      ) : null}
      <Image
        source={metal || state === 'ready' ? DISC.copper : DISC.plaster}
        style={{
          position: 'absolute',
          left: cx - box.offset,
          top: cy - box.offset,
          width: box.size,
          height: box.size,
        }}
      />
      <View style={[s.center, { left: cx - R * k, top: cy - R * k, width: 2 * R * k, height: 2 * R * k }]}>
        {state === 'done' && !special ? (
          <Ionicons name="heart" size={56 * k} color={copper.metal} />
        ) : state === 'done' && position === card.size ? (
          <Ionicons name="gift" size={56 * k} color={copper.metal} />
        ) : state === 'ready' ? (
          <Ionicons name="sparkles" size={54 * k} color="#FFF4EC" />
        ) : (
          <Text
            style={{
              fontFamily: font,
              fontSize: 42 * k,
              color: metal ? copper.ink : state === 'done' ? copper.metal : copper.soft,
            }}>
            {label}
          </Text>
        )}
      </View>
    </>
  );
}

const s = StyleSheet.create({
  card: {
    width: '100%',
    aspectRatio: W / H,
    borderRadius: 16,
    overflow: 'hidden',
    backgroundColor: copper.wall,
  },
  name: { alignItems: 'center', justifyContent: 'center' },
  nameText: { color: copper.metal, textAlign: 'center' },
  center: { position: 'absolute', alignItems: 'center', justifyContent: 'center' },
  ring: { position: 'absolute', borderWidth: 2, borderColor: copper.metal },
  legend: { position: 'absolute', flexDirection: 'row', justifyContent: 'space-between' },
  legendText: { color: copper.text, fontWeight: '600' },
});
