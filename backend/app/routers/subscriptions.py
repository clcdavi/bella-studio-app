"""Suscripción mensual del salón a la plataforma (panel de la dueña)."""

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status

from app.config import get_settings
from app.deps import DB, OwnedSalon
from app.models import ReviewStatus, Salon, SalonSubscription, SubscriptionStatus
from app.schemas import SubscribeIn, SubscriptionOut
from app.services import mercadopago as mp
from app.services import subscriptions

log = logging.getLogger(__name__)
router = APIRouter(prefix="/owner/salons/{salon_id}/subscription", tags=["suscripción"])


async def _out(db: DB, salon: Salon) -> SubscriptionOut:
    s = get_settings()
    out = SubscriptionOut(
        enabled=s.subscriptions_enabled,
        price_cents=s.subscription_price_cents if s.subscriptions_enabled else None,
        trial_days=s.subscription_trial_days,
    )
    sub = await db.get(SalonSubscription, salon.id, populate_existing=True)
    if sub:
        out.status = sub.status
        out.trial_ends_at = sub.trial_ends_at
        out.paid_until = sub.paid_until
        out.access_until = sub.access_until
        out.expired = s.subscriptions_enabled and sub.access_until <= datetime.now(UTC)
        if sub.status in (SubscriptionStatus.active, SubscriptionStatus.paused):
            out.price_cents = sub.price_cents
    return out


@router.get("", response_model=SubscriptionOut)
async def get_subscription(salon: OwnedSalon, db: DB) -> SubscriptionOut:
    sub = await db.get(SalonSubscription, salon.id)
    if sub and sub.status == SubscriptionStatus.pending and sub.preapproval_id:
        try:  # recién vuelve de pagar: no depende de que haya llegado el webhook
            await subscriptions.sync(db, salon.id, sub.preapproval_id)
        except mp.MercadoPagoError as exc:
            log.warning("Suscripción %s sin actualizar: %s", salon.id, exc)
    return await _out(db, salon)


@router.post("")
async def subscribe(data: SubscribeIn, salon: OwnedSalon, db: DB) -> dict[str, str]:
    if not get_settings().subscriptions_enabled:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "La suscripción todavía no está disponible"
        )
    if salon.review_status == ReviewStatus.suspended:
        raise HTTPException(status.HTTP_409_CONFLICT, "Tu salón está suspendido")
    try:
        url = await subscriptions.subscribe(db, salon, data.payer_email)
    except subscriptions.AlreadyActive:
        raise HTTPException(status.HTTP_409_CONFLICT, "La suscripción ya está activa") from None
    except mp.MercadoPagoError as exc:
        log.warning("Alta de suscripción falló: %s", exc)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Mercado Pago no respondió. Probá de nuevo."
        ) from None
    return {"checkout_url": url}


@router.delete("", response_model=SubscriptionOut)
async def cancel(salon: OwnedSalon, db: DB) -> SubscriptionOut:
    try:
        await subscriptions.cancel(db, salon.id)
    except mp.MercadoPagoError as exc:
        log.warning("Baja de suscripción falló: %s", exc)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "No se pudo cancelar. Probá de nuevo."
        ) from None
    await db.commit()
    return await _out(db, salon)
