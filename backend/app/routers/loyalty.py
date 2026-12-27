"""Tarjeta de premios virtual: vista de la clienta y entregas en el panel del salón."""

import uuid
from collections import defaultdict
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.deps import DB, CurrentUser, OwnedSalon
from app.models import Booking, BookingStatus, LoyaltyCredit, LoyaltyVisit, Salon
from app.schemas import (
    LoyaltyCardOut,
    LoyaltyCreditOut,
    LoyaltyRewardOut,
    OwnerRewardOut,
    ScratchIn,
    ScratchOut,
)
from app.services import loyalty

router = APIRouter(tags=["tarjeta de premios"])

PENDING_REWARD = (
    LoyaltyVisit.scratched_at.is_not(None),
    LoyaltyVisit.delivered_at.is_(None),
    or_(loyalty.is_kind(loyalty.BONUS_AT), loyalty.is_kind(loyalty.CARD_SIZE)),
)


def _card(salon: Salon, visits: list[LoyaltyVisit], credit: LoyaltyCredit | None) -> LoyaltyCardOut:
    """`visits` ordenadas por número."""
    waiting = [v for v in visits if v.scratched_at is None]
    # Una tarjeta completa queda a la vista hasta la visita siguiente.
    current = waiting[0].number if waiting else visits[-1].number if visits else 1
    card = loyalty.card_of(current)
    return LoyaltyCardOut(
        salon_id=salon.id,
        salon_slug=salon.slug,
        salon_name=salon.name,
        art_url=salon.loyalty_art_url,
        card_number=card,
        size=loyalty.CARD_SIZE,
        bonus_at=loyalty.BONUS_AT,
        scratched=sum(1 for v in visits if v.scratched_at and loyalty.card_of(v.number) == card),
        available=len(waiting),
        next_visit=waiting[0].number if waiting else None,
        prize=salon.loyalty_prize,
        credit=LoyaltyCreditOut.model_validate(credit) if credit and credit.amount else None,
        rewards=[
            LoyaltyRewardOut(id=v.id, kind=loyalty.kind_of(v.number))
            for v in visits
            if v.scratched_at and not v.delivered_at and loyalty.kind_of(v.number) != loyalty.HEART
        ],
    )


async def _visits(db: DB, client_id: uuid.UUID, salon_ids: list[uuid.UUID]) -> dict:
    by_salon: dict[uuid.UUID, list[LoyaltyVisit]] = defaultdict(list)
    for v in await db.scalars(
        select(LoyaltyVisit)
        .where(LoyaltyVisit.client_id == client_id, LoyaltyVisit.salon_id.in_(salon_ids))
        .order_by(LoyaltyVisit.number)
    ):
        by_salon[v.salon_id].append(v)
    return by_salon


@router.get("/me/cards", response_model=list[LoyaltyCardOut])
async def my_cards(user: CurrentUser, db: DB) -> list[LoyaltyCardOut]:
    """Una tarjeta por salón con programa activo donde la clienta reservó o ya fue atendida."""
    booked = select(Booking.salon_id).where(
        Booking.client_id == user.id, Booking.status != BookingStatus.cancelled
    )
    visited = select(LoyaltyVisit.salon_id).where(LoyaltyVisit.client_id == user.id)
    salons = list(
        await db.scalars(
            select(Salon)
            .where(
                Salon.loyalty_enabled.is_(True), or_(Salon.id.in_(booked), Salon.id.in_(visited))
            )
            .order_by(Salon.name)
        )
    )
    ids = [s.id for s in salons]
    visits = await _visits(db, user.id, ids)
    credits = {
        c.salon_id: c
        for c in await db.scalars(
            select(LoyaltyCredit).where(
                LoyaltyCredit.client_id == user.id, LoyaltyCredit.salon_id.in_(ids)
            )
        )
    }
    cards = [_card(s, visits[s.id], credits.get(s.id)) for s in salons]
    # Primero las que tienen algo para raspar.
    return sorted(cards, key=lambda c: c.available == 0)


@router.post("/me/cards/{salon_id}/scratch", response_model=ScratchOut)
async def scratch(salon_id: uuid.UUID, data: ScratchIn, user: CurrentUser, db: DB) -> ScratchOut:
    salon = await db.get(Salon, salon_id)
    if salon is None or not salon.loyalty_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tarjeta no disponible")
    visit = await loyalty.scratch(db, salon_id, user.id, data.visit)
    if visit is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ese círculo todavía no está habilitado")
    await db.commit()
    visits = await _visits(db, user.id, [salon_id])
    credit = await db.get(LoyaltyCredit, (salon_id, user.id))
    return ScratchOut(
        position=loyalty.position(visit.number),
        kind=loyalty.kind_of(visit.number),
        card=_card(salon, visits[salon_id], credit),
    )


# ---------- Panel del salón (también lo usa la API de Gestión) ----------
async def list_pending(db: DB, salon_id: uuid.UUID) -> list[OwnerRewardOut]:
    """Premios raspados que el salón todavía no entregó."""
    rows = await db.scalars(
        select(LoyaltyVisit)
        .where(LoyaltyVisit.salon_id == salon_id, *PENDING_REWARD)
        .options(selectinload(LoyaltyVisit.client))
        .order_by(LoyaltyVisit.scratched_at)
        .limit(200)
    )
    return [
        OwnerRewardOut(
            id=v.id,
            kind=loyalty.kind_of(v.number),
            client_name=v.client.full_name,
            client_phone=v.client.phone,
            scratched_at=v.scratched_at,
        )
        for v in rows
    ]


async def mark_delivered(db: DB, salon_id: uuid.UUID, reward_id: uuid.UUID) -> None:
    visit = await db.scalar(
        select(LoyaltyVisit)
        .where(LoyaltyVisit.id == reward_id, LoyaltyVisit.salon_id == salon_id)
        .with_for_update()
    )
    if visit is None or not visit.scratched_at or loyalty.kind_of(visit.number) == loyalty.HEART:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Premio no encontrado")
    if visit.delivered_at is None:
        visit.delivered_at = datetime.now(UTC)
        await db.commit()


@router.get("/owner/salons/{salon_id}/rewards", response_model=list[OwnerRewardOut])
async def pending_rewards(salon: OwnedSalon, db: DB) -> list[OwnerRewardOut]:
    return await list_pending(db, salon.id)


@router.post(
    "/owner/salons/{salon_id}/rewards/{reward_id}/deliver", status_code=status.HTTP_204_NO_CONTENT
)
async def deliver_reward(reward_id: uuid.UUID, salon: OwnedSalon, db: DB) -> Response:
    await mark_delivered(db, salon.id, reward_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
