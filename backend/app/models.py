"""Modelos del marketplace. Base propia, separada de Bella Studio Gestión."""

import enum
import uuid
from datetime import UTC, date, datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Table,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _uuid() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class UserRole(enum.StrEnum):
    client = "client"
    owner = "owner"
    admin = "admin"


class BookingStatus(enum.StrEnum):
    pending_deposit = "pending_deposit"  # esperando pago de seña; bloquea el horario
    confirmed = "confirmed"
    cancelled = "cancelled"
    completed = "completed"
    no_show = "no_show"


ACTIVE_BOOKING_STATUSES = (BookingStatus.pending_deposit, BookingStatus.confirmed)

# Campos del perfil que el dueño puede mostrar u ocultar a los clientes.
VISIBILITY_FIELDS = (
    "phone",
    "whatsapp",
    "email",
    "instagram",
    "address",
    "prices",
    "staff",
)
DEFAULT_VISIBILITY = {field: True for field in VISIBILITY_FIELDS}


class User(Timestamped, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = _uuid()
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(40))
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role"), default=UserRole.client
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Sube al cambiar la contraseña: los tokens emitidos con otra versión dejan de valer.
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    # Cuenta eliminada por su dueña: la fila queda anónima para conservar el historial.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    salons: Mapped[list["Salon"]] = relationship(back_populates="owner")


class ReviewStatus(enum.StrEnum):
    pending = "pending"  # espera aprobación
    approved = "approved"
    suspended = "suspended"  # lo sacó administración; la dueña no puede revertirlo


class Salon(Timestamped, Base):
    __tablename__ = "salons"

    id: Mapped[uuid.UUID] = _uuid()
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    logo_url: Mapped[str | None] = mapped_column(String(500))
    cover_url: Mapped[str | None] = mapped_column(String(500))
    phone: Mapped[str | None] = mapped_column(String(40))
    whatsapp: Mapped[str | None] = mapped_column(String(40))
    email: Mapped[str | None] = mapped_column(String(255))
    instagram: Mapped[str | None] = mapped_column(String(80))
    address: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(80), index=True)
    province: Mapped[str | None] = mapped_column(String(80))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    timezone: Mapped[str] = mapped_column(String(64), default="America/Argentina/Buenos_Aires")
    visibility: Mapped[dict] = mapped_column(JSONB, default=lambda: dict(DEFAULT_VISIBILITY))
    # Seña por defecto en % del precio (0 = sin seña). Cada servicio puede sobreescribirla.
    default_deposit_percent: Mapped[int] = mapped_column(SmallInteger, default=0)
    cancellation_hours: Mapped[int] = mapped_column(SmallInteger, default=24)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    # Decisión de administración, aparte de `is_published`, que maneja la dueña.
    review_status: Mapped[ReviewStatus] = mapped_column(
        Enum(ReviewStatus, name="salon_review_status"),
        default=ReviewStatus.approved,
        server_default=ReviewStatus.approved.value,
        index=True,
    )
    review_note: Mapped[str | None] = mapped_column(String(300))  # motivo, lo ve la dueña
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # Tarjeta de premios virtual: cada turno realizado habilita un círculo para raspar.
    loyalty_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    loyalty_prize: Mapped[str | None] = mapped_column(String(120))
    # Fondo propio de la tarjeta (con el logo). Vacío = fondo genérico con el nombre.
    loyalty_art_url: Mapped[str | None] = mapped_column(String(500))
    # Hasta cuándo vale el abono que se paga en Gestión. Vacío = sin límite. Se conserva al
    # desvincular: desconectarse no es una forma de no pagar.
    gestion_access_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    owner: Mapped[User] = relationship(back_populates="salons")
    services: Mapped[list["Service"]] = relationship(
        back_populates="salon", cascade="all, delete-orphan", order_by="Service.position"
    )
    staff: Mapped[list["Staff"]] = relationship(
        back_populates="salon", cascade="all, delete-orphan"
    )
    promotions: Mapped[list["Promotion"]] = relationship(
        back_populates="salon", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("default_deposit_percent BETWEEN 0 AND 100", name="deposit_percent_range"),
    )

    @property
    def access_expired(self) -> bool:
        until = self.gestion_access_until
        return until is not None and until <= datetime.now(UTC)


staff_services = Table(
    "staff_services",
    Base.metadata,
    Column("staff_id", ForeignKey("staff.id", ondelete="CASCADE"), primary_key=True),
    Column("service_id", ForeignKey("services.id", ondelete="CASCADE"), primary_key=True),
)


class Service(Timestamped, Base):
    __tablename__ = "services"

    id: Mapped[uuid.UUID] = _uuid()
    salon_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("salons.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(60), index=True)
    duration_minutes: Mapped[int] = mapped_column(SmallInteger)
    # Montos en centavos de ARS para evitar errores de redondeo.
    price_cents: Mapped[int] = mapped_column(Integer)
    deposit_percent: Mapped[int | None] = mapped_column(SmallInteger)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(SmallInteger, default=0)
    # Id del servicio en Bella Studio Gestión (integración opcional).
    external_ref: Mapped[str | None] = mapped_column(String(64))

    salon: Mapped[Salon] = relationship(back_populates="services")
    photos: Mapped[list["ServicePhoto"]] = relationship(
        back_populates="service",
        cascade="all, delete-orphan",
        order_by="ServicePhoto.position",
    )
    staff: Mapped[list["Staff"]] = relationship(secondary=staff_services, back_populates="services")

    __table_args__ = (
        UniqueConstraint("salon_id", "external_ref", name="service_external_ref"),
        CheckConstraint("duration_minutes > 0", name="duration_positive"),
        CheckConstraint("price_cents >= 0", name="price_non_negative"),
        CheckConstraint(
            "deposit_percent IS NULL OR deposit_percent BETWEEN 0 AND 100",
            name="deposit_percent_range",
        ),
    )


class ServicePhoto(Base):
    __tablename__ = "service_photos"

    id: Mapped[uuid.UUID] = _uuid()
    service_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("services.id", ondelete="CASCADE"), index=True
    )
    url: Mapped[str] = mapped_column(String(500))
    position: Mapped[int] = mapped_column(SmallInteger, default=0)

    service: Mapped[Service] = relationship(back_populates="photos")


class Staff(Timestamped, Base):
    __tablename__ = "staff"

    id: Mapped[uuid.UUID] = _uuid()
    salon_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("salons.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    photo_url: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Id de la profesional en Bella Studio Gestión (integración opcional).
    external_ref: Mapped[str | None] = mapped_column(String(64))

    salon: Mapped[Salon] = relationship(back_populates="staff")
    services: Mapped[list[Service]] = relationship(secondary=staff_services, back_populates="staff")
    schedule: Mapped[list["StaffSchedule"]] = relationship(
        back_populates="staff", cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("salon_id", "external_ref", name="staff_external_ref"),)


class StaffSchedule(Base):
    """Franja semanal de trabajo. weekday: 0=lunes … 6=domingo. Hora local del salón."""

    __tablename__ = "staff_schedules"

    id: Mapped[uuid.UUID] = _uuid()
    staff_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("staff.id", ondelete="CASCADE"), index=True
    )
    weekday: Mapped[int] = mapped_column(SmallInteger)
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)

    staff: Mapped[Staff] = relationship(back_populates="schedule")

    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_range"),
        CheckConstraint("end_time > start_time", name="time_order"),
    )


class Promotion(Timestamped, Base):
    __tablename__ = "promotions"

    id: Mapped[uuid.UUID] = _uuid()
    salon_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("salons.id", ondelete="CASCADE"), index=True
    )
    service_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("services.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(500))
    discount_percent: Mapped[int | None] = mapped_column(SmallInteger)
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    # Días del turno en que vale (0=lunes … 6=domingo). Vacío = todos.
    weekdays: Mapped[list[int]] = mapped_column(
        ARRAY(SmallInteger), default=list, server_default=text("'{}'")
    )
    # False = solo se anuncia; el salón aplica el descuento a mano.
    auto_apply: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    salon: Mapped[Salon] = relationship(back_populates="promotions")

    __table_args__ = (
        CheckConstraint(
            "discount_percent IS NULL OR discount_percent BETWEEN 1 AND 100",
            name="discount_range",
        ),
    )


class Booking(Timestamped, Base):
    __tablename__ = "bookings"

    id: Mapped[uuid.UUID] = _uuid()
    salon_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("salons.id", ondelete="CASCADE"), index=True
    )
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="RESTRICT"))
    staff_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    client_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[BookingStatus] = mapped_column(
        Enum(BookingStatus, name="booking_status"), index=True
    )
    price_cents: Mapped[int] = mapped_column(Integer)
    deposit_cents: Mapped[int] = mapped_column(Integer, default=0)
    # Pagado por adelantado en el salón, sin contar Mercado Pago. Lo informa Gestión.
    collected_cents: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    # El salón ya cobró la venta: no falta nada, aunque los montos no cierren.
    settled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    hold_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    client_notes: Mapped[str | None] = mapped_column(Text)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    service: Mapped[Service] = relationship()
    staff: Mapped[Staff] = relationship()
    salon: Mapped[Salon] = relationship()
    client: Mapped[User] = relationship()
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="booking", order_by="Payment.created_at"
    )

    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="time_order"),
        # Bloqueo de doble reserva a nivel base: dos turnos activos del mismo
        # profesional no pueden superponerse, aun con requests concurrentes.
        ExcludeConstraint(
            ("staff_id", "="),
            (text("tstzrange(starts_at, ends_at, '[)')"), "&&"),
            name="no_overlapping_bookings",
            using="gist",
            where=text("status IN ('pending_deposit', 'confirmed')"),
        ),
    )

    # Las dos necesitan `payments` cargado.
    @property
    def paid_cents(self) -> int:
        """Acreditado por Mercado Pago. Solo sube: una devolución no lo baja."""
        return sum(p.amount_cents for p in self.payments if p.approved_at)

    @property
    def due_cents(self) -> int:
        if self.settled:
            return 0
        return max(self.price_cents - self.paid_cents - self.collected_cents, 0)


class MercadoPagoAccount(Timestamped, Base):
    """Cuenta de Mercado Pago vinculada por el salón (OAuth). Tokens cifrados."""

    __tablename__ = "mercadopago_accounts"

    id: Mapped[uuid.UUID] = _uuid()
    salon_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("salons.id", ondelete="CASCADE"), unique=True
    )
    mp_user_id: Mapped[str] = mapped_column(String(40))
    access_token_enc: Mapped[str] = mapped_column(Text)
    refresh_token_enc: Mapped[str | None] = mapped_column(Text)
    public_key: Mapped[str | None] = mapped_column(String(120))
    live_mode: Mapped[bool] = mapped_column(Boolean, default=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SubscriptionStatus(enum.StrEnum):
    trial = "trial"  # todavía no se suscribió
    pending = "pending"  # empezó el alta y falta elegir el medio de pago
    active = "active"
    paused = "paused"  # Mercado Pago dejó de cobrar por pagos rechazados
    cancelled = "cancelled"


class SalonSubscription(Timestamped, Base):
    """Abono mensual del salón a la plataforma. Se crea al publicar por primera vez, con la
    prueba gratis. Vencido `access_until`, el salón deja de verse y de recibir turnos."""

    __tablename__ = "salon_subscriptions"

    salon_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("salons.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[SubscriptionStatus] = mapped_column(
        Enum(SubscriptionStatus, name="subscription_status"), default=SubscriptionStatus.trial
    )
    trial_ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Primera vez que quedó activa. No se renueva: evita sumar días de gracia dándose de baja.
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    access_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    preapproval_id: Mapped[str | None] = mapped_column(String(80), unique=True)
    price_cents: Mapped[int | None] = mapped_column(Integer)  # precio al suscribirse
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Vencimiento ya avisado, para avisar una sola vez cada uno.
    reminded_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PaymentStatus(enum.StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"
    refunded = "refunded"
    # Pago aprobado de un turno cancelado o ya no disponible: el salón debe devolverlo.
    refund_needed = "refund_needed"


class Payment(Timestamped, Base):
    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = _uuid()
    booking_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("bookings.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(20), default="mercadopago")
    preference_id: Mapped[str | None] = mapped_column(String(80), index=True)
    provider_payment_id: Mapped[str | None] = mapped_column(String(40), unique=True)
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="payment_status"), default=PaymentStatus.pending
    )
    amount_cents: Mapped[int] = mapped_column(Integer)
    # Primera vez que se acreditó. No se borra al devolverlo.
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    raw: Mapped[dict | None] = mapped_column(JSONB)

    booking: Mapped[Booking] = relationship(back_populates="payments")


class RateLimit(Base):
    """Contador de intentos por ventana. En la base para que valga entre procesos."""

    __tablename__ = "rate_limits"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    count: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class PasswordReset(Base):
    """Código vigente para cambiar la contraseña (uno por cuenta). Solo se guarda el hash."""

    __tablename__ = "password_resets"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)


class PushToken(Timestamped, Base):
    """Token de Expo Push de un dispositivo del usuario."""

    __tablename__ = "push_tokens"

    id: Mapped[uuid.UUID] = _uuid()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token: Mapped[str] = mapped_column(String(200), unique=True)
    platform: Mapped[str | None] = mapped_column(String(20))


# ---------- Integración con Bella Studio Gestión ----------
class GestionIntegration(Timestamped, Base):
    """Vínculo opcional de un salón con su instancia de Bella Studio Gestión.

    Gestión llama a la API del marketplace con `api_key` (guardamos solo el hash) y
    el marketplace le avisa cambios de turnos a `webhook_url`, firmados con
    `webhook_secret` (cifrado en la base).
    """

    __tablename__ = "gestion_integrations"

    id: Mapped[uuid.UUID] = _uuid()
    salon_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("salons.id", ondelete="CASCADE"), unique=True
    )
    api_key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    api_key_prefix: Mapped[str] = mapped_column(String(16))
    webhook_url: Mapped[str | None] = mapped_column(String(500))
    webhook_secret_enc: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_delivery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class GestionConnectCode(Base):
    """Código vigente para conectar con un toque (uno por salón). Solo se guarda el hash."""

    __tablename__ = "gestion_connect_codes"

    salon_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("salons.id", ondelete="CASCADE"), primary_key=True
    )
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


OWN_BLOCK_PREFIX = "app:"


class StaffBlock(Timestamped, Base):
    """Horario ocupado (turno por teléfono, feriado, vacaciones). Lo carga la dueña en la
    Agenda (`external_id` con prefijo OWN_BLOCK_PREFIX) o llega de Gestión. Sin
    profesional = ocupa a todo el salón."""

    __tablename__ = "staff_blocks"

    id: Mapped[uuid.UUID] = _uuid()
    salon_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("salons.id", ondelete="CASCADE"), index=True
    )
    staff_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff.id", ondelete="CASCADE"), index=True
    )
    external_id: Mapped[str] = mapped_column(String(64))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(String(200))

    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="time_order"),
        UniqueConstraint("salon_id", "external_id", name="staff_block_external_id"),
    )


class OutboxEvent(Base):
    """Bandeja de salida (patrón outbox): se escribe en la misma transacción que el
    cambio y el worker la entrega a Gestión con reintentos. Es de un turno o de un horario
    ocupado (`block_id`, sin clave foránea: el aviso de borrado sobrevive al horario)."""

    __tablename__ = "outbox_events"

    id: Mapped[uuid.UUID] = _uuid()
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    booking_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("bookings.id", ondelete="CASCADE")
    )
    block_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    event_type: Mapped[str] = mapped_column(String(40))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index(
            "ix_outbox_pending",
            "next_attempt_at",
            postgresql_where=text("delivered_at IS NULL"),
        ),
    )


# ---------- Tarjeta de premios ----------
class LoyaltyVisit(Base):
    """Una visita = un círculo para raspar. `number` es correlativo por clienta y salón:
    1-10 es la primera tarjeta, 11-20 la segunda, etc."""

    __tablename__ = "loyalty_visits"

    id: Mapped[uuid.UUID] = _uuid()
    salon_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salons.id", ondelete="CASCADE"))
    client_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    number: Mapped[int] = mapped_column(Integer)
    # Origen de la visita: turno de la app o turno cargado en Gestión.
    booking_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("bookings.id", ondelete="SET NULL"), unique=True
    )
    external_ref: Mapped[str | None] = mapped_column(String(64))
    scratched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    client: Mapped[User] = relationship()

    __table_args__ = (
        UniqueConstraint("salon_id", "client_id", "number", name="loyalty_visit_number"),
        UniqueConstraint("salon_id", "external_ref", name="loyalty_visit_external_ref"),
        CheckConstraint("number > 0", name="number_positive"),
    )


class LoyaltyCredit(Base):
    """Saldo de Bella Dólar que informa Gestión. Acá solo se muestra; se usa y descuenta allá."""

    __tablename__ = "loyalty_credits"

    salon_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("salons.id", ondelete="CASCADE"), primary_key=True
    )
    client_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(10))  # "pesos" | "percent"
    # Centavos si es en pesos; centésimos de punto si es porcentaje (12,5 % = 1250).
    amount: Mapped[int] = mapped_column(Integer)
    # Última vez que el salón cargó saldo (no cuando se gastó).
    loaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("amount >= 0", name="amount_non_negative"),
        CheckConstraint("kind IN ('pesos', 'percent')", name="kind_valid"),
    )
