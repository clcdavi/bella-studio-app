"""Notificaciones push vía Expo Push. Siempre best-effort: un fallo nunca rompe un turno."""

import logging
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.db import SessionLocal
from app.models import Booking, PushToken, Salon, User, UserRole

log = logging.getLogger(__name__)
transport: httpx.AsyncBaseTransport | None = None  # inyectable en tests

WEEKDAYS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def when(booking: Booking, tz: str) -> str:
    local = booking.starts_at.astimezone(ZoneInfo(tz))
    return f"{WEEKDAYS[local.weekday()]} {local.day}/{local.month} {local:%H:%M}"


async def send_to_users(user_ids: list[uuid.UUID], title: str, body: str, data: dict) -> None:
    s = get_settings()
    if not s.push_enabled or not user_ids:
        return
    async with SessionLocal() as db:
        tokens = list(
            await db.scalars(select(PushToken.token).where(PushToken.user_id.in_(user_ids)))
        )
        if not tokens:
            return
        messages = [
            {"to": t, "title": title, "body": body, "data": data, "sound": "default"}
            for t in tokens
        ]
        try:
            async with httpx.AsyncClient(timeout=10, transport=transport) as c:
                r = await c.post(s.expo_push_url, json=messages)
            results = r.json().get("data", []) if r.status_code < 400 else []
        except (httpx.HTTPError, ValueError):
            log.warning("Expo push falló", exc_info=True)
            return
        # Limpia tokens de dispositivos que desinstalaron la app.
        dead = [
            tokens[i]
            for i, res in enumerate(results)
            if res.get("status") == "error"
            and (res.get("details") or {}).get("error") == "DeviceNotRegistered"
        ]
        if dead:
            await db.execute(delete(PushToken).where(PushToken.token.in_(dead)))
            await db.commit()


async def _load(booking_id: uuid.UUID) -> Booking | None:
    async with SessionLocal() as db:
        return await db.scalar(
            select(Booking)
            .where(Booking.id == booking_id)
            .options(
                selectinload(Booking.salon).selectinload(Salon.owner),
                selectinload(Booking.service),
                selectinload(Booking.client),
            )
        )


async def booking_created(booking_id: uuid.UUID) -> None:
    b = await _load(booking_id)
    if not b:
        return
    extra = " · esperando seña" if b.deposit_cents and b.status == "pending_deposit" else ""
    await send_to_users(
        [b.salon.owner_id],
        "Nuevo turno",
        f"{b.client.full_name} · {b.service.name} · {when(b, b.salon.timezone)}{extra}",
        {"type": "booking", "booking_id": str(b.id), "salon_id": str(b.salon_id)},
    )


async def booking_confirmed(booking_id: uuid.UUID) -> None:
    b = await _load(booking_id)
    if not b:
        return
    await send_to_users(
        [b.client_id],
        "Turno confirmado",
        f"{b.service.name} en {b.salon.name} · {when(b, b.salon.timezone)}",
        {"type": "booking", "booking_id": str(b.id)},
    )


async def booking_cancelled(booking_id: uuid.UUID, by_client: bool) -> None:
    b = await _load(booking_id)
    if not b:
        return
    if by_client:
        await send_to_users(
            [b.salon.owner_id],
            "Turno cancelado",
            f"{b.client.full_name} canceló {b.service.name} · {when(b, b.salon.timezone)}",
            {"type": "booking", "booking_id": str(b.id), "salon_id": str(b.salon_id)},
        )
    else:
        await send_to_users(
            [b.client_id],
            "Turno cancelado por el salón",
            f"{b.salon.name} canceló {b.service.name} · {when(b, b.salon.timezone)}",
            {"type": "booking", "booking_id": str(b.id)},
        )


def _money(cents: int) -> str:
    return "$" + f"{round(cents / 100):,}".replace(",", ".")


async def payment_received(booking_id: uuid.UUID, amount_cents: int) -> None:
    b = await _load(booking_id)
    if not b:
        return
    await send_to_users(
        [b.salon.owner_id],
        f"Pago recibido: {_money(amount_cents)}",
        f"{b.client.full_name} · {b.service.name} · {when(b, b.salon.timezone)}",
        {"type": "booking", "booking_id": str(b.id), "salon_id": str(b.salon_id)},
    )


async def overpaid(booking_id: uuid.UUID, excess_cents: int) -> None:
    b = await _load(booking_id)
    if not b:
        return
    await send_to_users(
        [b.salon.owner_id],
        f"Te pagaron {_money(excess_cents)} de más",
        f"{b.client.full_name} · {b.service.name} · {when(b, b.salon.timezone)}. "
        "Devolvelo desde Mercado Pago.",
        {"type": "booking", "booking_id": str(b.id), "salon_id": str(b.salon_id)},
    )


async def refund_needed(booking_id: uuid.UUID) -> None:
    b = await _load(booking_id)
    if not b:
        return
    await send_to_users(
        [b.salon.owner_id],
        "Tenés que devolver un pago",
        f"{b.client.full_name} · {b.service.name} · {when(b, b.salon.timezone)}. "
        "Devolvela desde Mercado Pago.",
        {"type": "booking", "booking_id": str(b.id), "salon_id": str(b.salon_id)},
    )


async def booking_reminder(booking_id: uuid.UUID) -> None:
    b = await _load(booking_id)
    if not b:
        return
    await send_to_users(
        [b.client_id],
        "Recordatorio de turno",
        f"{b.service.name} en {b.salon.name} · {when(b, b.salon.timezone)}",
        {"type": "booking", "booking_id": str(b.id)},
    )


async def scratch_ready(booking_id: uuid.UUID) -> None:
    b = await _load(booking_id)
    if not b:
        return
    await send_to_users(
        [b.client_id],
        "Tenés un círculo para raspar",
        f"Gracias por tu visita a {b.salon.name}. Entrá a Mi tarjeta.",
        {"type": "card"},
    )


async def subscription_ending(owner_id: uuid.UUID, salon_name: str, ends_at: datetime) -> None:
    local = ends_at.astimezone(ZoneInfo(get_settings().default_timezone))
    await send_to_users(
        [owner_id],
        "Tu salón está por dejar de verse",
        f"{salon_name} está visible hasta el {local.day}/{local.month}.",
        {"type": "subscription"},
    )


async def salon_waiting_review(salon_name: str) -> None:
    async with SessionLocal() as db:
        admins = list(await db.scalars(select(User.id).where(User.role == UserRole.admin)))
    await send_to_users(admins, "Salón por aprobar", salon_name, {"type": "admin"})


async def salon_reviewed(
    owner_id: uuid.UUID, salon_name: str, approved: bool, note: str | None
) -> None:
    await send_to_users(
        [owner_id],
        "Tu salón está aprobado" if approved else "Tu salón fue suspendido",
        salon_name if approved else f"{salon_name}: {note}",
        {"type": "subscription"},  # abre Mi salón
    )
