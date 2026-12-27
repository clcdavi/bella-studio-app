"""Recuperar contraseña y eliminar cuenta."""

import asyncio
import json
import re
import smtplib
from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from sqlalchemy import func, select, update

from app.config import get_settings
from app.db import SessionLocal
from app.models import (
    Booking,
    BookingStatus,
    GestionIntegration,
    LoyaltyVisit,
    MercadoPagoAccount,
    PasswordReset,
    Payment,
    PaymentStatus,
    Promotion,
    PushToken,
    Salon,
    Staff,
    User,
)
from app.services import accounts, gestion
from app.services import email as mailer
from app.services.crypto import encrypt
from app.services.media import media_root
from tests.conftest import at, next_monday, register
from tests.test_gestion import link

PASSWORD = "secreto123"


@pytest.fixture
def outbox(monkeypatch):
    """SMTP activado con un buzón de prueba."""
    sent = []
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "smtp.test")
    monkeypatch.setattr(s, "mail_from", "Bella Studio App <no-responder@test.com>")
    monkeypatch.setattr(mailer, "_send", sent.append)
    return sent


async def forgot(client, email="c@test.com", ip="1.1.1.1"):
    return await client.post(
        "/auth/password/forgot", json={"email": email}, headers={"CF-Connecting-IP": ip}
    )


async def reset(client, code, email="c@test.com", password="nueva-clave-1"):
    return await client.post(
        "/auth/password/reset", json={"email": email, "code": code, "password": password}
    )


async def login(client, email="c@test.com", password=PASSWORD):
    return await client.post("/auth/login", json={"email": email, "password": password})


async def delete_me(client, headers, password=PASSWORD):
    return await client.request("DELETE", "/auth/me", json={"password": password}, headers=headers)


def code_in(msg) -> str:
    return re.search(r"\b\d{6}\b", msg.get_content()).group()


def wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


async def book(client, salon, headers, hour=9):
    r = await client.post(
        f"/salons/{salon['salon']['slug']}/bookings",
        json={
            "service_id": salon["service"]["id"],
            "starts_at": at(next_monday(), hour),
            "client_notes": "Soy alérgica al acetona",
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


async def scalar(stmt):
    async with SessionLocal() as db:
        return await db.scalar(stmt)


# ---------- Recuperar contraseña ----------
async def test_reset_password_flow(client, outbox):
    old = await register(client, "c@test.com")
    assert (await forgot(client, "C@Test.com")).status_code == 202
    assert outbox[0]["To"] == "c@test.com"
    assert "no-responder@test.com" in outbox[0]["From"]

    r = await reset(client, code_in(outbox[0]))
    assert r.status_code == 200
    new = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert (await client.get("/auth/me", headers=new)).status_code == 200
    # Las sesiones anteriores se cierran.
    assert (await client.get("/auth/me", headers=old)).status_code == 401
    assert (await login(client)).status_code == 401
    assert (await login(client, password="nueva-clave-1")).status_code == 200
    # Un solo uso.
    assert (await reset(client, code_in(outbox[0]))).status_code == 400


async def test_forgot_does_not_reveal_accounts(client, outbox):
    await register(client, "c@test.com")
    known, unknown = await forgot(client), await forgot(client, "nadie@test.com")
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert len(outbox) == 1
    bad_known = await reset(client, wrong(code_in(outbox[0])))
    bad_unknown = await reset(client, "123456", "nadie@test.com")
    assert (bad_known.status_code, bad_known.json()) == (400, bad_unknown.json())


async def test_code_stored_hashed(client, outbox):
    await register(client, "c@test.com")
    await forgot(client)
    stored = await scalar(select(PasswordReset.code_hash))
    assert len(stored) == 64 and code_in(outbox[0]) not in stored


async def test_code_blocked_after_failed_attempts(client, outbox):
    await register(client, "c@test.com")
    await forgot(client)
    code = code_in(outbox[0])
    # Simultáneos: tampoco así se pasa del tope.
    await asyncio.gather(*(reset(client, wrong(code)) for _ in range(8)))
    assert await scalar(select(PasswordReset.attempts)) == 5
    assert (await reset(client, code)).status_code == 400
    # Con un código nuevo se puede seguir.
    await forgot(client)
    assert (await reset(client, code_in(outbox[1]))).status_code == 200


async def test_code_used_twice_at_once(client, outbox):
    await register(client, "c@test.com")
    await forgot(client)
    code = code_in(outbox[0])
    results = await asyncio.gather(*(reset(client, code) for _ in range(3)))
    assert sorted(r.status_code for r in results) == [200, 400, 400]


async def test_expired_code(client, outbox):
    await register(client, "c@test.com")
    await forgot(client)
    async with SessionLocal() as db:
        await db.execute(update(PasswordReset).values(expires_at=datetime.now(UTC)))
        await db.commit()
    assert (await reset(client, code_in(outbox[0]))).status_code == 400


async def test_forgot_limited(client, outbox):
    await register(client, "c@test.com")
    codes = [(await forgot(client)).status_code for _ in range(4)]
    assert codes == [202, 202, 202, 429]
    assert (await forgot(client, ip="2.2.2.2")).status_code == 202  # otro dispositivo


async def test_forgot_without_mail_configured(client):
    r = await forgot(client)
    assert r.status_code == 503
    assert "emails" in r.json()["detail"]


async def test_mail_failure_is_silent_and_logged(client, outbox, monkeypatch):
    def fail(msg):
        raise smtplib.SMTPRecipientsRefused({"c@test.com": (550, b"no")})

    logged = []
    monkeypatch.setattr(mailer, "_send", fail)
    monkeypatch.setattr(accounts.log, "error", lambda msg, *args: logged.append(msg % args))
    await register(client, "c@test.com")
    assert (await forgot(client)).status_code == 202
    assert "SMTPRecipientsRefused" in logged[0]
    assert "c@test.com" not in logged[0]


async def test_tokens_issued_before_versioning_still_work(client):
    await register(client, "c@test.com")
    s = get_settings()
    uid = await scalar(select(User.id))
    exp = datetime.now(UTC) + timedelta(hours=1)
    token = jwt.encode({"sub": str(uid), "exp": exp}, s.jwt_secret, algorithm=s.jwt_algorithm)
    r = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200


# ---------- Eliminar cuenta: clienta ----------
async def test_delete_needs_password(client):
    cli = await register(client, "c@test.com")
    # 403 y no 401: la app no debe cerrar la sesión por un error de tipeo.
    assert (await delete_me(client, cli, "otra-clave")).status_code == 403
    assert (await client.get("/auth/me", headers=cli)).status_code == 200


async def test_delete_client_account(client, salon):
    cli = await register(client, "c@test.com")
    booking = await book(client, salon, cli)
    await client.post("/auth/push-tokens", json={"token": "ExponentPushToken[abc]"}, headers=cli)
    async with SessionLocal() as db:
        uid = await db.scalar(select(Booking.client_id))
        await db.execute(update(User).where(User.id == uid).values(phone="11 5555-5555"))
        db.add(LoyaltyVisit(salon_id=salon["salon"]["id"], client_id=uid, number=1))
        await db.commit()

    assert (await delete_me(client, cli)).status_code == 204

    assert (await client.get("/auth/me", headers=cli)).status_code == 401
    assert (await login(client)).status_code == 401
    async with SessionLocal() as db:
        user = await db.get(User, uid)
        assert (user.full_name, user.phone, user.is_active) == ("Cuenta eliminada", None, False)
        assert "c@test.com" not in user.email
        assert user.deleted_at is not None
        b = await db.get(Booking, booking["id"])
        assert (b.status, b.client_notes) == (BookingStatus.cancelled, None)
        for model in (PushToken, LoyaltyVisit):
            assert await db.scalar(select(func.count()).select_from(model)) == 0
    # El horario queda libre y el email se puede volver a usar.
    again = await register(client, "c@test.com")
    await book(client, salon, again)
    assert (await client.get("/me/bookings", headers=again)).json()[0]["id"] != booking["id"]


@pytest.mark.parametrize(
    ("hours", "expected"), [(24, PaymentStatus.refund_needed), (168, PaymentStatus.approved)]
)
async def test_delete_refunds_only_in_time(client, salon, hours, expected):
    cli = await register(client, "c@test.com")
    booking = await book(client, salon, cli)
    async with SessionLocal() as db:
        await db.execute(update(Salon).values(cancellation_hours=hours))
        # El turno queda a 48 h: dentro del plazo de 24 h y fuera del de 168 h.
        start = datetime.now(UTC) + timedelta(hours=48)
        await db.execute(
            update(Booking).values(starts_at=start, ends_at=start + timedelta(hours=1))
        )
        db.add(Payment(booking_id=booking["id"], amount_cents=100, status=PaymentStatus.approved))
        await db.commit()
    assert (await delete_me(client, cli)).status_code == 204
    assert await scalar(select(Payment.status)) == expected
    assert await scalar(select(Booking.status)) == BookingStatus.cancelled


async def test_delete_while_booking(client, salon):
    """Reservar y eliminar a la vez: nunca queda un turno activo de una cuenta eliminada."""
    cli = await register(client, "c@test.com")
    body = {"service_id": salon["service"]["id"], "starts_at": at(next_monday(), 9)}
    url = f"/salons/{salon['salon']['slug']}/bookings"
    await asyncio.gather(
        delete_me(client, cli), *(client.post(url, json=body, headers=cli) for _ in range(4))
    )
    active = select(func.count()).where(Booking.status != BookingStatus.cancelled)
    assert await scalar(active) == 0


# ---------- Eliminar cuenta: salón ----------
async def test_owner_blocked_by_upcoming_bookings(client, salon):
    cli = await register(client, "c@test.com")
    booking = await book(client, salon, cli)
    r = await delete_me(client, salon["owner"])
    assert r.status_code == 409
    assert "1 turno por atender" in r.json()["detail"]
    slug = salon["salon"]["slug"]
    assert (await client.get(f"/salons/{slug}")).status_code == 200  # nada cambió

    await client.post(f"/me/bookings/{booking['id']}/cancel", headers=cli)
    assert (await delete_me(client, salon["owner"])).status_code == 204


async def test_delete_owner_closes_salon(client, salon):
    cli = await register(client, "c@test.com")
    booking = await book(client, salon, cli)
    sid = salon["salon"]["id"]
    folder = media_root() / sid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "foto.jpg").write_bytes(b"x")
    r = await client.post(
        f"/owner/salons/{sid}/promotions", json={"title": "Promo"}, headers=salon["owner"]
    )
    assert r.status_code == 201, r.text
    async with SessionLocal() as db:
        past = datetime.now(UTC) - timedelta(days=2)
        await db.execute(
            update(Booking).values(
                starts_at=past,
                ends_at=past + timedelta(hours=1),
                status=BookingStatus.completed,
            )
        )
        db.add(MercadoPagoAccount(salon_id=sid, mp_user_id="1", access_token_enc=encrypt("t")))
        await db.commit()

    assert (await delete_me(client, salon["owner"])).status_code == 204

    assert (await client.get(f"/salons/{salon['salon']['slug']}")).status_code == 404
    assert not folder.exists()
    async with SessionLocal() as db:
        s = await db.get(Salon, sid)
        assert (s.is_published, s.phone, s.address, s.latitude) == (False, None, None, None)
        assert (await db.scalar(select(Staff.name))) == "Profesional"
        for model in (Promotion, MercadoPagoAccount, GestionIntegration):
            assert await db.scalar(select(func.count()).select_from(model)) == 0
    # La clienta conserva su historial.
    mine = (await client.get("/me/bookings", params={"upcoming": False}, headers=cli)).json()
    assert [b["id"] for b in mine] == [booking["id"]]


async def test_owner_delete_while_client_books(client, salon):
    cli = await register(client, "c@test.com")
    body = {"service_id": salon["service"]["id"], "starts_at": at(next_monday(), 9)}
    url = f"/salons/{salon['salon']['slug']}/bookings"
    deleted, booked = await asyncio.gather(
        delete_me(client, salon["owner"]), client.post(url, json=body, headers=cli)
    )
    # Gana uno de los dos, nunca ambos.
    assert (deleted.status_code, booked.status_code) in {(204, 404), (409, 201)}


async def test_delete_notifies_gestion_without_personal_data(client, salon, monkeypatch):
    received = []

    def handler(request: httpx.Request) -> httpx.Response:
        received.append(json.loads(request.content))
        return httpx.Response(200)

    monkeypatch.setattr(gestion, "transport", httpx.MockTransport(handler))
    await link(client, salon)
    cli = await register(client, "c@test.com")
    await book(client, salon, cli)
    await gestion.deliver_pending()
    received.clear()
    assert (await delete_me(client, cli)).status_code == 204
    await gestion.deliver_pending()
    [event] = received
    assert event["booking"]["status"] == "cancelled"
    assert event["booking"]["client"] == {"name": "Cuenta eliminada", "phone": None}
    assert event["booking"]["client_notes"] is None
