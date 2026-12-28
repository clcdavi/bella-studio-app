"""Regresiones de la revisión del 27/12/2026."""

import asyncio
import io
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from PIL import Image
from sqlalchemy import select, update

from app import jobs
from app.config import get_settings
from app.db import SessionLocal
from app.models import Booking, MercadoPagoAccount, Payment, PaymentStatus, StaffBlock
from app.routers.payments import apply_payment
from app.services import mercadopago as mp
from app.services import notifications
from app.services.crypto import decrypt, encrypt
from tests.conftest import SF_LAT, SF_LNG, at, next_monday, register


async def _book(client, salon, headers, hour=9, minute=0):
    return await client.post(
        f"/salons/{salon['salon']['slug']}/bookings",
        json={"service_id": salon["service"]["id"], "starts_at": at(next_monday(), hour, minute)},
        headers=headers,
    )


async def _patch_salon(client, salon, **body):
    return await client.patch(
        f"/owner/salons/{salon['salon']['id']}", json=body, headers=salon["owner"]
    )


async def _pay(booking: dict, payment_id=1):
    async with SessionLocal() as db:
        return await apply_payment(
            db,
            booking["salon_id"],
            {"id": payment_id, "status": "approved", "external_reference": booking["id"]},
        )


async def _payment_status() -> PaymentStatus:
    async with SessionLocal() as db:
        return await db.scalar(select(Payment.status))


# ---------- Fotos ----------
async def _upload(client, salon, img: Image.Image, fmt: str, **kw):
    buf = io.BytesIO()
    img.save(buf, fmt, **kw)
    return await client.post(
        f"/owner/salons/{salon['salon']['id']}/uploads",
        files={"file": ("foto", buf.getvalue())},
        headers=salon["owner"],
    )


@pytest.mark.parametrize("side", [6000, 14000])
async def test_huge_resolution_rejected(client, salon, side):
    # Pocos KB en disco, cientos de MB en memoria.
    r = await _upload(client, salon, Image.new("1", (side, side)), "PNG")
    assert r.status_code == 422
    assert "resolución" in r.json()["detail"]


async def test_corrupt_image_rejected(client, salon):
    buf = io.BytesIO()
    Image.effect_noise((400, 400), 50).save(buf, "PNG")
    r = await client.post(
        f"/owner/salons/{salon['salon']['id']}/uploads",
        files={"file": ("foto.png", buf.getvalue()[:5000])},
        headers=salon["owner"],
    )
    assert r.status_code == 422


async def test_orientation_applied_and_exif_removed(client, salon, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "media_dir", str(tmp_path))
    exif = Image.Exif()
    exif[0x0112] = 6  # girada 90°
    r = await _upload(client, salon, Image.new("RGB", (4000, 2000), "red"), "JPEG", exif=exif)
    assert r.status_code == 201, r.text
    saved = Image.open(next((tmp_path / salon["salon"]["id"]).iterdir()))
    assert saved.size == (800, 1600)
    assert not saved.getexif()


# ---------- Límites ----------
async def test_login_rate_limited_per_device(client):
    await register(client, "c@test.com")

    async def login(password, ip):
        return await client.post(
            "/auth/login",
            json={"email": "c@test.com", "password": password},
            headers={"CF-Connecting-IP": ip, "X-Forwarded-For": "9.9.9.9"},
        )

    codes = [(await login("incorrecta", "1.1.1.1")).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]
    blocked = await login("secreto123", "1.1.1.1")
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0
    # La dueña de la cuenta entra igual desde su dispositivo.
    assert (await login("secreto123", "2.2.2.2")).status_code == 200


async def test_successful_login_resets_counter(client):
    await register(client, "c@test.com")
    for _ in range(3):
        for pwd, code in [("incorrecta", 401)] * 5 + [("secreto123", 200)]:
            r = await client.post("/auth/login", json={"email": "c@test.com", "password": pwd})
            assert r.status_code == code


async def test_register_rate_limited(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "registrations_per_ip", 1)
    await register(client, "a@test.com")
    r = await client.post(
        "/auth/register",
        json={"email": "b@test.com", "password": "secreto123", "full_name": "Otra"},
    )
    assert r.status_code == 429


async def test_client_booking_caps(client, salon, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_active_bookings", 2)
    cli = await register(client, "c@test.com")
    results = await asyncio.gather(*(_book(client, salon, cli, h) for h in (9, 10, 11, 12)))
    assert sorted(r.status_code for r in results) == [201, 201, 409, 409]
    # La dueña carga turnos de sus clientas sin tope.
    monkeypatch.setattr(get_settings(), "max_active_bookings", 0)
    codes = [(await _book(client, salon, salon["owner"], h)).status_code for h in (9, 10, 11, 12)]
    assert codes.count(201) == 2


async def test_pending_deposit_cap(client, salon, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_pending_deposits", 1)
    await _patch_salon(client, salon, default_deposit_percent=30)
    cli = await register(client, "c@test.com")
    assert (await _book(client, salon, cli, 9)).status_code == 201
    r = await _book(client, salon, cli, 10)
    assert r.status_code == 409 and "señas pendientes" in r.json()["detail"]


# ---------- Señas ----------
async def test_manual_deposit_gets_a_day(client, salon):
    await _patch_salon(client, salon, default_deposit_percent=30)
    cli = await register(client, "c@test.com")
    b = (await _book(client, salon, cli)).json()
    left = datetime.fromisoformat(b["hold_expires_at"]) - datetime.now(UTC)
    assert timedelta(hours=23) < left <= timedelta(hours=24)
    assert b["deposit_online"] is False
    assert (await client.get("/me/bookings", headers=cli)).json()[0]["deposit_online"] is False


async def test_online_deposit_keeps_short_hold(client, salon, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "mp_client_id", "x")
    monkeypatch.setattr(s, "mp_client_secret", "y")
    await _link_mp(salon, days=100)
    await _patch_salon(client, salon, default_deposit_percent=30)
    cli = await register(client, "c@test.com")
    b = (await _book(client, salon, cli)).json()
    left = datetime.fromisoformat(b["hold_expires_at"]) - datetime.now(UTC)
    assert left <= timedelta(minutes=30)
    assert b["deposit_online"] is True


@pytest.mark.parametrize("by", ["client", "owner"])
async def test_cancel_paid_booking_flags_refund(client, salon, monkeypatch, by):
    sent = []

    async def fake_refund(booking_id):
        sent.append(str(booking_id))

    monkeypatch.setattr(notifications, "refund_needed", fake_refund)
    await _patch_salon(client, salon, default_deposit_percent=30)
    cli = await register(client, "c@test.com")
    b = (await _book(client, salon, cli)).json()
    assert (await _pay(b)).kind == "confirmed"
    if by == "client":
        r = await client.post(f"/me/bookings/{b['id']}/cancel", headers=cli)
        assert sent == [b["id"]]
    else:
        r = await client.patch(
            f"/owner/salons/{b['salon_id']}/bookings/{b['id']}",
            json={"status": "cancelled"},
            headers=salon["owner"],
        )
    assert r.status_code == 200, r.text
    mine = (await client.get("/me/bookings", headers=cli)).json()[0]
    assert (mine["status"], mine["payment_status"]) == ("cancelled", "refund_needed")
    # Mercado Pago reintenta el aviso: ni reactiva el turno ni avisa de nuevo.
    assert await _pay(b) is None
    assert await _payment_status() == PaymentStatus.refund_needed


async def _expired_booking(client, salon):
    await _patch_salon(client, salon, default_deposit_percent=30)
    cli = await register(client, "c@test.com")
    b = (await _book(client, salon, cli)).json()
    async with SessionLocal() as db:
        await db.execute(
            update(Booking).values(hold_expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await db.commit()
    return cli, b


async def test_late_payment_respects_gestion_block(client, salon):
    cli, b = await _expired_booking(client, salon)
    await jobs.release_expired_holds()
    async with SessionLocal() as db:
        db.add(
            StaffBlock(
                salon_id=b["salon_id"],
                staff_id=b["staff_id"],
                external_id="g1",
                starts_at=datetime.fromisoformat(b["starts_at"]),
                ends_at=datetime.fromisoformat(b["ends_at"]),
            )
        )
        await db.commit()
    assert (await _pay(b)).kind == "refund"
    mine = (await client.get("/me/bookings", headers=cli)).json()[0]
    assert (mine["status"], mine["payment_status"]) == ("cancelled", "refund_needed")


async def test_late_payment_does_not_revive_client_cancellation(client, salon):
    cli, b = await _expired_booking(client, salon)
    # Cancela ella misma, antes de que el sistema libere la reserva vencida.
    assert (await client.post(f"/me/bookings/{b['id']}/cancel", headers=cli)).status_code == 200
    assert (await _pay(b)).kind == "refund"


# ---------- Token de Mercado Pago ----------
async def _link_mp(salon, days):
    async with SessionLocal() as db:
        db.add(
            MercadoPagoAccount(
                salon_id=salon["salon"]["id"],
                mp_user_id="1",
                access_token_enc=encrypt("viejo"),
                refresh_token_enc=encrypt("R1"),
                expires_at=datetime.now(UTC) + timedelta(days=days),
            )
        )
        await db.commit()


@pytest.fixture
def fake_token_api(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "mp_client_id", "x")
    monkeypatch.setattr(s, "mp_client_secret", "y")
    state = {"refreshes": 0, "refresh_ok": True, "auth": []}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            state["refreshes"] += 1
            if not state["refresh_ok"]:
                raise httpx.ConnectTimeout("sin respuesta")
            data = {"access_token": "nuevo", "refresh_token": "R2", "expires_in": 15552000}
            return httpx.Response(200, json=data)
        state["auth"].append(request.headers["authorization"])
        return httpx.Response(500)

    monkeypatch.setattr(mp, "transport", httpx.MockTransport(handler))
    return state


async def test_refreshed_token_survives_later_failure(client, salon, fake_token_api):
    await _link_mp(salon, days=1)
    await _patch_salon(client, salon, default_deposit_percent=30)
    cli = await register(client, "c@test.com")
    b = (await _book(client, salon, cli)).json()
    results = await asyncio.gather(
        *(client.post(f"/me/bookings/{b['id']}/deposit", headers=cli) for _ in range(3))
    )
    assert {r.status_code for r in results} == {502}
    assert fake_token_api["refreshes"] == 1
    async with SessionLocal() as db:
        acc = await db.scalar(select(MercadoPagoAccount))
        assert decrypt(acc.refresh_token_enc) == "R2"


@pytest.mark.parametrize(("days", "auth"), [(1, ["Bearer viejo"]), (-1, [])])
async def test_failed_refresh_uses_current_token_while_valid(
    client, salon, fake_token_api, days, auth
):
    fake_token_api["refresh_ok"] = False
    await _link_mp(salon, days=days)
    await _patch_salon(client, salon, default_deposit_percent=30)
    cli = await register(client, "c@test.com")
    b = (await _book(client, salon, cli)).json()
    r = await client.post(f"/me/bookings/{b['id']}/deposit", headers=cli)
    assert r.status_code == 502
    assert fake_token_api["auth"] == auth


# ---------- Promos ----------
async def test_promo_discount_is_charged(client, salon):
    sid, slug = salon["salon"]["id"], salon["salon"]["slug"]
    await _patch_salon(client, salon, default_deposit_percent=30)
    today = date.today()
    for promo in [
        {"title": "General", "discount_percent": 10},
        {"title": "Semi", "discount_percent": 20, "service_id": salon["service"]["id"]},
        {"title": "Vencida", "discount_percent": 90, "ends_on": str(today - timedelta(days=5))},
        {"title": "Apagada", "discount_percent": 80, "is_active": False},
        {"title": "Solo aviso", "discount_percent": 70, "auto_apply": False},
        {"title": "Domingos", "discount_percent": 60, "weekdays": [6]},
    ]:
        r = await client.post(f"/owner/salons/{sid}/promotions", json=promo, headers=salon["owner"])
        assert r.status_code == 201
    svc = (await client.get(f"/salons/{slug}")).json()["services"][0]
    assert (svc["price_cents"], svc["list_price_cents"]) == (1200000, 1500000)
    cli = await register(client, "c@test.com")
    b = (await _book(client, salon, cli)).json()
    assert (b["price_cents"], b["deposit_cents"]) == (1200000, 360000)
    assert svc["deposit_cents"] == b["deposit_cents"]


async def test_weekday_promo_depends_on_booking_day(client, salon):
    sid, slug, svc = salon["salon"]["id"], salon["salon"]["slug"], salon["service"]["id"]
    promos = f"/owner/salons/{sid}/promotions"
    body = {"title": "Lunes", "discount_percent": 50, "weekdays": [0, 0]}
    promo = (await client.post(promos, json=body, headers=salon["owner"])).json()
    assert promo["weekdays"] == [0] and promo["auto_apply"] is True
    # La lista no promete un precio que depende del día.
    listed = (await client.get(f"/salons/{slug}")).json()["services"][0]
    assert (listed["price_cents"], listed["list_price_cents"]) == (1500000, None)
    days = (
        await client.get(
            f"/salons/{slug}/services/{svc}/availability",
            params={"from": str(next_monday()), "days": 2},
        )
    ).json()
    assert [(d["price_cents"], d["list_price_cents"]) for d in days] == [
        (750000, 1500000),
        (1500000, None),
    ]
    cli = await register(client, "c@test.com")
    assert (await _book(client, salon, cli)).json()["price_cents"] == 750000
    # La dueña la edita y cambia en el acto.
    body = {**body, "weekdays": [1]}
    r = await client.put(f"{promos}/{promo['id']}", json=body, headers=salon["owner"])
    assert r.status_code == 200
    assert (await _book(client, salon, cli, 10)).json()["price_cents"] == 1500000
    r = await client.post(promos, json={**body, "weekdays": [7]}, headers=salon["owner"])
    assert r.status_code == 422


async def test_promo_dates_use_booking_day(client, salon):
    day = next_monday()
    r = await client.post(
        f"/owner/salons/{salon['salon']['id']}/promotions",
        json={"title": "Ese lunes", "discount_percent": 10, "starts_on": str(day)},
        headers=salon["owner"],
    )
    assert r.status_code == 201
    cli = await register(client, "c@test.com")
    assert (await _book(client, salon, cli)).json()["price_cents"] == 1350000


# ---------- Privacidad ----------
async def test_hidden_address_only_gives_approximate_distance(client, salon):
    params = {"lat": SF_LAT, "lng": SF_LNG}
    assert (await client.get("/salons", params=params)).json()[0]["distance_km"] == 0
    await client.put(
        f"/owner/salons/{salon['salon']['id']}/visibility",
        json={"address": False},
        headers=salon["owner"],
    )
    found = (await client.get("/salons", params=params)).json()[0]
    assert found["latitude"] is None
    assert 0.1 < found["distance_km"] < 1
    # El radio tampoco sirve para deducirla.
    r = await client.get("/salons", params={**params, "radius_km": 0.05})
    assert r.json() == []


# ---------- Validación ----------
@pytest.mark.parametrize(
    "body",
    [
        {"name": None},
        {"is_published": None},
        {"cancellation_hours": None},
        {"phone": "1" * 60},
        {"description": "a\x00"},
    ],
)
async def test_invalid_salon_data_is_422(client, salon, body):
    assert (await _patch_salon(client, salon, **body)).status_code == 422


async def test_other_invalid_data_is_422(client, salon):
    sid, svc = salon["salon"]["id"], salon["service"]["id"]
    url = f"/owner/salons/{sid}/services/{svc}"
    for body in ({"name": None}, {"price_cents": 3_000_000_000}, {"position": 99_999}):
        assert (await client.patch(url, json=body, headers=salon["owner"])).status_code == 422
    assert (await client.get("/salons", params={"q": "a\x00"})).status_code == 422
    base = f"/salons/{salon['salon']['slug']}/services/{svc}"
    r = await client.get(f"{base}/availability", params={"from": "9999-12-31"})
    assert r.status_code == 422
    r = await client.get(f"{base}/slots", params={"date": "9999-12-31"})
    assert r.status_code == 422
