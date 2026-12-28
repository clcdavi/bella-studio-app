import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app.models import VISIBILITY_FIELDS, BookingStatus, ReviewStatus, SubscriptionStatus, UserRole


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


MAX_PRICE_CENTS = 2_000_000_000  # entra en INTEGER


def not_null(*fields: str):
    """En un PATCH estos campos se pueden omitir, pero no mandar como null."""

    def check(cls, v):
        if v is None:
            raise ValueError("No puede quedar vacío")
        return v

    return field_validator(*fields, mode="before")(classmethod(check))


# ---------- Auth ----------
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    role: UserRole = UserRole.client

    @field_validator("role")
    @classmethod
    def no_admin(cls, v: UserRole) -> UserRole:
        if v == UserRole.admin:
            raise ValueError("Rol no permitido")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class ForgotPasswordIn(BaseModel):
    email: EmailStr


class ResetPasswordIn(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^[0-9]{6}$")
    password: str = Field(min_length=8, max_length=128)


class DeleteAccountIn(BaseModel):
    password: str = Field(max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(ORM):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    phone: str | None
    role: UserRole


# ---------- Salón (dueño) ----------
class SalonBase(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = None
    logo_url: str | None = Field(default=None, max_length=500)
    cover_url: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=40)
    whatsapp: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    instagram: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=80)
    province: str | None = Field(default=None, max_length=80)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    default_deposit_percent: int = Field(default=0, ge=0, le=100)
    cancellation_hours: int = Field(default=24, ge=0, le=168)


class SalonCreate(SalonBase):
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9-]{3,80}$")


class SalonUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = None
    logo_url: str | None = Field(default=None, max_length=500)
    cover_url: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=40)
    whatsapp: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    instagram: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=80)
    province: str | None = Field(default=None, max_length=80)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    default_deposit_percent: int | None = Field(default=None, ge=0, le=100)
    cancellation_hours: int | None = Field(default=None, ge=0, le=168)
    is_published: bool | None = None
    loyalty_enabled: bool | None = None
    loyalty_prize: str | None = Field(default=None, max_length=120)
    loyalty_art_url: str | None = Field(default=None, max_length=500)

    _no_null = not_null(
        "name", "default_deposit_percent", "cancellation_hours", "is_published", "loyalty_enabled"
    )


class VisibilityIn(BaseModel):
    """Campo → visible para clientes. Solo se actualizan los campos enviados."""

    model_config = ConfigDict(extra="forbid")
    phone: bool | None = None
    whatsapp: bool | None = None
    email: bool | None = None
    instagram: bool | None = None
    address: bool | None = None
    prices: bool | None = None
    staff: bool | None = None


class SalonOwnerOut(ORM, SalonBase):
    id: uuid.UUID
    slug: str
    timezone: str
    visibility: dict[str, bool]
    is_published: bool
    review_status: ReviewStatus
    review_note: str | None
    loyalty_enabled: bool
    loyalty_prize: str | None
    loyalty_art_url: str | None
    # Abono que se paga en Gestión. None = sin límite.
    gestion_access_until: datetime | None
    access_expired: bool


# ---------- Servicios ----------
class ServiceIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = None
    category: str | None = Field(default=None, max_length=60)
    duration_minutes: int = Field(gt=0, le=600)
    price_cents: int = Field(ge=0, le=MAX_PRICE_CENTS)
    deposit_percent: int | None = Field(default=None, ge=0, le=100)
    is_active: bool = True
    position: int = Field(default=0, ge=0, le=10_000)


class ServiceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = None
    category: str | None = Field(default=None, max_length=60)
    duration_minutes: int | None = Field(default=None, gt=0, le=600)
    price_cents: int | None = Field(default=None, ge=0, le=MAX_PRICE_CENTS)
    deposit_percent: int | None = Field(default=None, ge=0, le=100)
    is_active: bool | None = None
    position: int | None = Field(default=None, ge=0, le=10_000)

    _no_null = not_null("name", "duration_minutes", "price_cents", "is_active", "position")


class PhotoIn(BaseModel):
    url: str = Field(max_length=500)
    position: int = Field(default=0, ge=0, le=10_000)


class PhotoOut(ORM):
    id: uuid.UUID
    url: str
    position: int


class ServiceOwnerOut(ORM):
    id: uuid.UUID
    name: str
    description: str | None
    category: str | None
    duration_minutes: int
    price_cents: int
    deposit_percent: int | None
    is_active: bool
    position: int
    photos: list[PhotoOut]
    # Nombre, precio y duración se cambian en Gestión.
    from_gestion: bool = False


# ---------- Staff ----------
class ScheduleBlock(BaseModel):
    weekday: int = Field(ge=0, le=6, description="0=lunes … 6=domingo")
    start_time: time
    end_time: time


class StaffIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    photo_url: str | None = Field(default=None, max_length=500)
    is_active: bool = True
    service_ids: list[uuid.UUID] = []
    schedule: list[ScheduleBlock] = []
    # Id de la profesional en Bella Studio Gestión. Omitido = no se cambia.
    external_ref: str | None = Field(default=None, max_length=64)


class StaffOwnerOut(ORM):
    id: uuid.UUID
    name: str
    photo_url: str | None
    is_active: bool
    external_ref: str | None = None
    service_ids: list[uuid.UUID]
    schedule: list[ScheduleBlock]
    # El nombre se cambia en Gestión.
    from_gestion: bool = False


# ---------- Promos ----------
class PromotionIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    description: str | None = None
    image_url: str | None = Field(default=None, max_length=500)
    service_id: uuid.UUID | None = None
    discount_percent: int | None = Field(default=None, ge=1, le=100)
    starts_on: date | None = None
    ends_on: date | None = None
    # Días del turno en que vale (0=lunes … 6=domingo). Vacío = todos.
    weekdays: list[Annotated[int, Field(ge=0, le=6)]] = []
    # False = solo se anuncia, no descuenta.
    auto_apply: bool = True
    is_active: bool = True

    @field_validator("weekdays")
    @classmethod
    def _unique_days(cls, v: list[int]) -> list[int]:
        return sorted(set(v))


class PromotionOut(ORM, PromotionIn):
    id: uuid.UUID


# ---------- Vista pública ----------
class PublicService(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    category: str | None
    duration_minutes: int
    price_cents: int | None  # con promo aplicada; None si el salón oculta precios
    list_price_cents: int | None = None  # precio sin promo, solo si hay descuento
    deposit_cents: int | None
    # Se informa aunque el salón oculte precios, para que la seña no sorprenda al reservar.
    requires_deposit: bool = False
    photos: list[str]


class PublicStaff(BaseModel):
    id: uuid.UUID
    name: str
    photo_url: str | None


class PublicSalonSummary(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    city: str | None
    logo_url: str | None
    cover_url: str | None
    address: str | None
    latitude: float | None
    longitude: float | None
    distance_km: float | None = None


class PublicSalon(PublicSalonSummary):
    description: str | None
    phone: str | None
    whatsapp: str | None
    email: str | None
    instagram: str | None
    timezone: str
    cancellation_hours: int
    # Se puede pagar la seña o el total con Mercado Pago.
    online_payment: bool = False
    services: list[PublicService]
    staff: list[PublicStaff]
    promotions: list[PromotionOut]


# ---------- Turnos ----------
class Slot(BaseModel):
    staff_id: uuid.UUID
    staff_name: str | None
    starts_at: datetime
    ends_at: datetime


class DayAvailability(BaseModel):
    date: date
    free_slots: int
    # Precio de un turno de ese día, con promo. None si el salón oculta precios.
    price_cents: int | None = None
    list_price_cents: int | None = None
    deposit_cents: int | None = None
    requires_deposit: bool = False


class BookingIn(BaseModel):
    service_id: uuid.UUID
    starts_at: datetime
    staff_id: uuid.UUID | None = None
    client_notes: str | None = Field(default=None, max_length=500)

    @field_validator("starts_at")
    @classmethod
    def tz_aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("starts_at debe incluir zona horaria")
        return v


class BookingOut(ORM):
    id: uuid.UUID
    salon_id: uuid.UUID
    service_id: uuid.UUID
    staff_id: uuid.UUID
    client_id: uuid.UUID
    starts_at: datetime
    ends_at: datetime
    status: BookingStatus
    price_cents: int
    deposit_cents: int
    hold_expires_at: datetime | None
    client_notes: str | None
    # False = la seña se coordina con el salón (sin Mercado Pago vinculado).
    deposit_online: bool = False


class BookingDetailOut(BookingOut):
    """Turno con nombres para listas (cliente y agenda del dueño)."""

    salon_name: str
    salon_slug: str
    salon_timezone: str
    service_name: str
    staff_name: str
    client_name: str | None = None
    client_phone: str | None = None
    # Estado del pago online (None = sin pago online).
    payment_status: str | None = None
    paid_cents: int = 0  # por Mercado Pago
    collected_cents: int = 0  # por adelantado en el salón
    settled: bool = False  # el salón ya cobró todo
    due_cents: int = 0  # lo que falta

    @classmethod
    def from_booking(
        cls, b, include_client: bool = False, deposit_online: bool = False
    ) -> "BookingDetailOut":
        # Puede haber varios intentos: primero lo que requiere acción, después lo pago.
        paid = {p.status.value for p in b.payments}
        payment_status = next(
            (s for s in ("refund_needed", "approved") if s in paid),
            b.payments[-1].status.value if b.payments else None,
        )
        return cls.model_validate(
            {
                **BookingOut.model_validate(b).model_dump(),
                "salon_name": b.salon.name,
                "salon_slug": b.salon.slug,
                "salon_timezone": b.salon.timezone,
                "service_name": b.service.name,
                "staff_name": b.staff.name,
                "client_name": b.client.full_name if include_client else None,
                "client_phone": b.client.phone if include_client else None,
                "payment_status": payment_status,
                "deposit_online": deposit_online,
                "paid_cents": b.paid_cents,
                "collected_cents": b.collected_cents,
                "settled": b.settled,
                "due_cents": b.due_cents,
            }
        )


class PayIn(BaseModel):
    # total = todo lo que falta, haya pagado la seña o no.
    kind: Literal["deposit", "total"]


class BookingStatusIn(BaseModel):
    status: BookingStatus


# ---------- Administración ----------
class ReviewIn(BaseModel):
    status: Literal["approved", "suspended"]
    note: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _reason(self) -> "ReviewIn":
        self.note = (self.note or "").strip() or None
        if self.status == "suspended" and not self.note:
            raise ValueError("Falta el motivo")
        return self


class AdminSalonOut(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    city: str | None
    address: str | None
    cover_url: str | None
    is_published: bool
    review_status: ReviewStatus
    review_note: str | None
    created_at: datetime
    owner_name: str
    owner_email: str
    owner_phone: str | None
    active_services: int
    upcoming_bookings: int
    # None = sin prueba ni suscripción
    subscription_status: SubscriptionStatus | None
    access_until: datetime | None
    # Abono que se paga en Gestión: vencido, el salón no se ve.
    access_expired: bool


# ---------- Suscripción del salón ----------
class SubscribeIn(BaseModel):
    # Tiene que ser el de la cuenta de Mercado Pago que paga: si no coincide, la rechazan.
    payer_email: EmailStr


class SubscriptionOut(BaseModel):
    enabled: bool
    price_cents: int | None
    trial_days: int
    status: SubscriptionStatus = SubscriptionStatus.trial
    trial_ends_at: datetime | None = None  # None = la prueba empieza al publicar
    paid_until: datetime | None = None
    access_until: datetime | None = None
    expired: bool = False


# ---------- Horarios ocupados ----------
class OwnerBlockIn(BaseModel):
    """Turno por teléfono, feriado o vacaciones. Sin profesional = todo el salón."""

    staff_id: uuid.UUID | None = None
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    note: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _range(self) -> "OwnerBlockIn":
        if self.ends_at <= self.starts_at:
            raise ValueError("El fin debe ser posterior al inicio")
        if self.ends_at - self.starts_at > timedelta(days=366):
            raise ValueError("Máximo un año")
        return self


class OwnerBlockOut(BaseModel):
    id: uuid.UUID
    staff_id: uuid.UUID | None
    staff_name: str | None
    starts_at: datetime
    ends_at: datetime
    note: str | None
    from_gestion: bool  # se administra desde Gestión, acá solo se muestra


# ---------- Tarjeta de premios ----------
class LoyaltyCreditOut(ORM):
    kind: Literal["pesos", "percent"]
    amount: int  # centavos, o centésimos de punto si es porcentaje


class LoyaltyRewardOut(BaseModel):
    id: uuid.UUID
    kind: Literal["bonus", "prize"]


class LoyaltyCardOut(BaseModel):
    salon_id: uuid.UUID
    salon_slug: str
    salon_name: str
    art_url: str | None
    card_number: int
    size: int
    bonus_at: int
    scratched: int  # círculos ya raspados de esta tarjeta
    available: int  # círculos listos para raspar (puede incluir los de la próxima tarjeta)
    next_visit: int | None  # correlativo a mandar al raspar
    prize: str | None
    credit: LoyaltyCreditOut | None
    rewards: list[LoyaltyRewardOut]  # ganados y todavía no entregados


class ScratchIn(BaseModel):
    visit: int = Field(ge=1)


class ScratchOut(BaseModel):
    position: int
    kind: Literal["heart", "bonus", "prize"]
    card: LoyaltyCardOut


class OwnerRewardOut(BaseModel):
    id: uuid.UUID
    kind: Literal["bonus", "prize"]
    client_name: str
    client_phone: str | None
    scratched_at: datetime


assert set(VisibilityIn.model_fields) == set(VISIBILITY_FIELDS)
