import { StyleSheet } from 'react-native';

import { Text } from './text';
import { colors } from './theme';

/** Marca de la app: "Bella Studio App". */
export function Wordmark({ size = 30 }: { size?: number }) {
  return (
    <Text
      accessibilityRole="header"
      numberOfLines={1}
      adjustsFontSizeToFit
      style={[s.text, { fontSize: size, lineHeight: size * 1.3 }]}>
      Bella Studio App<Text style={{ color: colors.accent, fontWeight: '700', fontSize: size }}>.</Text>
    </Text>
  );
}

const s = StyleSheet.create({
  text: { fontWeight: '300', color: colors.text, letterSpacing: -1.2, flexShrink: 1 },
});
