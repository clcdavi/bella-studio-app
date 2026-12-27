import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from app.db import SessionLocal
from app.models import Booking
from tests.conftest import at, next_monday, register


async def _slots(client, salon, day):
    slug, svc = salon["salon"]["slug"], salon["service"]["id"]
    r = await client.get(f"/salons/{slug}/services/{svc}/slots", params={"date": day.isoformat()})
    assert r.status_code == 200, r.text
    return r.json()


async def _book(client, salon, headers, starts_at, staff_id=None):
    body = {"service_id": salon["service"]["id"], "starts_at": starts_at}
    if staff_id:
        body["staff_id"] = staff_id
    return await client.post(
        f"/salons/{salon['salon']['slug']}/bookings", json=body, headers=headers
    )


async def test_slots_follow_schedule(client, salon):
    day = next_monday()
    slots = await _slots(client, salon, day)
    # 09:00 a 12:00 cada 15 min (60 min de servicio, cierra 13:00) = 13 turnos
    assert len(slots) == 13
    assert datetime.fromisoformat(slots[0]["starts_at"]) == datetime.fromisoformat(at(day, 9))
    assert datetime.fromisoformat(slots[-1]["starts_at"]) == datetime.fromisoformat(at(day, 12))
    assert await _slots(client, salon, day + timedelta(days=1)) == []


async def test_book_and_slot_disappears(client, salon):
    day = next_monday()
    cli = await register(client, "c1@test.com")
    r = await _book(client, salon, cli, at(day, 10))
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "confirmed"
    starts = {datetime.fromisoformat(s["starts_at"]) for s in await _slots(client, salon, day)}
    # 09:15..10:45 se superponen con 10:00-11:00
    for hh, mm in [(9, 15), (9, 30), (9, 45), (10, 0), (10, 30), (10, 45)]:
        assert datetime.fromisoformat(at(day, hh, mm)) not in starts
    assert datetime.fromisoformat(at(day, 9)) in starts
    assert datetime.fromisoformat(at(day, 11)) in starts

    mine = (await client.get("/me/bookings", headers=cli)).json()
    assert len(mine) == 1
    assert mine[0]["salon_name"] == "Bella Uñas San Fernando"
    assert mine[0]["service_name"] == "Esmaltado semipermanente"
    assert mine[0]["staff_name"] == "Ana"
    assert mine[0]["client_phone"] is None


async def test_double_booking_rejected(client, salon):
    day = next_monday()
    a = await register(client, "a@test.com")
    b = await register(client, "b@test.com")
    assert (await _book(client, salon, a, at(day, 10))).status_code == 201
    r = await _book(client, salon, b, at(day, 10, 30))
    assert r.status_code == 409


async def test_concurrent_double_booking_only_one_wins(client, salon):
    day = next_monday()
    users = [await register(client, f"u{i}@test.com") for i in range(6)]
    results = await asyncio.gather(*(_book(client, salon, h, at(day, 11)) for h in users))
    codes = sorted(r.status_code for r in results)
    assert codes.count(201) == 1, codes
    assert codes.count(409) == 5, codes


async def test_falls_back_to_other_staff(client, salon):
    sid = salon["salon"]["id"]
    await client.post(
        f"/owner/salons/{sid}/staff",
        json={
            "name": "Bea",
            "service_ids": [salon["service"]["id"]],
            "schedule": [{"weekday": 0, "start_time": "09:00", "end_time": "13:00"}],
        },
        headers=salon["owner"],
    )
    day = next_monday()
    a = await register(client, "a@test.com")
    b = await register(client, "b@test.com")
    r1 = await _book(client, salon, a, at(day, 10))
    r2 = await _book(client, salon, b, at(day, 10))
    assert r1.status_code == r2.status_code == 201
    assert r1.json()["staff_id"] != r2.json()["staff_id"]


async def test_outside_schedule_rejected(client, salon):
    day = next_monday()
    cli = await register(client, "c@test.com")
    assert (await _book(client, salon, cli, at(day, 12, 30))).status_code == 409  # termina 13:30
    assert (await _book(client, salon, cli, at(day, 8))).status_code == 409


async def test_past_rejected(client, salon):
    cli = await register(client, "c@test.com")
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert (await _book(client, salon, cli, past)).status_code == 422


async def test_deposit_hold_and_expiry(client, salon):
    sid = salon["salon"]["id"]
    await client.patch(
        f"/owner/salons/{sid}", json={"default_deposit_percent": 30}, headers=salon["owner"]
    )
    day = next_monday()
    a = await register(client, "a@test.com")
    r = await _book(client, salon, a, at(day, 9))
    body = r.json()
    assert body["status"] == "pending_deposit"
    assert body["deposit_cents"] == 450000
    assert body["hold_expires_at"] is not None

    b = await register(client, "b@test.com")
    assert (await _book(client, salon, b, at(day, 9))).status_code == 409

    # Vence la reserva sin pagar: el horario se libera
    async with SessionLocal() as s:
        await s.execute(
            update(Booking).values(hold_expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await s.commit()
    assert any(
        datetime.fromisoformat(x["starts_at"]) == datetime.fromisoformat(at(day, 9))
        for x in await _slots(client, salon, day)
    )
    assert (await _book(client, salon, b, at(day, 9))).status_code == 201


async def test_owner_confirms_deposit(client, salon):
    sid = salon["salon"]["id"]
    await client.patch(
        f"/owner/salons/{sid}", json={"default_deposit_percent": 50}, headers=salon["owner"]
    )
    day = next_monday()
    a = await register(client, "a@test.com")
    bid = (await _book(client, salon, a, at(day, 9))).json()["id"]
    r = await client.patch(
        f"/owner/salons/{sid}/bookings/{bid}", json={"status": "confirmed"}, headers=salon["owner"]
    )
    assert r.status_code == 200
    assert r.json()["hold_expires_at"] is None
    r = await client.patch(
        f"/owner/salons/{sid}/bookings/{bid}",
        json={"status": "pending_deposit"},
        headers=salon["owner"],
    )
    assert r.status_code == 409

    agenda = await client.get(
        f"/owner/salons/{sid}/bookings",
        params={"from": at(day, 0), "to": at(day, 23)},
        headers=salon["owner"],
    )
    assert [b["id"] for b in agenda.json()] == [bid]
    assert agenda.json()[0]["client_name"] == "Test User"


async def test_client_cancel_frees_slot(client, salon):
    day = next_monday()
    a = await register(client, "a@test.com")
    bid = (await _book(client, salon, a, at(day, 9))).json()["id"]
    r = await client.post(f"/me/bookings/{bid}/cancel", headers=a)
    assert r.status_code == 200
    b = await register(client, "b@test.com")
    assert (await _book(client, salon, b, at(day, 9))).status_code == 201


async def test_cancel_window_enforced(client, salon):
    sid = salon["salon"]["id"]
    await client.patch(
        f"/owner/salons/{sid}", json={"cancellation_hours": 24 * 7}, headers=salon["owner"]
    )
    day = next_monday()
    a = await register(client, "a@test.com")
    bid = (await _book(client, salon, a, at(day, 9))).json()["id"]
    # Fuerza el turno a mañana para quedar dentro de la ventana de 7 días
    async with SessionLocal() as s:
        start = datetime.now(UTC) + timedelta(days=1)
        await s.execute(update(Booking).values(starts_at=start, ends_at=start + timedelta(hours=1)))
        await s.commit()
    r = await client.post(f"/me/bookings/{bid}/cancel", headers=a)
    assert r.status_code == 409


async def test_availability_by_day(client, salon):
    day = next_monday()
    slug, svc = salon["salon"]["slug"], salon["service"]["id"]
    r = await client.get(
        f"/salons/{slug}/services/{svc}/availability",
        params={"from": day.isoformat(), "days": 7},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert len(data) == 7
    assert (data[0]["date"], data[0]["free_slots"]) == (day.isoformat(), 13)
    assert all(d["free_slots"] == 0 for d in data[1:])
