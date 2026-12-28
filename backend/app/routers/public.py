"""Endpoints públicos para la app de clientes."""

import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import selectinload

from app.deps import DB
from app.models import Salon, Service
from app.routers.bookings import salons_with_online_deposit
from app.schemas import DayAvailability, PublicSalon, PublicSalonSummary, Slot
from app.services.availability import available_slots
from app.services.geo import distance_km_expr
from app.services.pricing import deposit_cents_for, price_cents_for
from app.services.salons import public_filter
from app.services.visibility import public_salon, visible

# Buscar sin distinguir mayúsculas ni acentos: "unas" encuentra "Uñas".
_ACCENTS, _PLAIN = "áéíóúüñÁÉÍÓÚÜÑ", "aeiouunaeiouun"
_PLAIN_TABLE = str.maketrans(_ACCENTS, _PLAIN)

router = APIRouter(prefix="/salons", tags=["público"])
MAX_DAYS_AHEAD = 366


def _matches(col, text: str):
    plain = func.lower(func.translate(col, _ACCENTS, _PLAIN))
    return plain.contains(text.translate(_PLAIN_TABLE).lower(), autoescape=True)


async def load_public_salon(db: DB, slug: str) -> Salon:
    salon = await db.scalar(
        select(Salon)
        .where(Salon.slug == slug, *public_filter())
        .options(
            selectinload(Salon.services).selectinload(Service.photos),
            selectinload(Salon.staff),
            selectinload(Salon.promotions),
        )
    )
    if salon is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Salón no encontrado")
    return salon


def _public_coord(col):
    """Con la dirección oculta usa coordenadas aproximadas (~1 km): si no, la distancia, el
    orden o el radio de búsqueda permitirían deducir la ubicación exacta."""
    hidden = Salon.visibility["address"].as_boolean().is_(False)
    return case((hidden, func.round(col * 100) / 100), else_=col)


def _check_date(day: date) -> None:
    if abs((day - date.today()).days) > MAX_DAYS_AHEAD:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Fecha fuera de rango")


@router.get("", response_model=list[PublicSalonSummary])
async def list_salons(
    db: DB,
    q: str | None = Query(default=None, max_length=80, description="Nombre, servicio o categoría"),
    city: str | None = None,
    category: str | None = None,
    lat: float | None = Query(default=None, ge=-90, le=90),
    lng: float | None = Query(default=None, ge=-180, le=180),
    radius_km: float = Query(default=15, gt=0, le=200),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[PublicSalonSummary]:
    stmt = select(Salon).where(*public_filter())
    if q and (text := q.strip()):
        stmt = stmt.where(
            or_(
                _matches(Salon.name, text),
                Salon.services.any(
                    or_(_matches(Service.name, text), _matches(Service.category, text))
                    & Service.is_active.is_(True)
                ),
            )
        )
    if city:
        stmt = stmt.where(Salon.city.ilike(city))
    if category:
        stmt = stmt.where(
            Salon.services.any((Service.category.ilike(category)) & Service.is_active.is_(True))
        )

    near = lat is not None and lng is not None
    if near:
        dist = distance_km_expr(
            _public_coord(Salon.latitude), _public_coord(Salon.longitude), lat, lng
        ).label("distance_km")
        stmt = (
            stmt.add_columns(dist)
            .where(Salon.latitude.is_not(None), Salon.longitude.is_not(None))
            .where(dist <= radius_km)
            .order_by(dist, Salon.id)
        )
    else:
        stmt = stmt.order_by(Salon.name, Salon.id)  # el id evita repetir o saltear al paginar
    rows = (await db.execute(stmt.limit(limit).offset(offset))).all()

    out = []
    for row in rows:
        salon: Salon = row[0]
        show_addr = visible(salon, "address")
        out.append(
            PublicSalonSummary(
                id=salon.id,
                slug=salon.slug,
                name=salon.name,
                city=salon.city,
                logo_url=salon.logo_url,
                cover_url=salon.cover_url,
                address=salon.address if show_addr else None,
                latitude=salon.latitude if show_addr else None,
                longitude=salon.longitude if show_addr else None,
                distance_km=round(row[1], 2) if near else None,
            )
        )
    return out


@router.get("/{slug}", response_model=PublicSalon)
async def get_salon(slug: str, db: DB) -> PublicSalon:
    salon = await load_public_salon(db, slug)
    today = datetime.now(ZoneInfo(salon.timezone)).date()
    out = public_salon(salon, today)
    out.online_payment = salon.id in await salons_with_online_deposit(db, {salon.id})
    return out


@router.get("/{slug}/services/{service_id}/slots", response_model=list[Slot])
async def get_slots(
    slug: str,
    service_id: uuid.UUID,
    db: DB,
    day: date = Query(alias="date"),
    staff_id: uuid.UUID | None = None,
) -> list[Slot]:
    _check_date(day)
    salon = await load_public_salon(db, slug)
    service = next((s for s in salon.services if s.id == service_id and s.is_active), None)
    if service is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Servicio no encontrado")
    show_staff = visible(salon, "staff")
    slots = await available_slots(db, salon, service, day, staff_id)
    return [
        Slot(
            staff_id=m.id,
            staff_name=m.name if show_staff else None,
            starts_at=start,
            ends_at=end,
        )
        for m, start, end in slots
    ]


@router.get("/{slug}/services/{service_id}/availability", response_model=list[DayAvailability])
async def get_availability(
    slug: str,
    service_id: uuid.UUID,
    db: DB,
    start: date | None = Query(default=None, alias="from"),
    days: int = Query(default=14, ge=1, le=31),
    staff_id: uuid.UUID | None = None,
) -> list[DayAvailability]:
    """Horarios libres y precio por día (las promos pueden valer solo algunos)."""
    if start:
        _check_date(start)
    salon = await load_public_salon(db, slug)
    service = next((s for s in salon.services if s.id == service_id and s.is_active), None)
    if service is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Servicio no encontrado")
    first = start or datetime.now(ZoneInfo(salon.timezone)).date()
    show_prices = visible(salon, "prices")
    out = []
    for i in range(days):
        day = first + timedelta(days=i)
        slots = await available_slots(db, salon, service, day, staff_id)
        price = price_cents_for(service, salon.promotions, day)
        deposit = deposit_cents_for(salon, service, price)
        out.append(
            DayAvailability(
                date=day,
                free_slots=len({s[1] for s in slots}),
                price_cents=price if show_prices else None,
                list_price_cents=(
                    service.price_cents if show_prices and price < service.price_cents else None
                ),
                deposit_cents=deposit if show_prices else None,
                requires_deposit=deposit > 0,
            )
        )
    return out
