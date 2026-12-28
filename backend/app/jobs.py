"""Tareas periódicas. Uso: python -m app.jobs (loop) o python -m app.jobs once."""

import asyncio
import logging
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.config import get_settings
from app.db import SessionLocal
from app.models import Booking, BookingStatus
from app.services import gestion, notifications, ratelimit, subscriptions

log = logging.getLogger("jobs")
INTERVAL_SECONDS = 60


async def release_expired_holds() -> int:
    now = datetime.now(UTC)
    async with SessionLocal() as db:
        res = await db.execute(
            update(Booking)
            .where(
                Booking.status == BookingStatus.pending_deposit,
                Booking.hold_expires_at.is_not(None),
                Booking.hold_expires_at <= now,
            )
            .values(status=BookingStatus.cancelled, cancelled_at=now)
            .returning(Booking.id, Booking.salon_id)
        )
        rows = [(r.id, r.salon_id) for r in res]
        await gestion.enqueue_many(db, rows)
        await db.commit()
        return len(rows)


async def send_reminders() -> int:
    now = datetime.now(UTC)
    horizon = now + timedelta(hours=get_settings().reminder_hours_before)
    async with SessionLocal() as db:
        # SKIP LOCKED: si corren dos workers, cada turno se recuerda una sola vez.
        rows = list(
            await db.scalars(
                select(Booking)
                .where(
                    Booking.status == BookingStatus.confirmed,
                    Booking.reminder_sent_at.is_(None),
                    Booking.starts_at > now,
                    Booking.starts_at <= horizon,
                )
                .with_for_update(skip_locked=True)
                .limit(200)
            )
        )
        for b in rows:
            b.reminder_sent_at = now
        await db.commit()
    for b in rows:
        await notifications.booking_reminder(b.id)
    return len(rows)


async def subscriptions_tick() -> None:
    async with SessionLocal() as db:
        await subscriptions.start_trials(db)
        await db.commit()
        await subscriptions.sync_stale(db)
        reminders = await subscriptions.take_reminders(db)
    for owner_id, salon_name, ends_at in reminders:
        await notifications.subscription_ending(owner_id, salon_name, ends_at)


async def run_once() -> None:
    released = await release_expired_holds()
    reminded = await send_reminders()
    delivered = await gestion.deliver_pending()
    async with SessionLocal() as db:
        await ratelimit.purge_expired(db)
    await subscriptions_tick()
    if released or reminded or delivered:
        log.info(
            "reservas liberadas=%s recordatorios=%s webhooks=%s", released, reminded, delivered
        )


async def loop() -> None:
    while True:
        try:
            await run_once()
        except Exception:  # noqa: BLE001 - el loop no debe morir
            log.exception("Error en jobs")
        await asyncio.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_once() if sys.argv[1:] == ["once"] else loop())
