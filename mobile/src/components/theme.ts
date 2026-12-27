// Paleta "blanco perla": fondo perla, negro para acciones y rosa claro solo en detalles.
export const colors = {
  primary: '#131316',
  primaryDark: '#09090B',
  primarySoft: '#F4F4F6',
  accent: '#D9467A',
  blush: '#FADCE6',
  background: '#FCFCFD',
  surface: '#FFFFFF',
  text: '#131316',
  textMuted: '#6B6B74',
  border: '#ECEAED',
  success: '#15803D',
  successSoft: '#F0FDF4',
  warning: '#B45309',
  warningSoft: '#FFFBEB',
  danger: '#DC2626',
  dangerSoft: '#FEF2F2',
} as const;

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 } as const;
export const radius = { sm: 12, md: 18, lg: 26, pill: 999 } as const;

/** Ancho máximo del contenido en tablets y web. */
export const MAX_WIDTH = 560;
