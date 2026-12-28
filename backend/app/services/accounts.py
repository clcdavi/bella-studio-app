"""Recuperar contraseña y eliminar cuenta."""

import hashlib
import hmac
import logging
import secrets
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.db import SessionLocal
from app.models import (
    ACTIVE_BOOKING_STATUSES,
    Booking,
    BookingStatus,
    GestionConnectCode,
    GestionIntegration,
    LoyaltyCredit,
    LoyaltyVisit,
    MercadoPagoAccount,
    PasswordReset,
    Promotion,
    PushToken,
    Salon,
    Service,
    ServicePhoto,
    Staff,
    StaffBlock,
    StaffSchedule,
    User,
)
from app.security import hash_password
from app.services import bookings as booking_rules
from app.services import email as mailer
from app.services import gestion, subscriptions
from app.services.availability import active_booking_clause
from app.services.media import media_root
from app.services.mercadopago import MercadoPagoError

log = logging.getLogger(__name__)

RESET_MINUTES = 15
RESET_MAX_ATTEMPTS = 5
DELETED_NAME = "Cuenta eliminada"


# ---------- Recuperar contraseña ----------
def _code_hash(user_id: uuid.UUID, code: str) -> str:
    secret = get_settings().jwt_secret.encode()
    return hmac.new(secret, f"reset:{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


async def send_reset_code(email: str) -> None:
    """Corre después de responder: ni el resultado ni la demora revelan si la cuenta existe."""
    async with SessionLocal() as db:
        user = await db.scalar(
            select(User).where(func.lower(User.email) == email, User.is_active.is_(True))
        )
        if user is None:
            return
        code = f"{secrets.randbelow(1_000_000):06d}"
        values = {
            "code_hash": _code_hash(user.id, code),
            "expires_at": datetime.now(UTC) + timedelta(minutes=RESET_MINUTES),
            "attempts": 0,
        }
        await db.execute(
            insert(PasswordReset)
            .values(user_id=user.id, **values)
            .on_conflict_do_update(index_elements=[PasswordReset.user_id], set_=values)
        )
        await db.commit()
    try:
        await mailer.send(
            user.email,
            "Tu código para cambiar la contraseña",
            f"Tu código de Bella Studio App: {code}\n\n"
            f"Vence en {RESET_MINUTES} minutos. No lo compartas con nadie.\n"
            "Si no lo pediste, ignorá este mensaje: tu contraseña no cambió.\n",
        )
    except OSError as exc:
        # Sin el detalle: la respuesta del servidor puede incluir el email.
        log.error("No se pudo enviar el código de recuperación: %s", type(exc).__name__)


async def reset_password(db: AsyncSession, email: str, code: str, password: str) -> User | None:
    """Cambia la contraseña y cierra todas las sesiones. None = código incorrecto o vencido."""
    user_id = await db.scalar(
        select(User.id).where(func.lower(User.email) == email, User.is_active.is_(True))
    )
    if user_id is None:
        return None
    # Cuenta el intento antes de comparar, en una sola sentencia: no se puede esquivar el tope
    # mandando pedidos simultáneos.
    code_hash = await db.scalar(
        update(PasswordReset)
        .where(
            PasswordReset.user_id == user_id,
            PasswordReset.expires_at > datetime.now(UTC),
            PasswordReset.attempts < RESET_MAX_ATTEMPTS,
        )
        .values(attempts=PasswordReset.attempts + 1)
        .returning(PasswordReset.code_hash)
    )
    await db.commit()
    if code_hash is None or not hmac.compare_digest(code_hash, _code_hash(user_id, code)):
        return None

    user = await _lock_user(db, user_id)
    # Un solo uso: si dos pedidos traen el mismo código, solo uno logra borrarlo.
    used = await db.scalar(
        delete(PasswordReset)
        .where(PasswordReset.user_id == user_id, PasswordReset.code_hash == code_hash)
        .returning(PasswordReset.user_id)
    )
    if used is None or not user.is_active:
        await db.rollback()
        return None
    user.password_hash = hash_password(password)
    user.token_version += 1
    # Los demás dispositivos quedan sin sesión: que tampoco sigan recibiendo avisos.
    await db.execute(delete(PushToken).where(PushToken.user_id == user_id))
    await db.commit()
    return user


# ---------- Eliminar cuenta ----------
@dataclass
class DeletedAccount:
    # (turno cancelado, hay que devolver la seña)
    cancelled: list[tuple[uuid.UUID, bool]] = field(default_factory=list)
    salon_ids: list[uuid.UUID] = field(default_factory=list)


async def _lock_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    return (
        await db.scalars(
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).one()


async def delete_account(db: AsyncSession, user_id: uuid.UUID) -> DeletedAccount:
    """Borra los datos personales y cierra la cuenta. Hace commit.

    La fila queda anónima en vez de borrarse: los turnos y pagos son también registros del
    salón (o de sus clientas) y se irían en cascada.
    """
    now = datetime.now(UTC)
    result = DeletedAccount()
    await booking_rules.lock_client(db, user_id)
    user = await _lock_user(db, user_id)
    if not user.is_active:  # otro pedido simultáneo ya la eliminó
        await db.rollback()
        return result

    # El lock espera a las reservas en curso y frena las nuevas hasta despublicar.
    salons = list(
        await db.scalars(
            select(Salon).where(Salon.owner_id == user_id).order_by(Salon.id).with_for_update()
        )
    )
    result.salon_ids = [s.id for s in salons]
    if salons:
        waiting = await db.scalar(
            select(func.count()).where(
                Booking.salon_id.in_(result.salon_ids),
                Booking.client_id != user_id,
                Booking.ends_at > now,
                active_booking_clause(now),
            )
        )
        if waiting:
            await db.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Tu salón tiene {waiting} turno{'s' if waiting > 1 else ''} por atender. "
                "Atendelos o cancelalos antes de eliminar la cuenta.",
            )

    # Primero, y si falla no se elimina nada: nadie debe seguir pagando sin cuenta.
    try:
        for salon in salons:
            await subscriptions.cancel(db, salon.id)
    except MercadoPagoError:
        await db.rollback()
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "No pudimos cancelar tu suscripción en Mercado Pago. Probá de nuevo en un rato.",
        ) from None

    await _cancel_upcoming(db, user_id, now, result)
    await db.execute(update(Booking).where(Booking.client_id == user_id).values(client_notes=None))
    for model in (LoyaltyVisit, LoyaltyCredit):
        await db.execute(delete(model).where(model.client_id == user_id))
    for model in (PushToken, PasswordReset):
        await db.execute(delete(model).where(model.user_id == user_id))
    if salons:
        await _close_salons(db, salons)

    user.email = f"deleted-{user_id}@cuenta-eliminada.invalid"
    user.full_name = DELETED_NAME
    user.phone = None
    user.password_hash = hash_password(secrets.token_urlsafe(32))
    user.token_version += 1
    user.is_active = False
    user.deleted_at = now
    await db.commit()
    return result


async def _cancel_upcoming(
    db: AsyncSession, user_id: uuid.UUID, now: datetime, result: DeletedAccount
) -> None:
    upcoming = await db.scalars(
        select(Booking)
        .where(
            Booking.client_id == user_id,
            Booking.status.in_(ACTIVE_BOOKING_STATUSES),
            Booking.starts_at > now,
        )
        .options(selectinload(Booking.salon))
        .order_by(Booking.id)
        .with_for_update()
    )
    for booking in upcoming.all():
        # Mismas reglas que cancelar a mano: fuera de plazo, la seña queda para el salón.
        in_time = booking.starts_at - now >= timedelta(hours=booking.salon.cancellation_hours)
        refund = await booking_rules.cancel(
            db, booking, refund=in_time or booking.status == BookingStatus.pending_deposit
        )
        await gestion.enqueue(db, booking)
        result.cancelled.append((booking.id, refund))


async def _close_salons(db: AsyncSession, salons: list[Salon]) -> None:
    """Saca el salón de la app. Queda el nombre, para el historial de sus clientas."""
    ids = [s.id for s in salons]
    for salon in salons:
        salon.is_published = False
        salon.loyalty_enabled = False
        for name in (
            *("description", "logo_url", "cover_url", "phone", "whatsapp", "email", "instagram"),
            *("address", "latitude", "longitude", "loyalty_prize", "loyalty_art_url"),
        ):
            setattr(salon, name, None)
    staff_ids = select(Staff.id).where(Staff.salon_id.in_(ids))
    service_ids = select(Service.id).where(Service.salon_id.in_(ids))
    await db.execute(delete(StaffSchedule).where(StaffSchedule.staff_id.in_(staff_ids)))
    await db.execute(delete(ServicePhoto).where(ServicePhoto.service_id.in_(service_ids)))
    for model in (
        Promotion,
        StaffBlock,
        MercadoPagoAccount,
        GestionIntegration,
        GestionConnectCode,
    ):
        await db.execute(delete(model).where(model.salon_id.in_(ids)))
    await db.execute(
        update(Staff)
        .where(Staff.salon_id.in_(ids))
        .values(name="Profesional", photo_url=None, external_ref=None, is_active=False)
    )


def remove_media(salon_ids: list[uuid.UUID]) -> None:
    for salon_id in salon_ids:
        folder = media_root() / str(salon_id)
        try:
            shutil.rmtree(folder)
        except FileNotFoundError:
            pass
        except OSError:
            log.exception("No se pudieron borrar las fotos del salón %s", salon_id)
