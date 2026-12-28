"""Suscripción mensual de los salones: prueba gratis, cobro automático y vencimiento.

Mercado Pago es la fuente de verdad del cobro: acá solo se copia su estado (`sync`), por
webhook, al abrir la pantalla y cada tanto desde el worker por si se perdió un aviso.
"""

import calendar
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, or_, select, true, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import ReviewStatus, Salon, SalonSubscription, SubscriptionStatus
from app.services import mercadopago as mp

log = logging.getLogger(__name__)
Status = SubscriptionStatus
MP_STATUS = {
    "pending": Status.pending,
    "authorized": Status.active,
    "paused": Status.paused,
    **dict.fromkeys(mp.CANCELLED, Status.cancelled),
}
SYNC_EVERY = timedelta(hours=12)
REMIND_BEFORE = timedelta(days=3)


def next_month(day: datetime) -> datetime:
    """Mismo día del mes siguiente, o el último si no existe (31/1 → 28/2)."""
    year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
    return day.replace(
        year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1])
    )


def open_clause():
    """Condición SQL: el salón puede verse y recibir turnos. Sin fila = prueba sin empezar."""
    if not get_settings().subscriptions_enabled:
        return true()
    return ~exists().where(
        SalonSubscription.salon_id == Salon.id,
        SalonSubscription.access_until <= datetime.now(UTC),
    )


def refresh_access(sub: SalonSubscription) -> None:
    dates = [sub.trial_ends_at, sub.paid_until]
    grace = timedelta(0)
    if sub.status == Status.active:
        dates.append(sub.activated_at)
        grace = timedelta(days=get_settings().subscription_grace_days)
    sub.access_until = max(d for d in dates if d) + grace


async def start_trials(db: AsyncSession, salon_id: uuid.UUID | None = None) -> int:
    """Empieza la prueba de los salones publicados que no la tienen. No hace commit."""
    s = get_settings()
    if not s.subscriptions_enabled:
        return 0
    missing = select(Salon.id).where(
        Salon.is_published.is_(True),
        Salon.review_status == ReviewStatus.approved,  # la espera no gasta días de prueba
        ~exists().where(SalonSubscription.salon_id == Salon.id),
    )
    if salon_id:
        missing = missing.where(Salon.id == salon_id)
    ids = list(await db.scalars(missing))
    if not ids:
        return 0
    ends = datetime.now(UTC) + timedelta(days=s.subscription_trial_days)
    await db.execute(
        insert(SalonSubscription)
        .values(
            [
                {
                    "salon_id": i,
                    "status": Status.trial,
                    "trial_ends_at": ends,
                    "access_until": ends,
                }
                for i in ids
            ]
        )
        .on_conflict_do_nothing()
    )
    return len(ids)


async def _locked(db: AsyncSession, salon_id: uuid.UUID) -> SalonSubscription | None:
    return await db.scalar(
        select(SalonSubscription)
        .where(SalonSubscription.salon_id == salon_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _apply(sub: SalonSubscription, data: dict) -> None:
    now = datetime.now(UTC)
    sub.status = MP_STATUS.get(data.get("status", ""), sub.status)
    if sub.status == Status.active and sub.activated_at is None:
        sub.activated_at = now
    charged = (data.get("summarized") or {}).get("last_charged_date")
    if charged:
        when = datetime.fromisoformat(charged)
        paid_until = next_month(when if when.tzinfo else when.replace(tzinfo=UTC))
        sub.paid_until = max(sub.paid_until or paid_until, paid_until)
    sub.synced_at = now
    refresh_access(sub)


async def sync(db: AsyncSession, salon_id: uuid.UUID, preapproval_id: str) -> None:
    """Copia el estado desde Mercado Pago. Hace commit."""
    data = await mp.get_subscription(preapproval_id)
    sub = await _locked(db, salon_id)
    if sub and sub.preapproval_id == preapproval_id:  # pudo cambiar mientras respondía
        _apply(sub, data)
    await db.commit()


async def sync_by_preapproval(db: AsyncSession, preapproval_id: str) -> None:
    salon_id = await db.scalar(
        select(SalonSubscription.salon_id).where(SalonSubscription.preapproval_id == preapproval_id)
    )
    if salon_id:
        await sync(db, salon_id, preapproval_id)


class AlreadyActive(Exception):
    pass


async def subscribe(db: AsyncSession, salon: Salon, payer_email: str) -> str:
    """Devuelve el enlace para elegir el medio de pago. Hace commit."""
    s = get_settings()
    now = datetime.now(UTC)
    if await _locked(db, salon.id) is None:
        # Se suscribe antes de publicar: la prueba empieza ahora.
        ends = now + timedelta(days=s.subscription_trial_days)
        await db.execute(
            insert(SalonSubscription)
            .values(salon_id=salon.id, status=Status.trial, trial_ends_at=ends, access_until=ends)
            .on_conflict_do_nothing()
        )
    sub = await _locked(db, salon.id)
    if sub.preapproval_id and sub.status != Status.cancelled:
        _apply(sub, await mp.get_subscription(sub.preapproval_id))
        if sub.status == Status.active:
            await db.commit()
            raise AlreadyActive
        if sub.status != Status.cancelled:
            # Un enlace viejo sin usar no debe terminar en dos cobros.
            await mp.cancel_subscription(sub.preapproval_id)
    # El primer cobro espera a que termine lo que ya tiene: la prueba o el mes pago.
    covered = max(d for d in (sub.trial_ends_at, sub.paid_until) if d)
    data = await mp.create_subscription(
        str(salon.id),
        f"Bella Studio App - {salon.name}",
        payer_email,
        s.subscription_price_cents,
        covered if covered > now + timedelta(hours=1) else None,
    )
    sub.preapproval_id = str(data["id"])
    sub.price_cents = s.subscription_price_cents
    sub.status = Status.pending
    sub.synced_at = now
    refresh_access(sub)
    await db.commit()
    return data["init_point"]


async def cancel(db: AsyncSession, salon_id: uuid.UUID) -> None:
    """Corta los cobros futuros. Lo ya pagado se conserva. No hace commit."""
    sub = await _locked(db, salon_id)
    if sub is None or not sub.preapproval_id or sub.status == Status.cancelled:
        return
    await mp.cancel_subscription(sub.preapproval_id)
    sub.status = Status.cancelled
    refresh_access(sub)


# ---------- Worker ----------
async def sync_stale(db: AsyncSession, limit: int = 5) -> int:
    if not get_settings().mp_platform_access_token:
        return 0
    now = datetime.now(UTC)
    rows = (
        await db.execute(
            select(SalonSubscription.salon_id, SalonSubscription.preapproval_id)
            .where(
                SalonSubscription.preapproval_id.is_not(None),
                SalonSubscription.status != Status.cancelled,
                or_(
                    SalonSubscription.synced_at.is_(None),
                    SalonSubscription.synced_at < now - SYNC_EVERY,
                ),
            )
            .order_by(SalonSubscription.synced_at)
            .limit(limit)
        )
    ).all()
    done = 0
    for salon_id, preapproval_id in rows:
        try:
            await sync(db, salon_id, preapproval_id)
            done += 1
        except mp.MercadoPagoError as exc:
            await db.rollback()
            # Se reintenta en la próxima vuelta larga, sin frenar a las demás ni al worker.
            await db.execute(
                update(SalonSubscription)
                .where(SalonSubscription.salon_id == salon_id)
                .values(synced_at=now)
            )
            await db.commit()
            log.warning("Suscripción %s sin actualizar: %s", salon_id, exc)
    return done


async def take_reminders(db: AsyncSession) -> list[tuple[uuid.UUID, str, datetime]]:
    """Salones por vencer sin suscripción activa: (dueña, salón, vencimiento). Hace commit."""
    if not get_settings().subscriptions_enabled:
        return []
    now = datetime.now(UTC)
    rows = (
        await db.execute(
            select(SalonSubscription, Salon)
            .join(Salon, Salon.id == SalonSubscription.salon_id)
            .where(
                Salon.is_published.is_(True),
                SalonSubscription.status != Status.active,
                SalonSubscription.access_until > now,
                SalonSubscription.access_until <= now + REMIND_BEFORE,
                SalonSubscription.reminded_for.is_distinct_from(SalonSubscription.access_until),
            )
            .with_for_update(of=SalonSubscription, skip_locked=True)
            .limit(200)
        )
    ).all()
    out = []
    for sub, salon in rows:
        sub.reminded_for = sub.access_until
        out.append((salon.owner_id, salon.name, sub.access_until))
    await db.commit()
    return out
