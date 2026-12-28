"""Administración de la plataforma: ver, aprobar y suspender salones."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, status
from sqlalchemy import Select, func, or_, select

from app.deps import DB, CurrentAdmin
from app.models import Booking, ReviewStatus, Salon, SalonSubscription, Service, User
from app.schemas import AdminSalonOut, ReviewIn
from app.services import mercadopago as mp
from app.services import notifications, subscriptions
from app.services.availability import active_booking_clause

log = logging.getLogger(__name__)
router = APIRouter(prefix="/admin", tags=["administración"])


def _query() -> Select:
    now = datetime.now(UTC)
    services = (
        select(func.count())
        .where(Service.salon_id == Salon.id, Service.is_active.is_(True))
        .correlate(Salon)
        .scalar_subquery()
    )
    bookings = (
        select(func.count())
        .where(Booking.salon_id == Salon.id, Booking.ends_at > now, active_booking_clause(now))
        .correlate(Salon)
        .scalar_subquery()
    )
    return (
        select(Salon, User, SalonSubscription, services, bookings)
        .join(User, User.id == Salon.owner_id)
        .outerjoin(SalonSubscription, SalonSubscription.salon_id == Salon.id)
        .where(User.deleted_at.is_(None))
        .execution_options(populate_existing=True)
    )


def _out(row) -> AdminSalonOut:
    salon, owner, sub, services, bookings = row
    return AdminSalonOut(
        id=salon.id,
        slug=salon.slug,
        name=salon.name,
        city=salon.city,
        address=salon.address,
        cover_url=salon.cover_url,
        is_published=salon.is_published,
        review_status=salon.review_status,
        review_note=salon.review_note,
        created_at=salon.created_at,
        owner_name=owner.full_name,
        owner_email=owner.email,
        owner_phone=owner.phone,
        active_services=services,
        upcoming_bookings=bookings,
        subscription_status=sub.status if sub else None,
        access_until=salon.gestion_access_until or (sub.access_until if sub else None),
        access_expired=salon.access_expired,
    )


@router.get("/salons", response_model=list[AdminSalonOut])
async def list_salons(
    admin: CurrentAdmin,
    db: DB,
    view: Literal["pending", "published", "suspended", "all"] = "all",
    q: str | None = Query(default=None, max_length=80, description="Salón, dueña o email"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[AdminSalonOut]:
    stmt = _query()
    if view == "suspended":
        stmt = stmt.where(Salon.review_status == ReviewStatus.suspended)
    elif view != "all":  # por aprobar: solo los que la dueña ya quiso publicar
        wanted = ReviewStatus.pending if view == "pending" else ReviewStatus.approved
        stmt = stmt.where(Salon.is_published.is_(True), Salon.review_status == wanted)
    if q and (text := q.strip()):
        stmt = stmt.where(
            or_(
                *(
                    c.icontains(text, autoescape=True)
                    for c in (Salon.name, User.full_name, User.email)
                )
            )
        )
    rows = await db.execute(
        stmt.order_by(Salon.created_at.desc(), Salon.id).limit(limit).offset(offset)
    )
    return [_out(row) for row in rows]


@router.post("/salons/{salon_id}/review", response_model=AdminSalonOut)
async def review_salon(
    salon_id: uuid.UUID, data: ReviewIn, admin: CurrentAdmin, db: DB, background: BackgroundTasks
) -> AdminSalonOut:
    """Aprueba o suspende. Los turnos ya reservados se conservan en los dos casos."""
    admin_id = admin.id
    salon = await db.scalar(select(Salon).where(Salon.id == salon_id).with_for_update())
    if salon is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Salón no encontrado")
    new = ReviewStatus(data.status)
    changed = salon.review_status != new
    salon.review_status = new
    salon.review_note = data.note if new == ReviewStatus.suspended else None
    salon.reviewed_at = datetime.now(UTC)
    salon.reviewed_by = admin_id
    if new == ReviewStatus.approved:
        await db.flush()
        await subscriptions.start_trials(db, salon.id)
    if changed:
        approved = new == ReviewStatus.approved
        background.add_task(
            notifications.salon_reviewed, salon.owner_id, salon.name, approved, data.note
        )
    await db.commit()
    log.info("Salón %s → %s por %s", salon_id, new.value, admin_id)
    if new == ReviewStatus.suspended:
        # Que no siga pagando por algo que no se ve. Si Mercado Pago falla, la suspensión vale
        # igual: la respuesta muestra la suscripción activa y repetir la acción reintenta.
        try:
            await subscriptions.cancel(db, salon_id)
            await db.commit()
        except mp.MercadoPagoError as exc:
            await db.rollback()
            log.warning("Salón suspendido %s con cobro activo: %s", salon_id, exc)
    return _out((await db.execute(_query().where(Salon.id == salon_id))).one())
