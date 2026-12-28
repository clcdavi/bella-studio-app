export const SALON_TZ = 'America/Argentina/Buenos_Aires';

const money = new Intl.NumberFormat('es-AR', {
  style: 'currency',
  currency: 'ARS',
  maximumFractionDigits: 0,
});

export function formatMoney(cents: number | null | undefined): string {
  if (cents === null || cents === undefined) return 'Consultar';
  return money.format(Math.round(cents / 100));
}

export function formatDuration(minutes: number): string {
  if (minutes < 60) return `${minutes} min`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${h} h ${m} min` : `${h} h`;
}

export function formatTime(iso: string, timeZone = SALON_TZ): string {
  return new Intl.DateTimeFormat('es-AR', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone,
  }).format(new Date(iso));
}

export function formatDateLong(iso: string, timeZone = SALON_TZ): string {
  const s = new Intl.DateTimeFormat('es-AR', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    timeZone,
  }).format(new Date(iso));
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** Fecha YYYY-MM-DD en la zona del salón. */
export function isoDateInTz(date: Date, timeZone = SALON_TZ): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    timeZone,
  }).format(date);
  return parts; // en-CA ya da YYYY-MM-DD
}

export interface DayOption {
  iso: string;
  weekday: string;
  day: string;
}

/** Próximos `count` días (desde hoy) en la zona del salón. */
export function nextDays(count: number, timeZone = SALON_TZ): DayOption[] {
  const out: DayOption[] = [];
  const now = Date.now();
  for (let i = 0; i < count; i++) {
    const d = new Date(now + i * 86_400_000);
    const weekday = new Intl.DateTimeFormat('es-AR', { weekday: 'short', timeZone })
      .format(d)
      .replace('.', '');
    const day = new Intl.DateTimeFormat('es-AR', { day: 'numeric', timeZone }).format(d);
    out.push({
      iso: isoDateInTz(d, timeZone),
      weekday: i === 0 ? 'Hoy' : weekday.charAt(0).toUpperCase() + weekday.slice(1),
      day,
    });
  }
  return out;
}

export const WEEKDAYS = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];

/** [1, 3] → "Mar y Jue". Vacío = todos los días. */
export function formatWeekdays(days: number[]): string {
  if (!days.length || days.length === 7) return 'Todos los días';
  const names = days.map((d) => WEEKDAYS[d]);
  return names.length === 1 ? names[0] : `${names.slice(0, -1).join(', ')} y ${names[names.length - 1]}`;
}

export const STATUS_LABEL: Record<string, string> = {
  pending_deposit: 'Falta seña',
  confirmed: 'Confirmado',
  cancelled: 'Cancelado',
  completed: 'Realizado',
  no_show: 'No asistió',
};

export function whatsappUrl(phone: string, text?: string): string {
  let digits = phone.replace(/\D/g, '');
  if (!digits.startsWith('54')) digits = `549${digits.replace(/^0/, '')}`;
  const q = text ? `?text=${encodeURIComponent(text)}` : '';
  return `https://wa.me/${digits}${q}`;
}

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

/** "25/12/2026" o "2026-12-25" → "2026-12-25". */
export function parseDate(v: string): string | null | undefined {
  const t = v.trim();
  if (!t) return null;
  if (DATE_RE.test(t)) return t;
  const m = t.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
  if (!m) return undefined;
  return `${m[3]}-${m[2].padStart(2, '0')}-${m[1].padStart(2, '0')}`;
}

export function showDate(d: string | null) {
  if (!d) return '';
  const [y, m, day] = d.split('-');
  return `${day}/${m}/${y}`;
}
