"""Reglas de turnos compartidas por la app, el panel y la integración."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Booking, BookingStatus, Payment, PaymentStatus


async def lock_client(db: AsyncSession, client_id: uuid.UUID) -> None:
    """Serializa, hasta el fin de la transacción, lo que cambia los turnos de una clienta."""
    key = func.hashtextextended(f"bookings:{client_id}", 0)
    await db.execute(select(func.pg_advisory_xact_lock(key)))


async def cancel(db: AsyncSession, booking: Booking, refund: bool = True) -> bool:
    """Cancela por decisión de una persona. No hace commit.

    `refund=False`: canceló fuera de plazo y la seña paga queda para el salón.

    Devuelve True si había una seña paga: queda marcada para que el salón la devuelva.
    """
    booking.status = BookingStatus.cancelled
    booking.cancelled_at = datetime.now(UTC)
    # Sin vencimiento: un pago tardío no debe reactivar un turno cancelado a propósito.
    booking.hold_expires_at = None
    if not refund:
        return False
    refunds = await db.execute(
        update(Payment)
        .where(Payment.booking_id == booking.id, Payment.status == PaymentStatus.approved)
        .values(status=PaymentStatus.refund_needed)
        .returning(Payment.id)
    )
    return bool(refunds.all())
