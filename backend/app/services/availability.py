"""Cálculo de horarios libres por profesional."""

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.models import (
    ACTIVE_BOOKING_STATUSES,
    Booking,
    BookingStatus,
    Salon,
    Service,
    Staff,
    StaffBlock,
)


def active_booking_clause(now: datetime):
    """Turno que ocupa el horario: confirmado, o pendiente de seña con reserva vigente."""
    return or_(
        Booking.status == BookingStatus.confirmed,
        and_(
            Booking.status == BookingStatus.pending_deposit,
            or_(Booking.hold_expires_at.is_(None), Booking.hold_expires_at > now),
        ),
    )


async def eligible_staff(db: AsyncSession, service: Service) -> list[Staff]:
    rows = await db.scalars(
        select(Staff)
        .where(Staff.salon_id == service.salon_id, Staff.is_active.is_(True))
        .where(Staff.services.any(id=service.id))
        .options(selectinload(Staff.schedule))
        .order_by(Staff.name)
    )
    return list(rows)


def _overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start < b_end and b_start < a_end


async def available_slots(
    db: AsyncSession,
    salon: Salon,
    service: Service,
    day: date,
    staff_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> list[tuple[Staff, datetime, datetime]]:
    now = now or datetime.now(UTC)
    tz = ZoneInfo(salon.timezone)
    step = timedelta(minutes=get_settings().slot_step_minutes)
    duration = timedelta(minutes=service.duration_minutes)

    staff = [s for s in await eligible_staff(db, service) if staff_id in (None, s.id)]
    if not staff:
        return []

    day_start = datetime.combine(day, datetime.min.time(), tz)
    day_end = day_start + timedelta(days=1)
    busy_rows = await db.execute(
        select(Booking.staff_id, Booking.starts_at, Booking.ends_at).where(
            Booking.staff_id.in_([s.id for s in staff]),
            Booking.status.in_(ACTIVE_BOOKING_STATUSES),
            active_booking_clause(now),
            Booking.starts_at < day_end,
            Booking.ends_at > day_start,
        )
    )
    busy: dict[uuid.UUID, list[tuple[datetime, datetime]]] = {}
    for sid, b_start, b_end in busy_rows:
        busy.setdefault(sid, []).append((b_start, b_end))
    # Horarios ocupados en Gestión (sin profesional = todo el salón).
    staff_ids = [s.id for s in staff]
    block_rows = await db.execute(
        select(StaffBlock.staff_id, StaffBlock.starts_at, StaffBlock.ends_at).where(
            StaffBlock.salon_id == salon.id,
            or_(StaffBlock.staff_id.in_(staff_ids), StaffBlock.staff_id.is_(None)),
            StaffBlock.starts_at < day_end,
            StaffBlock.ends_at > day_start,
        )
    )
    for sid, b_start, b_end in block_rows:
        for target in staff_ids if sid is None else [sid]:
            busy.setdefault(target, []).append((b_start, b_end))

    result: list[tuple[Staff, datetime, datetime]] = []
    weekday = day.weekday()
    for member in staff:
        for block in sorted(
            (b for b in member.schedule if b.weekday == weekday), key=lambda b: b.start_time
        ):
            cursor = datetime.combine(day, block.start_time, tz)
            block_end = datetime.combine(day, block.end_time, tz)
            while cursor + duration <= block_end:
                end = cursor + duration
                if cursor > now and not any(
                    _overlaps(cursor, end, bs, be) for bs, be in busy.get(member.id, [])
                ):
                    result.append((member, cursor, end))
                cursor += step
    result.sort(key=lambda r: (r[1], r[0].name))
    return result


def fits_schedule(member: Staff, start: datetime, end: datetime, tz_name: str) -> bool:
    tz = ZoneInfo(tz_name)
    local_start, local_end = start.astimezone(tz), end.astimezone(tz)
    if local_start.date() != local_end.date() and local_end.time() != datetime.min.time():
        return False
    for block in member.schedule:
        if block.weekday != local_start.weekday():
            continue
        b_start = datetime.combine(local_start.date(), block.start_time, tz)
        b_end = datetime.combine(local_start.date(), block.end_time, tz)
        if b_start <= local_start and local_end <= b_end:
            return True
    return False
