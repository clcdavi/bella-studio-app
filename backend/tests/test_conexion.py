"""Conexión con Gestión: código de un toque, horarios, catálogo, pagos y abono."""

import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select, update

from app.config import get_settings
from app.db import SessionLocal
from app.models import Booking, GestionConnectCode, Service
from app.services import gestion
from tests.conftest import at, next_monday, register
from tests.test_gestion import HOOK, api, book, link, received  # noqa: F401
from tests.test_payments import connect as connect_mp
from tests.test_payments import deposit_booking, fake_mp, sign  # noqa: F401

G = "/integrations/gestion"


def bodies(received):  # noqa: F811
    return [json.loads(c["body"]) for c in received["calls"]]


# ---------- 1. Conectar con un toque ----------
async def _code(client, salon) -> str:
    sid = salon["salon"]["id"]
    r = await client.post(f"/owner/salons/{sid}/gestion/connect", headers=salon["owner"])
    assert r.status_code == 200, r.text
    url = urlparse(r.json()["url"])
    assert url.path == "/configuracion/marketplace/conectar"
    return parse_qs(url.query)["code"][0]


async def test_connect_with_one_tap(client, salon):
    code = await _code(client, salon)
    assert code.startswith("bsc_") and 24 <= len(code) <= 104
    async with SessionLocal() as db:
        assert (await db.scalar(select(GestionConnectCode))).code_hash != code

    for _ in range(2):  # ver no gasta el código
        r = await client.post(f"{G}/connect/preview", json={"code": code})
        assert r.status_code == 200
        assert r.json() == {
            "salon": {"name": "Bella Uñas San Fernando"},
            "owner_email": "d***@test.com",
        }
    # Una dirección inválida tampoco lo gasta.
    r = await client.post(f"{G}/connect", json={"code": code, "webhook_url": "ftp://x"})
    assert r.status_code == 422
    r = await client.post(f"{G}/connect", json={"code": code, "webhook_url": HOOK})
    assert r.status_code == 200, r.text
    keys = r.json()
    assert keys["webhook_secret"].startswith("whsec_")
    auth = {"Authorization": f"Bearer {keys['api_key']}"}
    assert (await client.get(f"{G}/me", headers=auth)).status_code == 200

    for path in ("connect", "connect/preview"):
        r = await client.post(f"{G}/{path}", json={"code": code, "webhook_url": HOOK})
        assert r.status_code == 410
    # Conectar de nuevo rota las claves y reactiva la conexión pausada.
    sid = salon["salon"]["id"]
    await client.patch(
        f"/owner/salons/{sid}/gestion", json={"is_active": False}, headers=salon["owner"]
    )
    r = await client.post(
        f"{G}/connect", json={"code": await _code(client, salon), "webhook_url": HOOK}
    )
    assert (await client.get(f"{G}/me", headers=auth)).status_code == 401
    auth = {"Authorization": f"Bearer {r.json()['api_key']}"}
    assert (await client.get(f"{G}/me", headers=auth)).status_code == 200


async def test_connect_code_expires_and_new_one_replaces_it(client, salon):
    old = await _code(client, salon)
    new = await _code(client, salon)
    assert (await client.post(f"{G}/connect/preview", json={"code": old})).status_code == 410
    assert (await client.post(f"{G}/connect/preview", json={"code": new})).status_code == 200
    async with SessionLocal() as db:
        await db.execute(update(GestionConnectCode).values(expires_at=datetime.now(UTC)))
        await db.commit()
    r = await client.post(f"{G}/connect", json={"code": new, "webhook_url": HOOK})
    assert r.status_code == 410


async def test_connect_is_owner_only_and_rate_limited(client, salon, monkeypatch):
    other = await register(client, "otra@test.com", role="owner")
    r = await client.post(f"/owner/salons/{salon['salon']['id']}/gestion/connect", headers=other)
    assert r.status_code == 404
    monkeypatch.setattr(get_settings(), "connect_attempts_per_ip", 2)
    codes = [
        (await client.post(f"{G}/connect/preview", json={"code": "bsc_x"})).status_code
        for _ in range(3)
    ]
    assert codes == [410, 410, 429]


# ---------- 2. Ocupar horario ----------
async def test_own_blocks_reach_gestion(client, salon, received):  # noqa: F811
    creds = await link(client, salon)
    day, sid = next_monday(), salon["salon"]["id"]
    base = f"/owner/salons/{sid}/blocks"

    async def block(hh, **extra):
        r = await client.post(
            base,
            json={"starts_at": at(day, hh), "ends_at": at(day, hh + 1), **extra},
            headers=salon["owner"],
        )
        assert r.status_code == 201, r.text
        return r.json()["id"]

    one = await block(9, staff_id=salon["staff"]["id"], note="Laura")
    whole = await block(11)
    body = {"starts_at": at(day, 12), "ends_at": at(day, 13)}
    await client.put(f"{G}/blocks/g-1", json=body, headers=api(creds))

    assert await gestion.deliver_pending() == 2
    first, second = bodies(received)
    assert first["type"] == "block.updated" and "booking" not in first
    assert first["block"]["id"] == one and first["block"]["note"] == "Laura"
    assert first["block"]["staff"] == {
        "id": salon["staff"]["id"],
        "name": "Ana",
        "external_ref": None,
    }
    assert second["block"]["staff"] is None

    r = await client.get(f"{G}/blocks", params={"from": at(day, 0)}, headers=api(creds))
    assert r.json() == [first["block"], second["block"]]  # sin el de Gestión
    r = await client.get(f"{G}/blocks", params={"from": at(day, 10)}, headers=api(creds))
    assert [b["id"] for b in r.json()] == [whole]  # `ends_at > from`, estricto

    await client.delete(f"{base}/{one}", headers=salon["owner"])
    assert await gestion.deliver_pending() == 1
    last = bodies(received)[-1]
    assert (last["type"], last["block"]) == ("block.deleted", {"id": one})


async def test_block_freed_before_delivery_only_sends_deletion(client, salon, received):  # noqa: F811
    await link(client, salon)
    day, base = next_monday(), f"/owner/salons/{salon['salon']['id']}/blocks"
    r = await client.post(
        base, json={"starts_at": at(day, 9), "ends_at": at(day, 10)}, headers=salon["owner"]
    )
    await client.delete(f"{base}/{r.json()['id']}", headers=salon["owner"])
    await gestion.deliver_pending()
    assert [b["type"] for b in bodies(received)] == ["block.deleted"]


# ---------- 3. Servicios y profesionales ----------
@pytest.fixture
def catalog_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "gestion_catalog_enabled", True)


async def test_catalog_is_off_by_default(client, salon):
    creds = await link(client, salon)
    body = {"services": [_svc()], "staff": []}
    r = await client.put(f"{G}/catalog", json=body, headers=api(creds))
    assert r.status_code == 404


def _svc(ref="12", name="esmaltado  SEMIPERMANENTE", active=True, price=1800000, minutes=90):
    return {
        "external_ref": ref,
        "name": name,
        "duration_minutes": minutes,
        "price_cents": price,
        "is_active": active,
    }


async def _put_catalog(client, creds, services, staff=()):
    r = await client.put(
        f"{G}/catalog", json={"services": services, "staff": list(staff)}, headers=api(creds)
    )
    assert r.status_code == 200, r.text
    return r.json()["created"]


async def test_catalog_matches_creates_hidden_and_is_idempotent(client, salon, catalog_on):
    creds = await link(client, salon)
    sid = salon["salon"]["id"]
    cli = await register(client, "c@test.com")
    booked = (await book(client, salon, cli)).json()
    staff = [
        {"external_ref": "7", "name": "ANA", "is_active": True},
        {"external_ref": "8", "name": "Bea", "is_active": True},
    ]
    services = [_svc(), _svc("13", "Kapping")]
    assert await _put_catalog(client, creds, services, staff) == {"services": 1, "staff": 1}
    assert await _put_catalog(client, creds, services, staff) == {"services": 0, "staff": 0}

    listed = (await client.get(f"/owner/salons/{sid}/services", headers=salon["owner"])).json()
    by_id = {s["id"]: s for s in listed}
    assert len(listed) == 2
    mine = by_id.pop(salon["service"]["id"])
    assert (mine["price_cents"], mine["duration_minutes"]) == (1800000, 90)
    assert mine["is_active"] and mine["from_gestion"] and mine["category"] == "uñas"
    assert next(iter(by_id.values()))["is_active"] is False  # `true` no publica lo oculto
    team = (await client.get(f"/owner/salons/{sid}/staff", headers=salon["owner"])).json()
    assert [(m["name"], m["external_ref"], m["is_active"]) for m in team] == [
        ("ANA", "7", True),
        ("Bea", "8", False),
    ]
    assert team[0]["schedule"]

    # La reserva ya hecha conserva precio y duración, también en lo que recibe Gestión.
    row = (await client.get(f"{G}/bookings", headers=api(creds))).json()[0]
    assert row["id"] == booked["id"] and row["price_cents"] == 1500000
    assert row["service"]["duration_minutes"] == 60 and row["service"]["external_ref"] == "12"

    # Ahora une por id: cambiar el nombre no duplica. Lo que falta en la lista no se toca.
    assert await _put_catalog(client, creds, [_svc(name="Semi", active=False)]) == {
        "services": 0,
        "staff": 0,
    }
    async with SessionLocal() as db:
        rows = {s.external_ref: s for s in await db.scalars(select(Service))}
    assert (rows["12"].name, rows["12"].is_active) == ("Semi", False)
    assert rows["13"].name == "Kapping"
    await _put_catalog(client, creds, [_svc(name="Semi")])
    async with SessionLocal() as db:
        assert (await db.get(Service, rows["12"].id)).is_active is False


async def test_synced_fields_are_read_only_until_unlinked(client, salon, catalog_on):
    creds = await link(client, salon)
    sid, own = salon["salon"]["id"], salon["owner"]
    await _put_catalog(client, creds, [_svc()], [{**_svc("7", "Ana")}])
    url = f"/owner/salons/{sid}/services/{salon['service']['id']}"
    for change in ({"price_cents": 1}, {"name": "Otro"}, {"duration_minutes": 5}):
        assert (await client.patch(url, json=change, headers=own)).status_code == 409
    r = await client.patch(
        url, json={"description": "Hola", "price_cents": 1800000, "is_active": False}, headers=own
    )
    assert r.status_code == 200 and r.json()["from_gestion"] is True
    staff_url = f"/owner/salons/{sid}/staff/{salon['staff']['id']}"
    assert (await client.put(staff_url, json={"name": "Eva"}, headers=own)).status_code == 409
    assert (await client.put(staff_url, json={"name": "Ana"}, headers=own)).status_code == 200

    await client.delete(f"/owner/salons/{sid}/gestion", headers=own)
    r = await client.patch(url, json={"price_cents": 1}, headers=own)
    assert r.status_code == 200 and r.json()["from_gestion"] is False


async def test_catalog_rejects_repeated_ref(client, salon, catalog_on):
    creds = await link(client, salon)
    r = await client.put(
        f"{G}/catalog", json={"services": [_svc(), _svc()], "staff": []}, headers=api(creds)
    )
    assert r.status_code == 422


# ---------- 4. Confirmar desde Gestión ----------
async def test_gestion_confirms_manual_deposit(client, salon):
    creds = await link(client, salon)
    cli, bid = await deposit_booking(client, salon)
    url = f"{G}/bookings/{bid}/status"
    for _ in range(2):
        r = await client.post(url, json={"status": "confirmed"}, headers=api(creds))
        assert r.status_code == 200 and r.json()["status"] == "confirmed"
    mine = (await client.get("/me/bookings", headers=cli)).json()[0]
    assert mine["status"] == "confirmed" and mine["hold_expires_at"] is None
    r = await client.post(url, json={"status": "pending_deposit"}, headers=api(creds))
    assert r.status_code == 422


# ---------- 5. Pagos ----------
async def _notify(client, salon, fake, pid, bid, amount, state="approved"):
    fake.payments[pid] = {
        "id": int(pid),
        "status": state,
        "external_reference": bid,
        "transaction_amount": amount,
    }
    r = await client.post(
        f"/payments/mp/webhook?data.id={pid}&type=payment&salon_id={salon['salon']['id']}",
        json={},
        headers=sign(pid),
    )
    assert r.status_code == 200


async def _mine(client, cli):
    return (await client.get("/me/bookings", headers=cli)).json()[0]


async def test_deposit_then_rest(client, salon, fake_mp, received):  # noqa: F811
    creds = await link(client, salon)
    await connect_mp(client, salon)
    public = (await client.get(f"/salons/{salon['salon']['slug']}")).json()
    assert public["online_payment"] is True
    cli, bid = await deposit_booking(client, salon)
    pay = f"/me/bookings/{bid}/pay"
    assert (await client.post(pay, json={"kind": "deposit"}, headers=cli)).status_code == 200
    await _notify(client, salon, fake_mp, "1", bid, 4500)
    mine = await _mine(client, cli)
    assert (mine["status"], mine["paid_cents"], mine["due_cents"]) == ("confirmed", 450000, 1050000)
    first = (await client.get(f"{G}/bookings", headers=api(creds))).json()[0]

    assert (await client.post(pay, json={"kind": "deposit"}, headers=cli)).status_code == 409
    assert (await client.post(pay, json={"kind": "total"}, headers=cli)).status_code == 200
    assert [p["items"][0]["unit_price"] for p in fake_mp.preferences] == [4500, 10500]
    assert fake_mp.preferences[1]["items"][0]["title"].startswith("Resto")
    assert fake_mp.preferences[1]["expires"] is True  # el enlace no queda abierto para siempre

    await gestion.deliver_pending()
    sent = len(received["calls"])
    for _ in range(2):  # el aviso repetido no suma ni vuelve a avisar
        await _notify(client, salon, fake_mp, "2", bid, 10500)
    assert await gestion.deliver_pending() == 1
    last = bodies(received)[sent]["booking"]
    assert (last["paid_cents"], last["deposit_paid"]) == (1500000, True)
    assert last["updated_at"] > first["updated_at"]
    assert (await _mine(client, cli))["due_cents"] == 0
    assert (await client.post(pay, json={"kind": "total"}, headers=cli)).status_code == 409

    # Una devolución no baja lo acreditado.
    await _notify(client, salon, fake_mp, "2", bid, 10500, "refunded")
    row = (await client.get(f"{G}/bookings", headers=api(creds))).json()[0]
    assert row["paid_cents"] == 1500000


async def test_pay_total_confirms_and_cancel_asks_refund(client, salon, fake_mp):  # noqa: F811
    creds = await link(client, salon)
    await connect_mp(client, salon)
    cli, bid = await deposit_booking(client, salon)
    await client.post(f"/me/bookings/{bid}/pay", json={"kind": "total"}, headers=cli)
    assert fake_mp.preferences[0]["items"][0]["unit_price"] == 15000
    await _notify(client, salon, fake_mp, "1", bid, 15000)
    mine = await _mine(client, cli)
    assert (mine["status"], mine["due_cents"]) == ("confirmed", 0)
    await client.post(f"/me/bookings/{bid}/cancel", headers=cli)
    row = (await client.get(f"{G}/bookings", headers=api(creds))).json()[0]
    assert (row["status"], row["paid_cents"], row["deposit_paid"]) == ("cancelled", 1500000, False)


async def test_collected_replaces_and_is_silent(client, salon, fake_mp, received):  # noqa: F811
    creds = await link(client, salon)
    await connect_mp(client, salon)
    cli = await register(client, "c@test.com")
    bid = (await book(client, salon, cli)).json()["id"]
    await gestion.deliver_pending()
    before = (await client.get(f"{G}/bookings", headers=api(creds))).json()[0]["updated_at"]
    url = f"{G}/bookings/{bid}/collected"

    async def put(cents, settled=False):
        body = {"collected_cents": cents, "settled": settled}
        r = await client.put(url, json=body, headers=api(creds))
        assert r.status_code == 200, r.text
        return (await _mine(client, cli))["due_cents"]

    assert await put(500000) == 1000000
    assert await put(500000) == 1000000
    assert await put(200000) == 1300000
    assert await put(200000, settled=True) == 0
    r = await client.post(f"/me/bookings/{bid}/pay", json={"kind": "total"}, headers=cli)
    assert r.status_code == 409
    assert await put(200000) == 1300000
    await client.post(f"/me/bookings/{bid}/pay", json={"kind": "total"}, headers=cli)
    assert fake_mp.preferences[-1]["items"][0]["unit_price"] == 13000

    after = (await client.get(f"{G}/bookings", headers=api(creds))).json()[0]["updated_at"]
    assert after == before and await gestion.deliver_pending() == 0
    r = await client.put(url, json={"collected_cents": -1, "settled": False}, headers=api(creds))
    assert r.status_code == 422


async def test_payment_after_salon_charged_is_flagged(client, salon, fake_mp, monkeypatch):  # noqa: F811
    from app.services import notifications

    sent = []

    async def fake(booking_id, excess):
        sent.append(excess)

    monkeypatch.setattr(notifications, "overpaid", fake)
    creds = await link(client, salon)
    await connect_mp(client, salon)
    cli = await register(client, "c@test.com")
    bid = (await book(client, salon, cli)).json()["id"]
    await client.post(f"/me/bookings/{bid}/pay", json={"kind": "total"}, headers=cli)
    await client.put(
        f"{G}/bookings/{bid}/collected",
        json={"collected_cents": 0, "settled": True},
        headers=api(creds),
    )
    await _notify(client, salon, fake_mp, "1", bid, 15000)
    assert sent == [1500000]


async def test_manual_deposit_counts_as_collected(client, salon):
    cli, bid = await deposit_booking(client, salon)
    r = await client.patch(
        f"/owner/salons/{salon['salon']['id']}/bookings/{bid}",
        json={"status": "confirmed"},
        headers=salon["owner"],
    )
    assert r.status_code == 200
    assert (await _mine(client, cli))["due_cents"] == 1050000


# ---------- 6. Abono ----------
async def test_access_until_hides_salon_and_survives_unlink(client, salon):
    creds = await link(client, salon)
    sid, slug = salon["salon"]["id"], salon["salon"]["slug"]
    cli = await register(client, "c@test.com")
    assert (await book(client, salon, cli)).status_code == 201

    async def put(value):
        r = await client.put(f"{G}/subscription", json={"access_until": value}, headers=api(creds))
        assert r.status_code == 200, r.text
        return (await client.get(f"/salons/{slug}")).status_code

    now = datetime.now(UTC)
    assert await put((now + timedelta(days=1)).isoformat()) == 200
    assert await put((now - timedelta(minutes=1)).isoformat()) == 404
    assert (await client.get("/salons")).json() == []
    assert (await book(client, salon, cli, 11)).status_code == 404
    assert (await _mine(client, cli))["status"] == "confirmed"
    assert await put(None) == 200
    for bad in ({}, {"access_until": "2027-02-04T15:00:00"}):
        r = await client.put(f"{G}/subscription", json=bad, headers=api(creds))
        assert r.status_code == 422

    await put((now - timedelta(minutes=1)).isoformat())
    await client.delete(f"/owner/salons/{sid}/gestion", headers=salon["owner"])
    assert (await client.get(f"/salons/{slug}")).status_code == 404
    mine = (await client.get(f"/owner/salons/{sid}", headers=salon["owner"])).json()
    assert mine["access_expired"] is True


@pytest.mark.parametrize("path", ["catalog", "subscription", "blocks"])
async def test_new_routes_need_key(client, salon, path):
    r = await (client.get if path == "blocks" else client.put)(f"{G}/{path}")
    assert r.status_code == 401


async def test_cannot_touch_other_salon_booking(client, salon):
    cli = await register(client, "c@test.com")
    bid = (await book(client, salon, cli)).json()["id"]
    other = await register(client, "otra@test.com", role="owner")
    s = (await client.post("/owner/salons", json={"name": "Otro"}, headers=other)).json()
    creds = await link(client, {"salon": s, "owner": other})
    r = await client.put(
        f"{G}/bookings/{bid}/collected",
        json={"collected_cents": 1, "settled": True},
        headers=api(creds),
    )
    assert r.status_code == 404
    async with SessionLocal() as db:
        assert (await db.scalar(select(Booking))).settled is False
