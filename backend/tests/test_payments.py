import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update

from app.config import get_settings
from app.db import SessionLocal
from app.models import Booking, MercadoPagoAccount, Payment
from app.services import mercadopago as mp
from tests.conftest import at, next_monday, register


class FakeMP:
    """Simula la API de Mercado Pago."""

    def __init__(self):
        self.payments: dict[str, dict] = {}
        self.preferences: list[dict] = []
        self.token_requests: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            form = dict(httpx.QueryParams(request.content.decode()))
            self.token_requests.append(form)
            if form.get("code") == "malo":
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(
                200,
                json={
                    "access_token": "APP_USR-seller",
                    "refresh_token": "TG-refresh",
                    "user_id": 123456,
                    "public_key": "APP_USR-pk",
                    "live_mode": True,
                    "expires_in": 15552000,
                },
            )
        if request.url.path == "/checkout/preferences":
            assert request.headers["authorization"] == "Bearer APP_USR-seller"
            body = json.loads(request.content)
            self.preferences.append(body)
            return httpx.Response(
                201, json={"id": "pref-1", "init_point": "https://mp.test/checkout/pref-1"}
            )
        if request.url.path.startswith("/v1/payments/"):
            pid = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json=self.payments[pid])
        return httpx.Response(404)


@pytest.fixture
def fake_mp(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "mp_client_id", "app-id")
    monkeypatch.setattr(s, "mp_client_secret", "app-secret")
    monkeypatch.setattr(s, "mp_webhook_secret", "whsec")
    monkeypatch.setattr(s, "mp_marketplace_fee_percent", 10.0)
    fake = FakeMP()
    monkeypatch.setattr(mp, "transport", httpx.MockTransport(fake.handler))
    return fake


def sign(data_id: str, request_id: str = "req-1", ts: str = "1700000000") -> dict:
    manifest = f"id:{data_id};request-id:{request_id};ts:{ts};"
    v1 = hmac.new(b"whsec", manifest.encode(), hashlib.sha256).hexdigest()
    return {"x-signature": f"ts={ts},v1={v1}", "x-request-id": request_id}


async def connect(client, salon):
    sid = salon["salon"]["id"]
    r = await client.post(f"/owner/salons/{sid}/mercadopago/connect", headers=salon["owner"])
    assert r.status_code == 200
    url = httpx.URL(r.json()["authorization_url"])
    assert url.params["client_id"] == "app-id"
    r = await client.get(
        "/payments/mp/oauth/callback", params={"code": "ok", "state": url.params["state"]}
    )
    assert "vinculado" in r.text
    return sid


async def deposit_booking(client, salon, email="c@test.com"):
    sid = salon["salon"]["id"]
    await client.patch(
        f"/owner/salons/{sid}", json={"default_deposit_percent": 30}, headers=salon["owner"]
    )
    cli = await register(client, email)
    r = await client.post(
        f"/salons/{salon['salon']['slug']}/bookings",
        json={"service_id": salon["service"]["id"], "starts_at": at(next_monday(), 9)},
        headers=cli,
    )
    assert r.json()["status"] == "pending_deposit"
    return cli, r.json()["id"]


async def test_oauth_connect_stores_encrypted_token(client, salon, fake_mp):
    sid = await connect(client, salon)
    status_ = (await client.get(f"/owner/salons/{sid}/mercadopago", headers=salon["owner"])).json()
    assert status_["connected"] is True and status_["mp_user_id"] == "123456"
    async with SessionLocal() as s:
        acc = await s.scalar(select(MercadoPagoAccount))
        assert "APP_USR-seller" not in acc.access_token_enc
    assert fake_mp.token_requests[0]["grant_type"] == "authorization_code"


async def test_oauth_bad_state_rejected(client, salon, fake_mp):
    r = await client.get("/payments/mp/oauth/callback", params={"code": "ok", "state": "x"})
    assert "No se pudo vincular" in r.text


async def test_pay_deposit_and_webhook_confirms(client, salon, fake_mp):
    await connect(client, salon)
    cli, bid = await deposit_booking(client, salon)
    r = await client.post(f"/me/bookings/{bid}/deposit", headers=cli)
    assert r.status_code == 200, r.text
    assert r.json()["checkout_url"] == "https://mp.test/checkout/pref-1"
    pref = fake_mp.preferences[0]
    assert pref["external_reference"] == bid
    assert pref["items"][0]["unit_price"] == 4500
    assert pref["items"][0]["currency_id"] == "ARS"
    assert pref["marketplace_fee"] == 450
    assert "salon_id=" in pref["notification_url"]

    fake_mp.payments["999"] = {"id": 999, "status": "approved", "external_reference": bid}
    r = await client.post(
        f"/payments/mp/webhook?data.id=999&type=payment&salon_id={salon['salon']['id']}",
        json={"type": "payment", "data": {"id": "999"}},
        headers=sign("999"),
    )
    assert r.status_code == 200
    mine = (await client.get("/me/bookings", headers=cli)).json()
    assert mine[0]["status"] == "confirmed"
    assert mine[0]["payment_status"] == "approved"

    # Webhook repetido: idempotente
    r = await client.post(
        f"/payments/mp/webhook?data.id=999&type=payment&salon_id={salon['salon']['id']}",
        json={},
        headers=sign("999"),
    )
    assert r.status_code == 200
    async with SessionLocal() as s:
        assert len((await s.scalars(select(Payment))).all()) == 1


async def test_webhook_bad_signature(client, salon, fake_mp):
    r = await client.post(
        f"/payments/mp/webhook?data.id=1&type=payment&salon_id={salon['salon']['id']}",
        json={},
        headers={"x-signature": "ts=1,v1=deadbeef", "x-request-id": "r"},
    )
    assert r.status_code == 401


async def test_late_payment_reactivates_if_free(client, salon, fake_mp):
    await connect(client, salon)
    cli, bid = await deposit_booking(client, salon)
    await client.post(f"/me/bookings/{bid}/deposit", headers=cli)
    # Vence la reserva y el sistema la libera
    async with SessionLocal() as s:
        await s.execute(
            update(Booking).values(hold_expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await s.commit()
    other = await register(client, "otra@test.com")
    await client.get(
        f"/salons/{salon['salon']['slug']}/services/{salon['service']['id']}/slots",
        params={"date": next_monday().isoformat()},
        headers=other,
    )
    # Otro cliente dispara la liberación al reservar otro horario
    await client.post(
        f"/salons/{salon['salon']['slug']}/bookings",
        json={"service_id": salon["service"]["id"], "starts_at": at(next_monday(), 11)},
        headers=other,
    )
    fake_mp.payments["5"] = {"id": 5, "status": "approved", "external_reference": bid}
    await client.post(
        f"/payments/mp/webhook?data.id=5&type=payment&salon_id={salon['salon']['id']}",
        json={},
        headers=sign("5"),
    )
    mine = (await client.get("/me/bookings", headers=cli)).json()
    assert mine[0]["status"] == "confirmed"


async def test_late_payment_slot_taken_needs_refund(client, salon, fake_mp):
    await connect(client, salon)
    cli, bid = await deposit_booking(client, salon)
    async with SessionLocal() as s:
        await s.execute(
            update(Booking).values(hold_expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await s.commit()
    # Otro cliente toma el mismo horario (libera la reserva vencida)
    other = await register(client, "otra@test.com")
    r = await client.post(
        f"/salons/{salon['salon']['slug']}/bookings",
        json={"service_id": salon["service"]["id"], "starts_at": at(next_monday(), 9)},
        headers=other,
    )
    assert r.status_code == 201
    fake_mp.payments["7"] = {"id": 7, "status": "approved", "external_reference": bid}
    await client.post(
        f"/payments/mp/webhook?data.id=7&type=payment&salon_id={salon['salon']['id']}",
        json={},
        headers=sign("7"),
    )
    mine = (await client.get("/me/bookings", params={"upcoming": True}, headers=cli)).json()
    assert mine[0]["status"] == "cancelled"
    assert mine[0]["payment_status"] == "refund_needed"


async def test_deposit_requires_connected_salon(client, salon, fake_mp):
    cli, bid = await deposit_booking(client, salon)
    r = await client.post(f"/me/bookings/{bid}/deposit", headers=cli)
    assert r.status_code == 409
    assert "WhatsApp" in r.json()["detail"]


async def test_deposit_disabled_without_credentials(client, salon):
    cli, bid = await deposit_booking(client, salon)
    r = await client.post(f"/me/bookings/{bid}/deposit", headers=cli)
    assert r.status_code == 503


def test_signature_matches_sdk_manifest():
    headers = sign("abc")
    assert mp.valid_signature(headers["x-signature"], "req-1", "abc", "whsec")
    assert not mp.valid_signature(headers["x-signature"], "req-2", "abc", "whsec")
