import { StyleSheet, Text, View } from 'react-native';

import { colors } from './theme';

/** Marca de la app: "Bella Studio App". */
export function Wordmark({ size = 34 }: { size?: number }) {
  return (
    <View style={{ flexDirection: 'row', alignItems: 'baseline' }} accessibilityRole="header">
      <Text style={[s.text, { fontSize: size }]}>Bella Studio</Text>
      <Text style={[s.text, s.app, { fontSize: size }]}> App</Text>
      <View style={[s.dot, { width: size * 0.22, height: size * 0.22, borderRadius: size }]} />
    </View>
  );
}

const s = StyleSheet.create({
  text: { fontWeight: '800', color: colors.text, letterSpacing: -1.2 },
  app: { color: colors.accent },
  dot: { backgroundColor: colors.accent, marginLeft: 3 },
});
