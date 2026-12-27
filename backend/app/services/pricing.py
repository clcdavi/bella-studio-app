from collections.abc import Iterable
from datetime import date

from app.models import Promotion, Salon, Service


def is_current(promo: Promotion, today: date) -> bool:
    return (
        promo.is_active
        and (promo.starts_on is None or promo.starts_on <= today)
        and (promo.ends_on is None or promo.ends_on >= today)
    )


def price_cents_for(service: Service, promotions: Iterable[Promotion], today: date) -> int:
    """Precio final con la mejor promo vigente al momento de reservar (no se acumulan)."""
    discount = max(
        (
            p.discount_percent or 0
            for p in promotions
            if is_current(p, today) and p.service_id in (None, service.id)
        ),
        default=0,
    )
    if not discount:
        return service.price_cents
    # Al peso entero, hacia arriba, sin pasar nunca el precio de lista.
    final = -(-service.price_cents * (100 - discount) // 10_000) * 100
    return min(final, service.price_cents)


def deposit_percent_for(salon: Salon, service: Service) -> int:
    if service.deposit_percent is not None:
        return service.deposit_percent
    return salon.default_deposit_percent or 0


def deposit_cents_for(salon: Salon, service: Service, price_cents: int) -> int:
    pct = deposit_percent_for(salon, service)
    # Redondeo hacia arriba al peso entero: más simple para el cliente al pagar.
    raw = price_cents * pct / 100
    return int(-(-raw // 100) * 100) if raw else 0
