from app.models import Salon, Service


def deposit_percent_for(salon: Salon, service: Service) -> int:
    if service.deposit_percent is not None:
        return service.deposit_percent
    return salon.default_deposit_percent or 0


def deposit_cents_for(salon: Salon, service: Service) -> int:
    pct = deposit_percent_for(salon, service)
    # Redondeo hacia arriba al peso entero: más simple para el cliente al pagar.
    raw = service.price_cents * pct / 100
    return int(-(-raw // 100) * 100) if raw else 0
