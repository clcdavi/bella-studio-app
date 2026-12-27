"""Reglas de turnos compartidas por la app, el panel y la integración."""

from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Booking, BookingStatus, Payment, PaymentStatus


async def cancel(db: AsyncSession, booking: Booking) -> bool:
    """Cancela por decisión de una persona. No hace commit.

    Devuelve True si había una seña paga: queda marcada para que el salón la devuelva.
    """
    booking.status = BookingStatus.cancelled
    booking.cancelled_at = datetime.now(UTC)
    # Sin vencimiento: un pago tardío no debe reactivar un turno cancelado a propósito.
    booking.hold_expires_at = None
    refunds = await db.execute(
        update(Payment)
        .where(Payment.booking_id == booking.id, Payment.status == PaymentStatus.approved)
        .values(status=PaymentStatus.refund_needed)
        .returning(Payment.id)
    )
    return bool(refunds.all())
