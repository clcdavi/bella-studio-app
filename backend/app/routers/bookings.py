"""Reservas de clientes."""

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, HTTPException, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.deps import DB, CurrentUser
from app.models import (
    Booking,
    BookingStatus,
    MercadoPagoAccount,
    Promotion,
    Salon,
    Service,
    Staff,
    User,
)
from app.schemas import BookingDetailOut, BookingIn, BookingOut
from app.services import bookings as booking_rules
from app.services import gestion, notifications, subscriptions
from app.services.availability import active_booking_clause, eligible_staff, fits_schedule
from app.services.pricing import deposit_cents_for, price_cents_for

router = APIRouter(tags=["turnos"])

EXCLUSION_VIOLATION = "23P01"


async def release_expired_holds(db: DB, now: datetime) -> None:
    """Libera turnos cuya seña no se pagó a tiempo, para que no bloqueen el horario."""
    res = await db.execute(
        update(Booking)
        .where(
            Booking.status == BookingStatus.pending_deposit,
            Booking.hold_expires_at.is_not(None),
            Booking.hold_expires_at <= now,
        )
        .values(status=BookingStatus.cancelled, cancelled_at=now)
        .returning(Booking.id, Booking.salon_id)
    )
    await gestion.enqueue_many(db, [(r.id, r.salon_id) for r in res])


async def salons_with_online_deposit(db: DB, salon_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    if not get_settings().mp_enabled or not salon_ids:
        return set()
    return set(
        await db.scalars(
            select(MercadoPagoAccount.salon_id).where(MercadoPagoAccount.salon_id.in_(salon_ids))
        )
    )


async def check_client_limits(db: DB, client_id: uuid.UUID, now: datetime, deposit: int) -> None:
    """Evita que una clienta acapare horarios. El lock serializa sus reservas simultáneas."""
    s = get_settings()
    await booking_rules.lock_client(db, client_id)
    if not await db.scalar(select(User.is_active).where(User.id == client_id)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token inválido")  # recién eliminada
    pending = Booking.status == BookingStatus.pending_deposit
    active, waiting = (
        await db.execute(
            select(func.count(), func.count().filter(pending)).where(
                Booking.client_id == client_id, Booking.ends_at > now, active_booking_clause(now)
            )
        )
    ).one()
    if deposit and waiting >= s.max_pending_deposits:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Tenés señas pendientes. Pagalas o cancelá un turno para reservar otro.",
        )
    if active >= s.max_active_bookings:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Podés tener hasta {s.max_active_bookings} turnos activos"
        )


@router.post(
    "/salons/{slug}/bookings", response_model=BookingOut, status_code=status.HTTP_201_CREATED
)
async def create_booking(
    slug: str, data: BookingIn, user: CurrentUser, db: DB, background: BackgroundTasks
) -> BookingOut:
    now = datetime.now(UTC)
    # FOR KEY SHARE: no frena otras reservas ni ediciones, pero sí se ordena con el cierre
    # del salón al eliminar la cuenta de la dueña.
    salon = await db.scalar(
        select(Salon)
        .where(Salon.slug == slug, Salon.is_published.is_(True), subscriptions.open_clause())
        .with_for_update(read=True, key_share=True)
    )
    if salon is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Salón no encontrado")
    service = await db.scalar(
        select(Service).where(
            Service.id == data.service_id,
            Service.salon_id == salon.id,
            Service.is_active.is_(True),
        )
    )
    if service is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Servicio no encontrado")
    if data.starts_at <= now:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "El horario ya pasó")

    starts_at = data.starts_at.astimezone(UTC)
    ends_at = starts_at + timedelta(minutes=service.duration_minutes)
    candidates: list[Staff] = [
        s
        for s in await eligible_staff(db, service)
        if data.staff_id in (None, s.id) and fits_schedule(s, starts_at, ends_at, salon.timezone)
    ]
    if not candidates:
        raise HTTPException(status.HTTP_409_CONFLICT, "Horario fuera de agenda")

    promotions = await db.scalars(
        select(Promotion).where(
            Promotion.salon_id == salon.id,
            or_(Promotion.service_id.is_(None), Promotion.service_id == service.id),
        )
    )
    price = price_cents_for(
        service, promotions, starts_at.astimezone(ZoneInfo(salon.timezone)).date()
    )
    deposit = deposit_cents_for(salon, service, price)
    if user.id != salon.owner_id:  # la dueña puede cargar turnos de sus clientas
        await check_client_limits(db, user.id, now, deposit)
    await release_expired_holds(db, now)
    online = bool(deposit) and bool(await salons_with_online_deposit(db, {salon.id}))
    hold_expires_at = None
    if deposit:
        s = get_settings()
        hold = (
            timedelta(minutes=s.deposit_hold_minutes)
            if online
            else timedelta(hours=s.manual_deposit_hold_hours)
        )
        # A mano nunca más allá del turno; online se respeta siempre el tiempo para pagar.
        hold_expires_at = now + hold if online else min(now + hold, starts_at)

    for member in candidates:
        # Serializa reservas y bloqueos de Gestión de la misma profesional.
        await db.execute(select(Staff.id).where(Staff.id == member.id).with_for_update())
        if await gestion.blocked(db, salon.id, member.id, starts_at, ends_at):
            continue
        booking = Booking(
            salon_id=salon.id,
            service_id=service.id,
            staff_id=member.id,
            client_id=user.id,
            starts_at=starts_at,
            ends_at=ends_at,
            status=BookingStatus.pending_deposit if deposit else BookingStatus.confirmed,
            price_cents=price,
            deposit_cents=deposit,
            hold_expires_at=hold_expires_at,
            client_notes=data.client_notes,
        )
        try:
            async with db.begin_nested():
                db.add(booking)
                await db.flush()
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) == EXCLUSION_VIOLATION or (
                "no_overlapping_bookings" in str(exc.orig)
            ):
                continue  # otro turno ganó ese horario; probar con otra profesional
            raise
        await gestion.enqueue(db, booking, "booking.created")
        await db.commit()
        background.add_task(notifications.booking_created, booking.id)
        out = BookingOut.model_validate(booking)
        out.deposit_online = online
        return out

    await db.rollback()
    raise HTTPException(status.HTTP_409_CONFLICT, "Horario no disponible")


DETAIL_LOAD = (
    selectinload(Booking.salon),
    selectinload(Booking.service),
    selectinload(Booking.staff),
    selectinload(Booking.client),
    selectinload(Booking.payments),
)


@router.get("/me/bookings", response_model=list[BookingDetailOut])
async def my_bookings(user: CurrentUser, db: DB, upcoming: bool = True) -> list[BookingDetailOut]:
    stmt = select(Booking).where(Booking.client_id == user.id).options(*DETAIL_LOAD)
    if upcoming:
        stmt = stmt.where(Booking.ends_at >= datetime.now(UTC)).order_by(Booking.starts_at)
    else:
        stmt = stmt.order_by(Booking.starts_at.desc())
    rows = list(await db.scalars(stmt.limit(100)))
    online = await salons_with_online_deposit(db, {b.salon_id for b in rows})
    return [BookingDetailOut.from_booking(b, deposit_online=b.salon_id in online) for b in rows]


@router.post("/me/bookings/{booking_id}/cancel", response_model=BookingOut)
async def cancel_my_booking(
    booking_id: uuid.UUID, user: CurrentUser, db: DB, background: BackgroundTasks
) -> Booking:
    booking = await db.scalar(
        select(Booking)
        .where(Booking.id == booking_id, Booking.client_id == user.id)
        .options(selectinload(Booking.salon))
        .with_for_update()
    )
    if booking is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Turno no encontrado")
    if booking.status not in (BookingStatus.pending_deposit, BookingStatus.confirmed):
        raise HTTPException(status.HTTP_409_CONFLICT, "El turno no se puede cancelar")
    now = datetime.now(UTC)
    limit = timedelta(hours=booking.salon.cancellation_hours)
    if booking.status == BookingStatus.confirmed and booking.starts_at - now < limit:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Solo se puede cancelar con {booking.salon.cancellation_hours} h de anticipación",
        )
    refund = await booking_rules.cancel(db, booking)
    await gestion.enqueue(db, booking)
    await db.commit()
    background.add_task(notifications.booking_cancelled, booking.id, True)
    if refund:
        background.add_task(notifications.refund_needed, booking.id)
    return booking
