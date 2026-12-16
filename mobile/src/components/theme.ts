// Paleta minimalista: neutros (zinc) + un acento rosa apagado solo para detalles.
export const colors = {
  primary: '#18181B',
  primaryDark: '#09090B',
  primarySoft: '#F4F4F5',
  accent: '#D9467A',
  background: '#FFFFFF',
  surface: '#FFFFFF',
  text: '#09090B',
  textMuted: '#71717A',
  border: '#E4E4E7',
  success: '#15803D',
  successSoft: '#F0FDF4',
  warning: '#B45309',
  warningSoft: '#FFFBEB',
  danger: '#DC2626',
  dangerSoft: '#FEF2F2',
} as const;

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 } as const;
export const radius = { sm: 8, md: 12, lg: 16, pill: 999 } as const;
