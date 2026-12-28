import { Ionicons } from '@expo/vector-icons';
import { type ReactNode, useId } from 'react';
import { Platform, Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import Svg, { Defs, RadialGradient, Rect, Stop } from 'react-native-svg';

import { Text } from './text';
import { colors, space } from './theme';

/** Brillo rosa del fondo, arriba a la derecha. */
function Glow() {
  // Id propio: en web, un degradado repetido dentro de una pantalla oculta no se dibuja.
  const id = `glow${useId().replace(/[^a-zA-Z0-9]/g, '')}`;
  return (
    <View style={s.glow} pointerEvents="none">
      <Svg width="100%" height="100%">
        <Defs>
          <RadialGradient id={id} cx="82%" cy="12%" rx="75%" ry="80%">
            <Stop offset="0" stopColor={colors.blush} stopOpacity={0.85} />
            <Stop offset="1" stopColor={colors.blush} stopOpacity={0} />
          </RadialGradient>
        </Defs>
        <Rect width="100%" height="100%" fill={`url(#${id})`} />
      </Svg>
    </View>
  );
}

function CircleButton({
  icon,
  label,
  onPress,
}: {
  icon: keyof typeof Ionicons.glyphMap;
  label: string;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      style={({ pressed }) => [s.circle, pressed && { opacity: 0.6 }]}>
      <Ionicons name={icon} size={20} color={colors.text} />
    </Pressable>
  );
}

/** Marco de cada pantalla: fondo con brillo y, si lleva, título grande con botón para volver. */
export function ScreenFrame({
  title,
  header = true,
  modal,
  onBack,
  children,
}: {
  title?: string;
  header?: boolean;
  modal?: boolean;
  onBack?: () => void;
  children: ReactNode;
}) {
  const insets = useSafeAreaInsets();
  // En iOS los modales son una hoja que ya empieza debajo de la barra de estado.
  const top = modal && Platform.OS === 'ios' ? space.sm : insets.top;
  return (
    <View style={s.frame}>
      <Glow />
      {header ? (
        <View style={[s.header, { paddingTop: top + space.md }]}>
          {onBack ? (
            <CircleButton
              icon={modal ? 'close' : 'arrow-back'}
              label={modal ? 'Cerrar' : 'Volver'}
              onPress={onBack}
            />
          ) : null}
          <Text
            accessibilityRole="header"
            numberOfLines={1}
            adjustsFontSizeToFit
            minimumFontScale={0.7}
            style={s.title}>
            {title}
          </Text>
        </View>
      ) : null}
      <View style={{ flex: 1 }}>{children}</View>
    </View>
  );
}

const s = StyleSheet.create({
  frame: { flex: 1, backgroundColor: colors.background },
  glow: { position: 'absolute', top: 0, left: 0, right: 0, height: 380 },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    minHeight: 44,
    paddingHorizontal: space.lg,
    paddingBottom: space.sm,
  },
  title: {
    flex: 1,
    fontSize: 28,
    lineHeight: 44,
    fontWeight: '300',
    letterSpacing: -0.9,
    color: colors.text,
  },
  circle: {
    width: 44,
    height: 44,
    borderRadius: 22,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
