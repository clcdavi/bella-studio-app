import { StyleSheet, Text as RNText, type TextProps, type TextStyle } from 'react-native';

const FAMILY: Record<string, string> = {
  300: 'Manrope_300Light',
  400: 'Manrope_400Regular',
  500: 'Manrope_500Medium',
  600: 'Manrope_600SemiBold',
  700: 'Manrope_700Bold',
};

/** Cada peso de Manrope es un archivo aparte: traduce fontWeight a su familia. */
export function font(weight: TextStyle['fontWeight'] = '400'): TextStyle {
  return { fontFamily: FAMILY[String(weight)] ?? FAMILY[400], fontWeight: 'normal' };
}

export function Text({ style, ...rest }: TextProps) {
  const flat = StyleSheet.flatten(style) ?? {};
  return <RNText {...rest} style={flat.fontFamily ? flat : [flat, font(flat.fontWeight)]} />;
}
