export type Role = 'client' | 'owner' | 'admin';

export interface User {
  id: string;
  email: string;
  full_name: string;
  phone: string | null;
  role: Role;
}

export interface SalonSummary {
  id: string;
  slug: string;
  name: string;
  city: string | null;
  logo_url: string | null;
  cover_url: string | null;
  address: string | null;
  latitude: number | null;
  longitude: number | null;
  distance_km: number | null;
}

export interface PublicService {
  id: string;
  name: string;
  description: string | null;
  category: string | null;
  duration_minutes: number;
  price_cents: number | null;
  /** Precio sin promo; solo viene si hay descuento. */
  list_price_cents: number | null;
  deposit_cents: number | null;
  /** Viene aunque el salón oculte precios. */
  requires_deposit: boolean;
  photos: string[];
}

export interface PublicStaff {
  id: string;
  name: string;
  photo_url: string | null;
}

export interface Promotion {
  id: string;
  title: string;
  description: string | null;
  image_url: string | null;
  service_id: string | null;
  discount_percent: number | null;
  starts_on: string | null;
  ends_on: string | null;
  /** Días del turno en que vale: 0=lunes … 6=domingo. Vacío = todos. */
  weekdays: number[];
  /** false = solo se anuncia, no descuenta. */
  auto_apply: boolean;
  is_active: boolean;
}

export interface PublicSalon extends SalonSummary {
  description: string | null;
  phone: string | null;
  whatsapp: string | null;
  email: string | null;
  instagram: string | null;
  timezone: string;
  cancellation_hours: number;
  /** Se puede pagar la seña o el total con Mercado Pago. */
  online_payment: boolean;
  services: PublicService[];
  staff: PublicStaff[];
  promotions: Promotion[];
}

export interface DayAvailability {
  date: string;
  free_slots: number;
  price_cents: number | null;
  list_price_cents: number | null;
  deposit_cents: number | null;
  requires_deposit: boolean;
}

export interface Slot {
  staff_id: string;
  staff_name: string | null;
  starts_at: string;
  ends_at: string;
}

export type BookingStatus = 'pending_deposit' | 'confirmed' | 'cancelled' | 'completed' | 'no_show';

export interface Booking {
  id: string;
  salon_id: string;
  service_id: string;
  staff_id: string;
  client_id: string;
  starts_at: string;
  ends_at: string;
  status: BookingStatus;
  price_cents: number;
  deposit_cents: number;
  hold_expires_at: string | null;
  client_notes: string | null;
  /** false = la seña se coordina con el salón. */
  deposit_online: boolean;
}

export interface BookingDetail extends Booking {
  salon_name: string;
  salon_slug: string;
  salon_timezone: string;
  service_name: string;
  staff_name: string;
  client_name: string | null;
  client_phone: string | null;
  payment_status: 'pending' | 'approved' | 'rejected' | 'cancelled' | 'refunded' | 'refund_needed' | null;
  /** Acreditado por Mercado Pago. */
  paid_cents: number;
  /** Pagado por adelantado en el salón. */
  collected_cents: number;
  /** El salón ya cobró todo. */
  settled: boolean;
  /** Lo que falta pagar. */
  due_cents: number;
}

// ---------- Panel del dueño ----------
export type VisibilityField = 'phone' | 'whatsapp' | 'email' | 'instagram' | 'address' | 'prices' | 'staff';

export type ReviewStatus = 'pending' | 'approved' | 'suspended';

export interface AdminSalon {
  id: string;
  slug: string;
  name: string;
  city: string | null;
  address: string | null;
  cover_url: string | null;
  is_published: boolean;
  review_status: ReviewStatus;
  review_note: string | null;
  created_at: string;
  owner_name: string;
  owner_email: string;
  owner_phone: string | null;
  active_services: number;
  upcoming_bookings: number;
  subscription_status: 'trial' | 'pending' | 'active' | 'paused' | 'cancelled' | null;
  access_until: string | null;
  access_expired: boolean;
}

export interface OwnerSalon {
  id: string;
  slug: string;
  name: string;
  description: string | null;
  logo_url: string | null;
  cover_url: string | null;
  phone: string | null;
  whatsapp: string | null;
  email: string | null;
  instagram: string | null;
  address: string | null;
  city: string | null;
  province: string | null;
  latitude: number | null;
  longitude: number | null;
  default_deposit_percent: number;
  cancellation_hours: number;
  timezone: string;
  visibility: Record<VisibilityField, boolean>;
  is_published: boolean;
  review_status: ReviewStatus;
  review_note: string | null;
  loyalty_enabled: boolean;
  loyalty_prize: string | null;
  loyalty_art_url: string | null;
  /** Abono que se paga en Gestión. null = sin límite. */
  gestion_access_until: string | null;
  access_expired: boolean;
}

export interface Photo {
  id: string;
  url: string;
  position: number;
}

export interface OwnerService {
  id: string;
  name: string;
  description: string | null;
  category: string | null;
  duration_minutes: number;
  price_cents: number;
  deposit_percent: number | null;
  is_active: boolean;
  position: number;
  photos: Photo[];
  /** Nombre, precio y duración se cambian en Gestión. */
  from_gestion: boolean;
}

export interface ScheduleBlock {
  weekday: number;
  start_time: string;
  end_time: string;
}

export interface OwnerStaff {
  id: string;
  name: string;
  photo_url: string | null;
  is_active: boolean;
  external_ref: string | null;
  service_ids: string[];
  schedule: ScheduleBlock[];
  /** El nombre se cambia en Gestión. */
  from_gestion: boolean;
}

/** Turno por teléfono, feriado o vacaciones. Sin profesional = todo el salón. */
export interface OwnerBlock {
  id: string;
  staff_id: string | null;
  staff_name: string | null;
  starts_at: string;
  ends_at: string;
  note: string | null;
  from_gestion: boolean;
}

// ---------- Tarjeta de premios ----------
export type RewardKind = 'bonus' | 'prize';

export interface LoyaltyCard {
  salon_id: string;
  salon_slug: string;
  salon_name: string;
  art_url: string | null;
  card_number: number;
  size: number;
  bonus_at: number;
  /** Círculos ya raspados de esta tarjeta. */
  scratched: number;
  /** Listos para raspar; puede incluir los de la próxima tarjeta. */
  available: number;
  next_visit: number | null;
  prize: string | null;
  /** Saldo de Bella Dólar: centavos, o centésimos de punto si es porcentaje. */
  credit: { kind: 'pesos' | 'percent'; amount: number } | null;
  /** Ganados y todavía no entregados por el salón. */
  rewards: { id: string; kind: RewardKind }[];
}

export interface ScratchResult {
  position: number;
  kind: 'heart' | RewardKind;
  card: LoyaltyCard;
}

export interface OwnerReward {
  id: string;
  kind: RewardKind;
  client_name: string;
  client_phone: string | null;
  scratched_at: string;
}
