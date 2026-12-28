"""Arma la vista pública de un salón respetando qué campos eligió mostrar el dueño."""

from datetime import date

from app.models import DEFAULT_VISIBILITY, Salon
from app.schemas import PromotionOut, PublicSalon, PublicService, PublicStaff
from app.services.pricing import deposit_cents_for, is_current, price_cents_for


def visible(salon: Salon, field: str) -> bool:
    return bool({**DEFAULT_VISIBILITY, **(salon.visibility or {})}.get(field, False))


def public_salon(salon: Salon, today: date) -> PublicSalon:
    show_prices = visible(salon, "prices")
    # En la lista solo se descuentan las promos de todos los días; las demás dependen de la
    # fecha del turno y se ven al elegirla.
    everyday = [p for p in salon.promotions if not p.weekdays]
    prices = {s.id: price_cents_for(s, everyday, today) for s in salon.services}
    deposits = {s.id: deposit_cents_for(salon, s, prices[s.id]) for s in salon.services}
    services = [
        PublicService(
            id=s.id,
            name=s.name,
            description=s.description,
            category=s.category,
            duration_minutes=s.duration_minutes,
            price_cents=prices[s.id] if show_prices else None,
            list_price_cents=(
                s.price_cents if show_prices and prices[s.id] < s.price_cents else None
            ),
            deposit_cents=deposits[s.id] if show_prices else None,
            requires_deposit=deposits[s.id] > 0,
            photos=[p.url for p in s.photos],
        )
        for s in salon.services
        if s.is_active
    ]
    staff = (
        [
            PublicStaff(id=m.id, name=m.name, photo_url=m.photo_url)
            for m in salon.staff
            if m.is_active
        ]
        if visible(salon, "staff")
        else []
    )
    promos = [PromotionOut.model_validate(p) for p in salon.promotions if is_current(p, today)]
    show_address = visible(salon, "address")
    return PublicSalon(
        id=salon.id,
        slug=salon.slug,
        name=salon.name,
        city=salon.city,
        logo_url=salon.logo_url,
        cover_url=salon.cover_url,
        description=salon.description,
        address=salon.address if show_address else None,
        latitude=salon.latitude if show_address else None,
        longitude=salon.longitude if show_address else None,
        phone=salon.phone if visible(salon, "phone") else None,
        whatsapp=salon.whatsapp if visible(salon, "whatsapp") else None,
        email=salon.email if visible(salon, "email") else None,
        instagram=salon.instagram if visible(salon, "instagram") else None,
        timezone=salon.timezone,
        cancellation_hours=salon.cancellation_hours,
        services=services,
        staff=staff,
        promotions=promos,
    )
