"""Integración opcional con Bella Studio Gestión.

- Gestión -> marketplace: API con clave por salón (bloqueos de horario, estados).
- Marketplace -> Gestión: webhooks firmados con HMAC-SHA256, vía bandeja de salida
  (outbox) con reintentos. El payload siempre es el estado actual del turno, así que
  reenviar un evento es inofensivo (idempotente por `booking.id`).
"""

import hashlib
import hmac
import json
import logging
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import SessionLocal
from app.models import Booking, GestionIntegration, OutboxEvent, StaffBlock
from app.services.crypto import decrypt, encrypt

log = logging.getLogger(__name__)
transport: httpx.AsyncBaseTransport | None = None  # inyectable en tests

API_KEY_PREFIX = "bsk_"
SIGNATURE_HEADER = "X-Bella-Signature"
MAX_ATTEMPTS = 12
TIMEOUT_SECONDS = 10


# ---------- Claves ----------
def hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()


def new_credentials() -> tuple[str, str]:
    """Devuelve (api_key, webhook_secret) en claro. Se muestran una sola vez."""
    return API_KEY_PREFIX + secrets.token_urlsafe(32), "whsec_" + secrets.token_urlsafe(32)


def apply_credentials(integration: GestionIntegration, api_key: str, webhook_secret: str) -> None:
    integration.api_key_hash = hash_key(api_key)
    integration.api_key_prefix = api_key[:12]
    integration.webhook_secret_enc = encrypt(webhook_secret)


# ---------- Firma ----------
def sign(secret: str, timestamp: int, body: bytes) -> str:
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return f"t={timestamp},v1={mac.hexdigest()}"


def verify(secret: str, header: str | None, body: bytes, tolerance: int = 300) -> bool:
    """Verificación de referencia (la usa Gestión del otro lado)."""
    if not header:
        return False
    parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
    try:
        ts = int(parts.get("t", ""))
    except ValueError:
        return False
    if abs(time.time() - ts) > tolerance:
        return False
    expected = sign(secret, ts, body).split("v1=", 1)[1]
    return hmac.compare_digest(expected, parts.get("v1", ""))


# ---------- Bloqueos ----------
def block_clause(salon_id: uuid.UUID, staff_ids: list[uuid.UUID]):
    """Bloqueos que afectan a esas profesionales: los propios y los de todo el salón."""
    return and_(
        StaffBlock.salon_id == salon_id,
        or_(StaffBlock.staff_id.in_(staff_ids), StaffBlock.staff_id.is_(None)),
    )


async def blocked(
    db: AsyncSession, salon_id: uuid.UUID, staff_id: uuid.UUID, start: datetime, end: datetime
) -> bool:
    hit = await db.scalar(
        select(StaffBlock.id)
        .where(
            block_clause(salon_id, [staff_id]),
            StaffBlock.starts_at < end,
            StaffBlock.ends_at > start,
        )
        .limit(1)
    )
    return hit is not None


# ---------- Outbox ----------
async def enqueue(db: AsyncSession, booking: Booking, event_type: str = "booking.updated") -> bool:
    """Encola el aviso si el salón tiene Gestión vinculada con webhook. No hace commit."""
    has_webhook = await db.scalar(
        select(GestionIntegration.id).where(
            GestionIntegration.salon_id == booking.salon_id,
            GestionIntegration.is_active.is_(True),
            GestionIntegration.webhook_url.is_not(None),
        )
    )
    if has_webhook is None:
        return False
    db.add(OutboxEvent(salon_id=booking.salon_id, booking_id=booking.id, event_type=event_type))
    return True


async def enqueue_many(db: AsyncSession, rows: list[tuple[uuid.UUID, uuid.UUID]]) -> int:
    """rows = [(booking_id, salon_id)] de un UPDATE masivo."""
    if not rows:
        return 0
    salon_ids = {sid for _, sid in rows}
    linked = set(
        await db.scalars(
            select(GestionIntegration.salon_id).where(
                GestionIntegration.salon_id.in_(salon_ids),
                GestionIntegration.is_active.is_(True),
                GestionIntegration.webhook_url.is_not(None),
            )
        )
    )
    events = [
        OutboxEvent(salon_id=sid, booking_id=bid, event_type="booking.updated")
        for bid, sid in rows
        if sid in linked
    ]
    db.add_all(events)
    return len(events)


def booking_payload(b: Booking) -> dict:
    return {
        "id": str(b.id),
        "status": b.status.value,
        "starts_at": b.starts_at.isoformat(),
        "ends_at": b.ends_at.isoformat(),
        "price_cents": b.price_cents,
        "deposit_cents": b.deposit_cents,
        "deposit_paid": any(p.status.value == "approved" for p in b.payments),
        "client_notes": b.client_notes,
        "service": {
            "id": str(b.service_id),
            "name": b.service.name,
            "duration_minutes": b.service.duration_minutes,
        },
        "staff": {
            "id": str(b.staff_id),
            "name": b.staff.name,
            "external_ref": b.staff.external_ref,
        },
        "client": {"name": b.client.full_name, "phone": b.client.phone},
        "updated_at": b.updated_at.isoformat() if b.updated_at else None,
    }


PAYLOAD_LOAD = (
    selectinload(Booking.service),
    selectinload(Booking.staff),
    selectinload(Booking.client),
    selectinload(Booking.payments),
)


def _backoff(attempts: int) -> timedelta:
    return timedelta(seconds=min(30 * 2 ** (attempts - 1), 6 * 3600))


async def deliver_pending(limit: int = 50) -> int:
    """Entrega eventos vencidos. SKIP LOCKED permite varios workers en paralelo."""
    now = datetime.now(UTC)
    delivered = 0
    async with SessionLocal() as db:
        events = list(
            await db.scalars(
                select(OutboxEvent)
                .where(
                    OutboxEvent.delivered_at.is_(None),
                    OutboxEvent.next_attempt_at <= now,
                    OutboxEvent.attempts < MAX_ATTEMPTS,
                )
                .order_by(OutboxEvent.created_at)
                .with_for_update(skip_locked=True)
                .limit(limit)
            )
        )
        if not events:
            return 0
        integrations = {
            i.salon_id: i
            for i in await db.scalars(
                select(GestionIntegration).where(
                    GestionIntegration.salon_id.in_({e.salon_id for e in events})
                )
            )
        }
        bookings = {
            b.id: b
            for b in await db.scalars(
                select(Booking)
                .where(Booking.id.in_({e.booking_id for e in events}))
                .options(*PAYLOAD_LOAD)
            )
        }
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=transport) as http:
            for event in events:
                integration = integrations.get(event.salon_id)
                booking = bookings.get(event.booking_id)
                if (
                    integration is None
                    or not integration.is_active
                    or not integration.webhook_url
                    or booking is None
                ):
                    event.delivered_at = now
                    event.last_error = "descartado: integración inactiva"
                    continue
                event.attempts += 1
                body = json.dumps(
                    {
                        "id": str(event.id),
                        "type": event.event_type,
                        "salon_id": str(event.salon_id),
                        "created_at": event.created_at.isoformat(),
                        "booking": booking_payload(booking),
                    },
                    separators=(",", ":"),
                ).encode()
                headers = {
                    "Content-Type": "application/json",
                    "X-Bella-Event": event.event_type,
                    "X-Bella-Delivery": str(event.id),
                    SIGNATURE_HEADER: sign(
                        decrypt(integration.webhook_secret_enc), int(time.time()), body
                    ),
                }
                try:
                    r = await http.post(integration.webhook_url, content=body, headers=headers)
                    ok = 200 <= r.status_code < 300
                    error = None if ok else f"HTTP {r.status_code}: {r.text[:200]}"
                except httpx.HTTPError as exc:
                    ok, error = False, f"{type(exc).__name__}: {exc}"[:300]
                if ok:
                    event.delivered_at = now
                    event.last_error = None
                    integration.last_delivery_at = now
                    integration.last_error = None
                    delivered += 1
                else:
                    event.last_error = error
                    event.next_attempt_at = now + _backoff(event.attempts)
                    integration.last_error = error
                    log.warning("Webhook Gestión falló (%s): %s", event.id, error)
        await db.commit()
    return delivered
