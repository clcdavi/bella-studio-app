import asyncio
import io
from datetime import UTC, datetime, timedelta

from PIL import Image
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Booking, BookingStatus, LoyaltyVisit, User
from tests.conftest import register
from tests.test_gestion import api, link


async def enable(client, salon, prize="Un semipermanente gratis"):
    r = await client.patch(
        f"/owner/salons/{salon['salon']['id']}",
        json={"loyalty_enabled": True, "loyalty_prize": prize},
        headers=salon["owner"],
    )
    assert r.status_code == 200, r.text
    assert r.json()["loyalty_enabled"] is True


async def bookings(salon, email: str, count: int) -> list[str]:
    """Turnos confirmados, uno por semana hacia atrás."""
    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == email))
        rows = []
        for i in range(count):
            start = datetime.now(UTC) - timedelta(days=7 * (i + 1))
            rows.append(
                Booking(
                    salon_id=salon["salon"]["id"],
                    service_id=salon["service"]["id"],
                    staff_id=salon["staff"]["id"],
                    client_id=user.id,
                    starts_at=start,
                    ends_at=start + timedelta(hours=1),
                    status=BookingStatus.confirmed,
                    price_cents=100,
                )
            )
        db.add_all(rows)
        await db.commit()
        return [str(b.id) for b in rows]


async def set_status(client, salon, booking_id, status="completed"):
    return await client.patch(
        f"/owner/salons/{salon['salon']['id']}/bookings/{booking_id}",
        json={"status": status},
        headers=salon["owner"],
    )


async def cards(client, headers) -> list[dict]:
    r = await client.get("/me/cards", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def scratch(client, salon, headers, visit):
    return await client.post(
        f"/me/cards/{salon['salon']['id']}/scratch", json={"visit": visit}, headers=headers
    )


async def test_disabled_salon_has_no_card(client, salon):
    ana = await register(client, "ana@test.com")
    [b] = await bookings(salon, "ana@test.com", 1)
    assert (await set_status(client, salon, b)).status_code == 200
    assert await cards(client, ana) == []
    assert (await scratch(client, salon, ana, 1)).status_code == 404


async def test_card_shows_after_booking_but_only_attended_enables(client, salon):
    await enable(client, salon)
    ana = await register(client, "ana@test.com")
    assert await cards(client, ana) == []
    b1, b2 = await bookings(salon, "ana@test.com", 2)
    [card] = await cards(client, ana)
    assert (card["scratched"], card["available"], card["next_visit"]) == (0, 0, None)
    assert card["prize"] == "Un semipermanente gratis"

    await set_status(client, salon, b1, "no_show")
    assert (await cards(client, ana))[0]["available"] == 0
    assert (await scratch(client, salon, ana, 1)).status_code == 409

    await set_status(client, salon, b2)
    [card] = await cards(client, ana)
    assert (card["available"], card["next_visit"]) == (1, 1)


async def test_scratch_full_card_and_deliver(client, salon):
    await enable(client, salon)
    ana = await register(client, "ana@test.com")
    for b in await bookings(salon, "ana@test.com", 11):
        assert (await set_status(client, salon, b)).status_code == 200

    # En orden, sin saltear.
    assert (await scratch(client, salon, ana, 2)).status_code == 409
    kinds = []
    for n in range(1, 11):
        r = await scratch(client, salon, ana, n)
        assert r.status_code == 200, r.text
        kinds.append(r.json()["kind"])
    assert kinds == ["heart"] * 4 + ["bonus"] + ["heart"] * 4 + ["prize"]

    # Repetir no cambia nada.
    again = (await scratch(client, salon, ana, 10)).json()
    assert again["kind"] == "prize"
    card = again["card"]
    assert (card["card_number"], card["scratched"], card["available"]) == (2, 0, 1)
    assert [r["kind"] for r in card["rewards"]] == ["bonus", "prize"]

    sid = salon["salon"]["id"]
    r = await client.get(f"/owner/salons/{sid}/rewards", headers=salon["owner"])
    pending = r.json()
    assert [p["kind"] for p in pending] == ["bonus", "prize"]
    for p in pending:
        url = f"/owner/salons/{sid}/rewards/{p['id']}/deliver"
        assert (await client.post(url, headers=ana)).status_code == 403
        assert (await client.post(url, headers=salon["owner"])).status_code == 204
    r = await client.get(f"/owner/salons/{sid}/rewards", headers=salon["owner"])
    assert r.json() == []
    assert (await cards(client, ana))[0]["rewards"] == []


async def test_completed_card_stays_until_next_visit(client, salon):
    await enable(client, salon)
    ana = await register(client, "ana@test.com")
    for b in await bookings(salon, "ana@test.com", 10):
        await set_status(client, salon, b)
    for n in range(1, 11):
        await scratch(client, salon, ana, n)
    [card] = await cards(client, ana)
    assert (card["card_number"], card["scratched"], card["available"]) == (1, 10, 0)


async def test_cards_are_private(client, salon):
    await enable(client, salon)
    ana = await register(client, "ana@test.com")
    bea = await register(client, "bea@test.com")
    [b] = await bookings(salon, "ana@test.com", 1)
    await set_status(client, salon, b)
    assert await cards(client, bea) == []
    assert (await scratch(client, salon, bea, 1)).status_code == 409
    assert (await cards(client, ana))[0]["available"] == 1
    assert (await client.get("/me/cards")).status_code == 401


async def test_gestion_completes_and_adds_visits(client, salon):
    creds = await link(client, salon)
    await enable(client, salon)
    ana = await register(client, "ana@test.com")
    b1, b2 = await bookings(salon, "ana@test.com", 2)
    url = f"/integrations/gestion/bookings/{b1}"

    # Hasta que no fue atendida, Gestión no puede asociar nada.
    r = await client.put(f"{url}/loyalty", json={"visit_ref": "g-1"}, headers=api(creds))
    assert r.status_code == 409

    for _ in range(2):
        r = await client.post(f"{url}/status", json={"status": "completed"}, headers=api(creds))
        assert r.status_code == 200
    assert (await cards(client, ana))[0]["available"] == 1

    for expected in (True, False):  # idempotente por visit_ref
        r = await client.put(f"{url}/loyalty", json={"visit_ref": "g-1"}, headers=api(creds))
        assert r.json() == {"granted": expected}
    assert (await cards(client, ana))[0]["available"] == 2


async def test_credit_from_gestion(client, salon):
    creds = await link(client, salon)
    await enable(client, salon)
    ana = await register(client, "ana@test.com")
    ids = await bookings(salon, "ana@test.com", 5)
    for b in ids:
        await set_status(client, salon, b)
    url = f"/integrations/gestion/bookings/{ids[0]}/loyalty"

    async def credit(kind, amount):
        body = {"credit": {"kind": kind, "amount": amount}}
        return await client.put(url, json=body, headers=api(creds))

    for n in range(1, 6):
        await scratch(client, salon, ana, n)
    [card] = await cards(client, ana)
    assert card["credit"] is None
    assert [r["kind"] for r in card["rewards"]] == ["bonus"]

    # El salón carga el saldo: el Bella Dólar queda entregado.
    assert (await credit("pesos", 300000)).status_code == 200
    [card] = await cards(client, ana)
    assert card["credit"] == {"kind": "pesos", "amount": 300000}
    assert card["rewards"] == []

    # Al gastarlo, el saldo desaparece.
    await credit("pesos", 0)
    assert (await cards(client, ana))[0]["credit"] is None

    assert (await credit("percent", 10001)).status_code == 422
    assert (await credit("pesos", -1)).status_code == 422


async def test_credit_loaded_before_scratching(client, salon):
    creds = await link(client, salon)
    await enable(client, salon)
    ana = await register(client, "ana@test.com")
    ids = await bookings(salon, "ana@test.com", 5)
    for b in ids:
        await set_status(client, salon, b)
    await client.put(
        f"/integrations/gestion/bookings/{ids[0]}/loyalty",
        json={"credit": {"kind": "percent", "amount": 1250}},
        headers=api(creds),
    )
    for n in range(1, 6):
        r = await scratch(client, salon, ana, n)
    assert r.json()["kind"] == "bonus"
    assert r.json()["card"]["rewards"] == []
    assert r.json()["card"]["credit"] == {"kind": "percent", "amount": 1250}


async def test_gestion_cannot_touch_other_salon(client, salon):
    creds = await link(client, salon)
    other = await register(client, "otra@test.com", role="owner")
    r = await client.post("/owner/salons", json={"name": "Otro salón"}, headers=other)
    sid = r.json()["id"]
    r = await client.post(f"/owner/salons/{sid}/gestion", headers=other)
    foreign = {"Authorization": f"Bearer {r.json()['api_key']}"}
    await register(client, "ana@test.com")
    [b] = await bookings(salon, "ana@test.com", 1)
    await set_status(client, salon, b)
    url = f"/integrations/gestion/bookings/{b}/loyalty"
    assert (await client.put(url, json={"visit_ref": "x"}, headers=foreign)).status_code == 404
    assert (await client.put(url, json={"visit_ref": "x"}, headers=api(creds))).status_code == 200


async def test_concurrent_visits_get_different_numbers(client, salon):
    creds = await link(client, salon)
    await enable(client, salon)
    await register(client, "ana@test.com")
    [b] = await bookings(salon, "ana@test.com", 1)
    await set_status(client, salon, b)
    url = f"/integrations/gestion/bookings/{b}/loyalty"
    refs = [f"g-{i}" for i in range(4)] * 2
    results = await asyncio.gather(
        *(client.put(url, json={"visit_ref": r}, headers=api(creds)) for r in refs)
    )
    assert all(r.status_code == 200 for r in results)
    async with SessionLocal() as db:
        numbers = list(await db.scalars(select(LoyaltyVisit.number).order_by(LoyaltyVisit.number)))
    assert numbers == [1, 2, 3, 4, 5]


async def test_card_settings_from_gestion(client, salon):
    creds = await link(client, salon)
    url = "/integrations/gestion/card"
    r = await client.get(url, headers=api(creds))
    assert r.json() == {
        "salon_name": "Bella Uñas San Fernando",
        "enabled": False,
        "prize": None,
        "art_url": None,
        "pending": [],
    }
    r = await client.patch(
        url, json={"enabled": True, "prize": " Manos gratis "}, headers=api(creds)
    )
    assert (r.json()["enabled"], r.json()["prize"]) == (True, "Manos gratis")
    # Lo que no se manda no cambia.
    r = await client.patch(url, json={"enabled": False}, headers=api(creds))
    assert (r.json()["enabled"], r.json()["prize"]) == (False, "Manos gratis")
    await client.patch(url, json={"enabled": True}, headers=api(creds))

    buf = io.BytesIO()
    Image.new("RGB", (340, 220), "beige").save(buf, "PNG")
    files = {"file": ("fondo.png", buf.getvalue(), "image/png")}
    r = await client.post(f"{url}/art", files=files, headers=api(creds))
    assert r.status_code == 200 and "/media/" in r.json()["art_url"]
    r = await client.post(f"{url}/art", files={"file": ("x.png", b"no")}, headers=api(creds))
    assert r.status_code == 422
    r = await client.patch(url, json={"clear_art": True}, headers=api(creds))
    assert r.json()["art_url"] is None

    ana = await register(client, "ana@test.com")
    for b in await bookings(salon, "ana@test.com", 5):
        await set_status(client, salon, b)
    for n in range(1, 6):
        await scratch(client, salon, ana, n)
    [p] = (await client.get(url, headers=api(creds))).json()["pending"]
    assert (p["kind"], p["client_name"]) == ("bonus", "Test User")
    r = await client.post(f"{url}/rewards/{p['id']}/deliver", headers=api(creds))
    assert r.status_code == 204
    assert (await client.get(url, headers=api(creds))).json()["pending"] == []
    assert (await client.get(url)).status_code == 401
    assert (await client.patch(url, json={}, headers=salon["owner"])).status_code == 401
