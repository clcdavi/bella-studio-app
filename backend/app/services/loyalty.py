"""Tarjeta de premios: 10 círculos, uno por turno realizado.

El 5 da un Bella Dólar y el 10 el premio del salón. El servidor decide qué hay en cada
círculo y cuántos están habilitados; la app solo muestra el raspado.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Booking, LoyaltyCredit, LoyaltyVisit, Salon

CARD_SIZE = 10
BONUS_AT = 5
BONUS, PRIZE, HEART = "bonus", "prize", "heart"


def position(number: int) -> int:
    return (number - 1) % CARD_SIZE + 1


def card_of(number: int) -> int:
    return (number - 1) // CARD_SIZE + 1


def kind_of(number: int) -> str:
    return {BONUS_AT: BONUS, CARD_SIZE: PRIZE}.get(position(number), HEART)


def is_kind(kind_position: int):
    """Condición SQL: visitas que caen en esa posición de la tarjeta."""
    return LoyaltyVisit.number % CARD_SIZE == kind_position % CARD_SIZE


async def lock(db: AsyncSession, salon_id: uuid.UUID, client_id: uuid.UUID) -> None:
    """Serializa los cambios de una tarjeta hasta el fin de la transacción."""
    key = func.hashtextextended(f"loyalty:{salon_id}:{client_id}", 0)
    await db.execute(select(func.pg_advisory_xact_lock(key)))


async def grant(
    db: AsyncSession,
    salon_id: uuid.UUID,
    client_id: uuid.UUID,
    *,
    booking_id: uuid.UUID | None = None,
    external_ref: str | None = None,
) -> bool:
    """Habilita un círculo. Idempotente por origen. No hace commit."""
    enabled = await db.scalar(select(Salon.loyalty_enabled).where(Salon.id == salon_id))
    if not enabled:
        return False
    await lock(db, salon_id, client_id)
    same = (
        LoyaltyVisit.booking_id == booking_id
        if booking_id
        else (LoyaltyVisit.salon_id == salon_id) & (LoyaltyVisit.external_ref == external_ref)
    )
    if await db.scalar(select(LoyaltyVisit.id).where(same)):
        return False
    last = await db.scalar(
        select(func.max(LoyaltyVisit.number)).where(
            LoyaltyVisit.salon_id == salon_id, LoyaltyVisit.client_id == client_id
        )
    )
    db.add(
        LoyaltyVisit(
            salon_id=salon_id,
            client_id=client_id,
            number=(last or 0) + 1,
            booking_id=booking_id,
            external_ref=external_ref,
        )
    )
    await db.flush()
    return True


async def grant_booking(db: AsyncSession, booking: Booking) -> bool:
    return await grant(db, booking.salon_id, booking.client_id, booking_id=booking.id)


async def set_credit(
    db: AsyncSession, salon_id: uuid.UUID, client_id: uuid.UUID, kind: str, amount: int
) -> None:
    """Guarda el saldo que informa Gestión. Si aumentó, el Bella Dólar ganado ya se entregó."""
    await lock(db, salon_id, client_id)
    now = datetime.now(UTC)
    credit = await db.get(LoyaltyCredit, (salon_id, client_id))
    if credit is None:
        credit = LoyaltyCredit(salon_id=salon_id, client_id=client_id, kind=kind, amount=0)
        db.add(credit)
    loaded = amount > 0 and (kind != credit.kind or amount > credit.amount)
    credit.kind, credit.amount = kind, amount
    if loaded:
        credit.loaded_at = now
        await db.execute(
            update(LoyaltyVisit)
            .where(
                LoyaltyVisit.salon_id == salon_id,
                LoyaltyVisit.client_id == client_id,
                LoyaltyVisit.scratched_at.is_not(None),
                LoyaltyVisit.delivered_at.is_(None),
                is_kind(BONUS_AT),
            )
            .values(delivered_at=now)
        )


async def scratch(
    db: AsyncSession, salon_id: uuid.UUID, client_id: uuid.UUID, number: int
) -> LoyaltyVisit | None:
    """Raspa el círculo `number`. Se raspan en orden; repetir el pedido no cambia nada."""
    await lock(db, salon_id, client_id)
    mine = (LoyaltyVisit.salon_id == salon_id, LoyaltyVisit.client_id == client_id)
    visit = await db.scalar(select(LoyaltyVisit).where(*mine, LoyaltyVisit.number == number))
    if visit is None or visit.scratched_at:
        return visit
    first = await db.scalar(
        select(func.min(LoyaltyVisit.number)).where(*mine, LoyaltyVisit.scratched_at.is_(None))
    )
    if first != number:
        return None
    now = datetime.now(UTC)
    visit.scratched_at = now
    if kind_of(number) == BONUS:
        # El salón pudo cargar el saldo al cobrar, antes de que la clienta raspe.
        credit = await db.get(LoyaltyCredit, (salon_id, client_id))
        if credit and credit.loaded_at and credit.loaded_at >= visit.created_at:
            visit.delivered_at = now
    await db.flush()
    return visit
