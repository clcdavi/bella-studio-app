import { Ionicons, MaterialCommunityIcons } from '@expo/vector-icons';
import { Image } from 'expo-image';
import { StyleSheet, View } from 'react-native';

import { Text } from './text';
import { colors } from './theme';

/** Foto en arco. Sin foto muestra la inicial sobre rosa claro. */
export function ArchPhoto({
  uri,
  name,
  width,
  height,
}: {
  uri: string | null;
  name: string;
  width: number;
  height: number;
}) {
  const r = Math.min(width / 2, height);
  return (
    <View style={[s.fill, { width, height, borderTopLeftRadius: r, borderTopRightRadius: r }]}>
      {uri ? (
        <Image source={uri} style={StyleSheet.absoluteFill} contentFit="cover" transition={200} />
      ) : (
        <Text style={{ fontSize: height * 0.45, fontWeight: '300', color: colors.text }}>
          {name.trim().charAt(0).toUpperCase()}
        </Text>
      )}
    </View>
  );
}

/** Foto redonda de una profesional, o su inicial. */
export function Avatar({ uri, name, size = 44 }: { uri: string | null; name: string; size?: number }) {
  return (
    <View style={[s.fill, { width: size, height: size, borderRadius: size / 2 }]}>
      {uri ? (
        <Image source={uri} style={StyleSheet.absoluteFill} contentFit="cover" />
      ) : (
        <Text style={{ fontSize: size * 0.4, fontWeight: '500', color: colors.text }}>
          {name.trim().charAt(0).toUpperCase()}
        </Text>
      )}
    </View>
  );
}

export function CategoryIcon({
  category,
  size = 20,
  color = colors.text,
}: {
  category: string | null;
  size?: number;
  color?: string;
}) {
  switch (category?.toLowerCase()) {
    case 'cerca':
      return <Ionicons name="navigate-outline" size={size} color={color} />;
    case 'uñas':
      return <MaterialCommunityIcons name="bottle-tonic-outline" size={size} color={color} />;
    case 'pestañas':
      return <Ionicons name="eye-outline" size={size} color={color} />;
    case 'cejas':
      return <Ionicons name="pencil-outline" size={size} color={color} />;
    case 'pelo':
      return <Ionicons name="cut-outline" size={size} color={color} />;
    case 'depilación':
      return <Ionicons name="leaf-outline" size={size} color={color} />;
    case 'masajes':
      return <Ionicons name="hand-left-outline" size={size} color={color} />;
    case 'maquillaje':
      return <Ionicons name="brush-outline" size={size} color={color} />;
    case 'facial':
      return <Ionicons name="happy-outline" size={size} color={color} />;
    default:
      return <Ionicons name="sparkles-outline" size={size} color={color} />;
  }
}

const s = StyleSheet.create({
  fill: {
    backgroundColor: colors.blush,
    alignItems: 'center',
    justifyContent: 'center',
    overflow: 'hidden',
  },
});
