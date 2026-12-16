import { Ionicons } from '@expo/vector-icons';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors, radius, space } from './theme';

export interface CalendarDay {
  iso: string; // YYYY-MM-DD
  free: number;
}

const WEEKDAYS = ['D', 'L', 'M', 'M', 'J', 'V', 'S'];
const MONTHS = [
  'Enero',
  'Febrero',
  'Marzo',
  'Abril',
  'Mayo',
  'Junio',
  'Julio',
  'Agosto',
  'Septiembre',
  'Octubre',
  'Noviembre',
  'Diciembre',
];

function parts(iso: string) {
  const [y, m, d] = iso.split('-').map(Number);
  // Mediodía UTC: evita saltos de día por zona horaria al calcular el día de semana.
  const wd = new Date(Date.UTC(y, m - 1, d, 12)).getUTCDay();
  return { y, m, d, wd };
}

/** Tira semanal con flechas. Los días con horarios libres llevan un punto. */
export function WeekCalendar({
  days,
  week,
  onWeekChange,
  selected,
  onSelect,
}: {
  days: CalendarDay[];
  week: number;
  onWeekChange: (w: number) => void;
  selected: string | null;
  onSelect: (iso: string) => void;
}) {
  const weeks = Math.ceil(days.length / 7);
  const visible = days.slice(week * 7, week * 7 + 7);
  const first = visible[0] ? parts(visible[0].iso) : null;
  const title = first ? `${MONTHS[first.m - 1]} ${first.y}` : '';

  return (
    <View style={{ gap: space.sm }}>
      <View style={s.header}>
        <Text style={s.month}>{title}</Text>
        <View style={{ flexDirection: 'row', gap: space.xs }}>
          <Arrow icon="chevron-back" disabled={week === 0} onPress={() => onWeekChange(week - 1)} />
          <Arrow icon="chevron-forward" disabled={week >= weeks - 1} onPress={() => onWeekChange(week + 1)} />
        </View>
      </View>
      <View style={s.row}>
        {visible.map((day) => {
          const p = parts(day.iso);
          const isSel = day.iso === selected;
          const available = day.free > 0;
          return (
            <Pressable
              key={day.iso}
              disabled={!available}
              onPress={() => onSelect(day.iso)}
              accessibilityRole="button"
              accessibilityState={{ selected: isSel, disabled: !available }}
              accessibilityLabel={`${p.d}, ${available ? `${day.free} horarios` : 'sin horarios'}`}
              style={[s.day, isSel && s.daySel]}>
              <Text style={[s.wd, isSel && s.selText, !available && s.off]}>{WEEKDAYS[p.wd]}</Text>
              <Text style={[s.num, isSel && s.selText, !available && s.off]}>{p.d}</Text>
              <View style={[s.dot, { opacity: available ? 1 : 0 }, isSel && { backgroundColor: '#fff' }]} />
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

function Arrow({
  icon,
  disabled,
  onPress,
}: {
  icon: 'chevron-back' | 'chevron-forward';
  disabled: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={icon === 'chevron-back' ? 'Semana anterior' : 'Semana siguiente'}
      style={[s.arrow, disabled && { opacity: 0.3 }]}>
      <Ionicons name={icon} size={18} color={colors.text} />
    </Pressable>
  );
}

const s = StyleSheet.create({
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  month: { fontSize: 16, fontWeight: '700', color: colors.text, letterSpacing: -0.2 },
  arrow: {
    width: 34,
    height: 34,
    borderRadius: 17,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: 'center',
    justifyContent: 'center',
  },
  row: { flexDirection: 'row', gap: 6 },
  day: {
    flex: 1,
    alignItems: 'center',
    paddingVertical: space.sm,
    borderRadius: radius.md,
    gap: 2,
  },
  daySel: { backgroundColor: colors.primary },
  wd: { fontSize: 12, color: colors.textMuted, fontWeight: '500' },
  num: { fontSize: 17, color: colors.text, fontWeight: '700' },
  selText: { color: '#fff' },
  off: { color: colors.border },
  dot: { width: 5, height: 5, borderRadius: 3, backgroundColor: colors.accent },
});
