import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update

from app import jobs
from app.db import SessionLocal
from app.models import Booking, BookingStatus, OutboxEvent
from app.services import gestion
from tests.conftest import at, next_monday, register

HOOK = "https://gestion.example.com/api/marketplace/webhook"


@pytest.fixture
def received(monkeypatch):
    calls: list[dict] = []
    state = {"status": 200}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(
            {
                "url": str(request.url),
                "body": request.content,
                "signature": request.headers.get(gestion.SIGNATURE_HEADER),
                "event": request.headers.get("X-Bella-Event"),
            }
        )
        return httpx.Response(state["status"], json={"ok": True})

    monkeypatch.setattr(gestion, "transport", httpx.MockTransport(handler))
    return {"calls": calls, "state": state}


async def link(client, salon, webhook_url=HOOK) -> dict:
    sid = salon["salon"]["id"]
    r = await client.post(
        f"/owner/salons/{sid}/gestion", json={"webhook_url": webhook_url}, headers=salon["owner"]
    )
    assert r.status_code == 200, r.text
    creds = r.json()
    assert creds["api_key"].startswith("bsk_")
    return {"Authorization": f"Bearer {creds['api_key']}", "secret": creds["webhook_secret"]}


def api(creds: dict) -> dict:
    return {"Authorization": creds["Authorization"]}


async def book(client, salon, headers, hh=10):
    day = next_monday()
    return await client.post(
        f"/salons/{salon['salon']['slug']}/bookings",
        json={"service_id": salon["service"]["id"], "starts_at": at(day, hh)},
        headers=headers,
    )


async def test_link_status_rotate_and_auth(client, salon):
    sid = salon["salon"]["id"]
    r = await client.get(f"/owner/salons/{sid}/gestion", headers=salon["owner"])
    assert r.json()["linked"] is False

    creds = await link(client, salon)
    r = await client.get("/integrations/gestion/me", headers=api(creds))
    assert r.status_code == 200
    me = r.json()
    assert me["salon"]["id"] == sid
    assert me["staff"][0]["name"] == "Ana"

    status = (await client.get(f"/owner/salons/{sid}/gestion", headers=salon["owner"])).json()
    assert status["linked"] and status["api_key_prefix"].startswith("bsk_")
    assert status["last_used_at"] is not None
    assert "api_key" not in status

    # Rotar invalida la clave anterior.
    new = await link(client, salon)
    assert (await client.get("/integrations/gestion/me", headers=api(creds))).status_code == 401
    assert (await client.get("/integrations/gestion/me", headers=api(new))).status_code == 200

    # Pausar corta el acceso.
    r = await client.patch(
        f"/owner/salons/{sid}/gestion", json={"is_active": False}, headers=salon["owner"]
    )
    assert r.json()["is_active"] is False
    assert (await client.get("/integrations/gestion/me", headers=api(new))).status_code == 401

    # Ni sin clave ni con un JWT de usuario.
    assert (await client.get("/integrations/gestion/me")).status_code == 401
    assert (await client.get("/integrations/gestion/me", headers=salon["owner"])).status_code == 401


async def test_other_owner_cannot_link(client, salon):
    other = await register(client, "otra@test.com", role="owner")
    r = await client.post(f"/owner/salons/{salon['salon']['id']}/gestion", headers=other)
    assert r.status_code == 404


async def test_invalid_webhook_url(client, salon):
    r = await client.post(
        f"/owner/salons/{salon['salon']['id']}/gestion",
        json={"webhook_url": "ftp://x"},
        headers=salon["owner"],
    )
    assert r.status_code == 422


async def test_staff_mapping(client, salon):
    creds = await link(client, salon)
    staff_id = salon["staff"]["id"]
    r = await client.put(
        f"/integrations/gestion/staff/{staff_id}/external-ref",
        json={"external_ref": "7"},
        headers=api(creds),
    )
    assert r.status_code == 200
    staff = (
        await client.get(f"/owner/salons/{salon['salon']['id']}/staff", headers=salon["owner"])
    ).json()
    assert staff[0]["external_ref"] == "7"

    # El dueño crea otra con el mismo id: conflicto.
    r = await client.post(
        f"/owner/salons/{salon['salon']['id']}/staff",
        json={"name": "Bea", "external_ref": "7"},
        headers=salon["owner"],
    )
    assert r.status_code == 409


async def test_block_hides_slots_and_prevents_booking(client, salon):
    creds = await link(client, salon, webhook_url=None)
    await client.put(
        f"/integrations/gestion/staff/{salon['staff']['id']}/external-ref",
        json={"external_ref": "7"},
        headers=api(creds),
    )
    day = next_monday()
    r = await client.put(
        "/integrations/gestion/blocks/turno-55",
        json={"starts_at": at(day, 10), "ends_at": at(day, 11), "staff_ref": "7", "note": "Tel"},
        headers=api(creds),
    )
    assert r.status_code == 200, r.text
    assert r.json()["conflicts"] == []

    slug = salon["salon"]["slug"]
    sid = salon["service"]["id"]
    r = await client.get(f"/salons/{slug}/services/{sid}/slots", params={"date": day.isoformat()})
    slots = r.json()
    starts = {datetime.fromisoformat(s["starts_at"]) for s in slots}
    assert datetime.fromisoformat(at(day, 10)) not in starts
    assert datetime.fromisoformat(at(day, 9, 30)) not in starts  # se pisaría 10:00-10:30
    assert datetime.fromisoformat(at(day, 11)) in starts

    cli = await register(client, "c@test.com")
    assert (await book(client, salon, cli, 10)).status_code == 409

    # Mover el bloqueo (mismo external_id) libera las 10.
    r = await client.put(
        "/integrations/gestion/blocks/turno-55",
        json={"starts_at": at(day, 12), "ends_at": at(day, 13), "staff_ref": "7"},
        headers=api(creds),
    )
    assert r.status_code == 200
    assert (await book(client, salon, cli, 10)).status_code == 201
    assert (await book(client, salon, cli, 12)).status_code == 409

    # Borrar (idempotente) libera las 12.
    for _ in range(2):
        r = await client.delete("/integrations/gestion/blocks/turno-55", headers=api(creds))
        assert r.status_code == 204
    assert (await book(client, salon, cli, 12)).status_code == 201


async def test_salon_wide_block_and_conflicts(client, salon):
    creds = await link(client, salon, webhook_url=None)
    cli = await register(client, "c@test.com")
    booked = await book(client, salon, cli, 10)
    assert booked.status_code == 201
    day = next_monday()
    r = await client.put(
        "/integrations/gestion/blocks/feriado",
        json={"starts_at": at(day, 9), "ends_at": at(day, 13)},
        headers=api(creds),
    )
    assert r.status_code == 200
    assert r.json()["staff_id"] is None
    assert r.json()["conflicts"] == [booked.json()["id"]]
    assert (await book(client, salon, cli, 11)).status_code == 409


async def test_block_validation(client, salon):
    creds = await link(client, salon, webhook_url=None)
    day = next_monday()
    r = await client.put(
        "/integrations/gestion/blocks/x",
        json={"starts_at": at(day, 11), "ends_at": at(day, 10)},
        headers=api(creds),
    )
    assert r.status_code == 422
    r = await client.put(
        "/integrations/gestion/blocks/x",
        json={"starts_at": at(day, 10), "ends_at": at(day, 11), "staff_ref": "sin-vincular"},
        headers=api(creds),
    )
    assert r.status_code == 422


async def test_webhook_delivery_signed(client, salon, received):
    creds = await link(client, salon)
    cli = await register(client, "c@test.com")
    r = await book(client, salon, cli)
    assert r.status_code == 201
    booking_id = r.json()["id"]

    assert await gestion.deliver_pending() == 1
    call = received["calls"][0]
    assert call["url"] == HOOK
    assert call["event"] == "booking.created"
    assert gestion.verify(creds["secret"], call["signature"], call["body"])
    assert not gestion.verify("otro-secreto", call["signature"], call["body"])
    payload = json.loads(call["body"])
    assert payload["booking"]["id"] == booking_id
    assert payload["booking"]["service"]["name"] == "Esmaltado semipermanente"
    assert payload["booking"]["client"]["name"] == "Test User"

    # Ya entregado: no se reenvía.
    assert await gestion.deliver_pending() == 0

    # Cancelación del cliente -> booking.updated con estado cancelado.
    r = await client.post(f"/me/bookings/{booking_id}/cancel", headers=cli)
    assert r.status_code == 200
    assert await gestion.deliver_pending() == 1
    last = json.loads(received["calls"][-1]["body"])
    assert last["type"] == "booking.updated"
    assert last["booking"]["status"] == "cancelled"


async def test_webhook_retries_with_backoff(client, salon, received):
    await link(client, salon)
    cli = await register(client, "c@test.com")
    assert (await book(client, salon, cli)).status_code == 201

    received["state"]["status"] = 500
    assert await gestion.deliver_pending() == 0
    async with SessionLocal() as db:
        event = await db.scalar(select(OutboxEvent))
        assert event.attempts == 1 and event.delivered_at is None
        assert event.next_attempt_at > datetime.now(UTC)
        # Simula que pasó el tiempo de espera.
        await db.execute(
            update(OutboxEvent).values(next_attempt_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await db.commit()
    sid = salon["salon"]["id"]
    status = (await client.get(f"/owner/salons/{sid}/gestion", headers=salon["owner"])).json()
    assert status["pending_events"] == 1 and "HTTP 500" in status["last_error"]

    received["state"]["status"] = 200
    assert await gestion.deliver_pending() == 1
    status = (await client.get(f"/owner/salons/{sid}/gestion", headers=salon["owner"])).json()
    assert status["pending_events"] == 0 and status["last_error"] is None


async def test_no_events_without_integration(client, salon, received):
    cli = await register(client, "c@test.com")
    assert (await book(client, salon, cli)).status_code == 201
    async with SessionLocal() as db:
        assert await db.scalar(select(OutboxEvent)) is None


async def test_expired_hold_release_is_notified(client, salon, received):
    await link(client, salon)
    sid = salon["salon"]["id"]
    await client.patch(
        f"/owner/salons/{sid}", json={"default_deposit_percent": 30}, headers=salon["owner"]
    )
    cli = await register(client, "c@test.com")
    r = await book(client, salon, cli)
    assert r.json()["status"] == "pending_deposit"
    async with SessionLocal() as db:
        await db.execute(
            update(Booking).values(hold_expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await db.commit()
    assert await jobs.release_expired_holds() == 1
    assert await gestion.deliver_pending() == 2
    assert json.loads(received["calls"][-1]["body"])["booking"]["status"] == "cancelled"


async def test_gestion_marks_completed_and_resync(client, salon):
    creds = await link(client, salon, webhook_url=None)
    cli = await register(client, "c@test.com")
    booking_id = (await book(client, salon, cli)).json()["id"]

    r = await client.post(
        f"/integrations/gestion/bookings/{booking_id}/status",
        json={"status": "completed"},
        headers=api(creds),
    )
    assert r.status_code == 200 and r.json()["status"] == "completed"
    # Repetir es inofensivo; volver atrás no.
    r = await client.post(
        f"/integrations/gestion/bookings/{booking_id}/status",
        json={"status": "completed"},
        headers=api(creds),
    )
    assert r.status_code == 200
    r = await client.post(
        f"/integrations/gestion/bookings/{booking_id}/status",
        json={"status": "confirmed"},
        headers=api(creds),
    )
    assert r.status_code == 422

    rows = (await client.get("/integrations/gestion/bookings", headers=api(creds))).json()
    assert [b["id"] for b in rows] == [booking_id]
    assert rows[0]["status"] == "completed"
    async with SessionLocal() as db:
        assert (await db.get(Booking, rows[0]["id"])).status == BookingStatus.completed


async def test_unlink_clears_blocks(client, salon):
    creds = await link(client, salon, webhook_url=None)
    day = next_monday()
    await client.put(
        "/integrations/gestion/blocks/b1",
        json={"starts_at": at(day, 9), "ends_at": at(day, 13)},
        headers=api(creds),
    )
    cli = await register(client, "c@test.com")
    assert (await book(client, salon, cli)).status_code == 409
    r = await client.delete(f"/owner/salons/{salon['salon']['id']}/gestion", headers=salon["owner"])
    assert r.status_code == 204
    assert (await client.get("/integrations/gestion/me", headers=api(creds))).status_code == 401
    assert (await book(client, salon, cli)).status_code == 201
