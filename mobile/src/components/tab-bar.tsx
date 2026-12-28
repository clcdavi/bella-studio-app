import type { BottomTabBarProps } from 'expo-router/tabs';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Text } from './text';
import { colors, radius, space } from './theme';

const HEIGHT = 64;

/** Espacio que hay que dejar al final de cada pestaña: la barra flota sobre el contenido. */
export function useTabBarSpace() {
  const { bottom } = useSafeAreaInsets();
  return HEIGHT + Math.max(bottom, space.lg) + space.lg;
}

/** Barra inferior flotante. `hidden` lista las pestañas que esta cuenta no usa. */
export function TabBar({
  state,
  descriptors,
  emitter,
  navigateToTab,
  hidden,
}: BottomTabBarProps & { hidden: string[] }) {
  const { bottom } = useSafeAreaInsets();
  return (
    <View style={[s.wrap, { bottom: Math.max(bottom, space.lg) }]} pointerEvents="box-none">
      <View style={s.bar} accessibilityRole="tablist">
        {state.routes.map((route, index) => {
          if (hidden.includes(route.name)) return null;
          const { options } = descriptors[route.key];
          const focused = state.index === index;
          const color = focused ? '#FFFFFF' : colors.textMuted;
          return (
            <Pressable
              key={route.key}
              accessibilityRole="tab"
              accessibilityState={{ selected: focused }}
              style={[s.item, focused && s.active]}
              onPress={() => {
                const event = emitter.emit({
                  type: 'tabPress',
                  target: route.key,
                  canPreventDefault: true,
                });
                if (!focused && !event.defaultPrevented) navigateToTab(route.key);
              }}>
              {options.tabBarIcon?.({ focused, color, size: 20 })}
              <Text numberOfLines={1} style={[s.label, { color }]}>
                {options.title}
              </Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  wrap: { position: 'absolute', left: space.lg, right: space.lg, alignItems: 'center' },
  bar: {
    flexDirection: 'row',
    width: '100%',
    maxWidth: 480,
    height: HEIGHT,
    padding: 6,
    borderRadius: radius.pill,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    boxShadow: '0 6px 20px rgba(19, 19, 22, 0.10)',
  },
  item: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 2, borderRadius: radius.pill },
  active: { backgroundColor: colors.primary },
  label: { fontSize: 11, fontWeight: '600' },
});
