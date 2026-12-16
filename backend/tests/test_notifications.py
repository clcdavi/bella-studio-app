import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update

from app import jobs
from app.db import SessionLocal
from app.models import Booking, BookingStatus, PushToken
from app.services import notifications
from tests.conftest import at, next_monday, register


@pytest.fixture
def sent(monkeypatch):
    messages: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        batch = json.loads(request.content)
        messages.extend(batch)
        data = [
            {"status": "error", "details": {"error": "DeviceNotRegistered"}}
            if "Muerto" in m["to"]
            else {"status": "ok"}
            for m in batch
        ]
        return httpx.Response(200, json={"data": data})

    monkeypatch.setattr(notifications, "transport", httpx.MockTransport(handler))
    return messages


async def add_token(client, headers, token):
    r = await client.post("/auth/push-tokens", json={"token": token}, headers=headers)
    assert r.status_code == 204


async def test_push_token_validation(client):
    cli = await register(client, "c@test.com")
    r = await client.post("/auth/push-tokens", json={"token": "cualquier-cosa"}, headers=cli)
    assert r.status_code == 422


async def test_owner_notified_on_new_booking_and_client_on_confirm(client, salon, sent):
    await add_token(client, salon["owner"], "ExponentPushToken[duena]")
    cli = await register(client, "c@test.com")
    await add_token(client, cli, "ExponentPushToken[cliente]")
    sid = salon["salon"]["id"]
    await client.patch(
        f"/owner/salons/{sid}", json={"default_deposit_percent": 20}, headers=salon["owner"]
    )
    r = await client.post(
        f"/salons/{salon['salon']['slug']}/bookings",
        json={"service_id": salon["service"]["id"], "starts_at": at(next_monday(), 10)},
        headers=cli,
    )
    assert r.status_code == 201
    assert sent[0]["to"] == "ExponentPushToken[duena]"
    assert sent[0]["title"] == "Nuevo turno"
    assert "esperando seña" in sent[0]["body"]

    await client.patch(
        f"/owner/salons/{sid}/bookings/{r.json()['id']}",
        json={"status": "confirmed"},
        headers=salon["owner"],
    )
    assert sent[-1]["to"] == "ExponentPushToken[cliente]"
    assert sent[-1]["title"] == "Turno confirmado"


async def test_dead_tokens_removed(client, salon, sent):
    await add_token(client, salon["owner"], "ExponentPushToken[Muerto]")
    cli = await register(client, "c@test.com")
    await client.post(
        f"/salons/{salon['salon']['slug']}/bookings",
        json={"service_id": salon["service"]["id"], "starts_at": at(next_monday(), 10)},
        headers=cli,
    )
    async with SessionLocal() as s:
        assert (await s.scalars(select(PushToken))).all() == []


async def test_jobs_release_holds_and_send_reminders_once(client, salon, sent):
    cli = await register(client, "c@test.com")
    await add_token(client, cli, "ExponentPushToken[cliente]")
    r = await client.post(
        f"/salons/{salon['salon']['slug']}/bookings",
        json={"service_id": salon["service"]["id"], "starts_at": at(next_monday(), 10)},
        headers=cli,
    )
    bid = r.json()["id"]
    # Mueve el turno a dentro de 3 horas
    start = datetime.now(UTC) + timedelta(hours=3)
    async with SessionLocal() as s:
        await s.execute(update(Booking).values(starts_at=start, ends_at=start + timedelta(hours=1)))
        await s.commit()
    await jobs.run_once()
    await jobs.run_once()
    reminders = [m for m in sent if m["title"] == "Recordatorio de turno"]
    assert len(reminders) == 1
    assert reminders[0]["data"]["booking_id"] == bid

    # Reserva con seña vencida → liberada por el job
    async with SessionLocal() as s:
        await s.execute(
            update(Booking).values(
                status=BookingStatus.pending_deposit,
                hold_expires_at=datetime.now(UTC) - timedelta(minutes=1),
            )
        )
        await s.commit()
    assert await jobs.release_expired_holds() == 1
