"""Suscripción mensual del salón: prueba, alta, cobro, vencimiento y baja."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update

from app import jobs
from app.config import get_settings
from app.db import SessionLocal
from app.models import SalonSubscription
from app.services import mercadopago as mp
from app.services import notifications, subscriptions
from tests.conftest import at, next_monday, register
from tests.test_payments import sign


class FakeSubs:
    def __init__(self):
        self.subs: dict[str, dict] = {}
        self.down = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer APP_USR-plataforma"
        if self.down:
            return httpx.Response(500)
        path = request.url.path
        if path.startswith("/authorized_payments/"):
            return httpx.Response(200, json={"id": 9, "preapproval_id": path.rsplit("/", 1)[-1]})
        if request.method == "POST":
            sub = json.loads(request.content)
            sub["id"] = f"pre{len(self.subs) + 1}"
            self.subs[sub["id"]] = sub
            return httpx.Response(201, json=sub | {"init_point": f"https://mp.test/{sub['id']}"})
        sub = self.subs[path.rsplit("/", 1)[-1]]
        if request.method == "PUT":
            word = json.loads(request.content)["status"]
            if word != "cancelled" or sub["status"] == "cancelled":
                return httpx.Response(400)
            sub["status"] = word
        return httpx.Response(200, json=sub)

    def pay(self, sub_id: str, when: datetime) -> None:
        self.subs[sub_id] |= {
            "status": "authorized",
            "summarized": {"last_charged_date": when.isoformat(timespec="milliseconds")},
        }


@pytest.fixture
def fake(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "subscription_price_cents", 1500000)
    monkeypatch.setattr(s, "mp_platform_access_token", "APP_USR-plataforma")
    monkeypatch.setattr(s, "mp_webhook_secret", "whsec")
    fake = FakeSubs()
    monkeypatch.setattr(mp, "transport", httpx.MockTransport(fake.handler))
    return fake


def url(salon) -> str:
    return f"/owner/salons/{salon['salon']['id']}/subscription"


async def start_trial(client, salon) -> dict:
    await jobs.subscriptions_tick()
    return (await client.get(url(salon), headers=salon["owner"])).json()


async def subscribe(client, salon):
    return await client.post(
        url(salon), json={"payer_email": "duena@mp.com"}, headers=salon["owner"]
    )


async def webhook(client, kind: str, data_id: str):
    return await client.post(
        "/payments/mp/webhook",
        params={"data.id": data_id, "type": kind},
        json={"type": kind, "data": {"id": data_id}},
        headers=sign(data_id),
    )


async def expire_trial() -> None:
    past = datetime.now(UTC) - timedelta(days=1)
    async with SessionLocal() as db:
        await db.execute(update(SalonSubscription).values(trial_ends_at=past, access_until=past))
        await db.commit()


async def is_open(client, salon) -> bool:
    listed = bool((await client.get("/salons")).json())
    detail = (await client.get(f"/salons/{salon['salon']['slug']}")).status_code == 200
    assert listed == detail
    return listed


async def test_disabled_by_default_changes_nothing(client, salon):
    await jobs.subscriptions_tick()
    r = await client.get(url(salon), headers=salon["owner"])
    assert (r.json()["enabled"], r.json()["expired"]) == (False, False)
    assert (await subscribe(client, salon)).status_code == 503
    async with SessionLocal() as db:
        assert await db.scalar(select(SalonSubscription)) is None
    assert await is_open(client, salon)


async def test_trial_starts_once_when_publishing(client, fake, salon):
    path = f"/owner/salons/{salon['salon']['id']}"
    for value in (False, True):
        await client.patch(path, json={"is_published": value}, headers=salon["owner"])
    first = (await client.get(url(salon), headers=salon["owner"])).json()
    days = (datetime.fromisoformat(first["access_until"]) - datetime.now(UTC)).days
    assert (first["status"], first["price_cents"], days) == ("trial", 1500000, 29)
    for value in (False, True):  # despublicar no regala otra prueba
        await client.patch(path, json={"is_published": value}, headers=salon["owner"])
    assert (await start_trial(client, salon))["access_until"] == first["access_until"]


async def test_expired_trial_hides_salon_and_stops_bookings(client, fake, salon):
    await start_trial(client, salon)
    assert await is_open(client, salon)
    await expire_trial()
    assert not await is_open(client, salon)
    cli = await register(client, "cli@test.com")
    r = await client.post(
        f"/salons/{salon['salon']['slug']}/bookings",
        json={"service_id": salon["service"]["id"], "starts_at": at(next_monday(), 9)},
        headers=cli,
    )
    assert r.status_code == 404
    # La dueña conserva su panel.
    r = await client.get(f"/owner/salons/{salon['salon']['id']}", headers=salon["owner"])
    assert r.status_code == 200
    assert (await client.get(url(salon), headers=salon["owner"])).json()["expired"] is True


async def test_subscribe_in_trial_charges_when_it_ends(client, fake, salon):
    trial = await start_trial(client, salon)
    r = await subscribe(client, salon)
    assert r.json() == {"checkout_url": "https://mp.test/pre1"}
    sent = fake.subs["pre1"]
    assert (sent["payer_email"], sent["external_reference"]) == (
        "duena@mp.com",
        salon["salon"]["id"],
    )
    recurring = sent["auto_recurring"]
    assert (recurring["transaction_amount"], recurring["currency_id"]) == (15000, "ARS")
    starts = datetime.fromisoformat(recurring["start_date"])
    assert abs(starts - datetime.fromisoformat(trial["trial_ends_at"])) < timedelta(seconds=1)

    fake.subs["pre1"]["status"] = "authorized"
    out = (await client.get(url(salon), headers=salon["owner"])).json()  # vuelve de pagar
    assert out["status"] == "active"
    assert (await subscribe(client, salon)).status_code == 409


async def test_charge_webhook_reopens_salon_until_next_month(client, fake, salon):
    await start_trial(client, salon)
    await expire_trial()
    await subscribe(client, salon)
    assert "start_date" not in fake.subs["pre1"]["auto_recurring"]  # sin prueba: cobra ya
    now = datetime.now(UTC)
    fake.pay("pre1", now)
    assert (await webhook(client, "subscription_authorized_payment", "pre1")).status_code == 200
    assert await is_open(client, salon)
    out = (await client.get(url(salon), headers=salon["owner"])).json()
    paid_until = datetime.fromisoformat(out["paid_until"])
    assert 27 < (paid_until - now).total_seconds() / 86400 < 32
    assert datetime.fromisoformat(out["access_until"]) - paid_until == timedelta(days=7)


async def test_paused_loses_grace(client, fake, salon):
    await start_trial(client, salon)
    await expire_trial()
    await subscribe(client, salon)
    fake.pay("pre1", datetime.now(UTC) - timedelta(days=33))
    await webhook(client, "subscription_preapproval", "pre1")
    assert await is_open(client, salon)  # cobro demorado: rige la gracia
    fake.subs["pre1"]["status"] = "paused"
    await webhook(client, "subscription_preapproval", "pre1")
    assert not await is_open(client, salon)


async def test_retry_cancels_unused_link(client, fake, salon):
    await start_trial(client, salon)
    await subscribe(client, salon)
    assert (await subscribe(client, salon)).json()["checkout_url"].endswith("pre2")
    assert (fake.subs["pre1"]["status"], fake.subs["pre2"]["status"]) == ("cancelled", "pending")


async def test_cancel_keeps_paid_time_and_resubscribing_gives_no_free_days(client, fake, salon):
    await start_trial(client, salon)
    await expire_trial()
    await subscribe(client, salon)
    fake.pay("pre1", datetime.now(UTC))
    await webhook(client, "subscription_preapproval", "pre1")
    r = await client.delete(url(salon), headers=salon["owner"])
    assert (r.status_code, r.json()["status"]) == (200, "cancelled")
    assert r.json()["access_until"] == r.json()["paid_until"]
    assert fake.subs["pre1"]["status"] == "cancelled"
    assert await is_open(client, salon)

    await subscribe(client, salon)
    assert "start_date" in fake.subs["pre2"]["auto_recurring"]  # no paga dos veces el mes


async def test_deleting_account_stops_charges_or_fails(client, fake, salon):
    await start_trial(client, salon)
    await subscribe(client, salon)
    fake.subs["pre1"]["status"] = "authorized"
    await client.get(url(salon), headers=salon["owner"])
    body = {"password": "secreto123"}
    fake.down = True
    r = await client.request("DELETE", "/auth/me", json=body, headers=salon["owner"])
    assert r.status_code == 502
    assert (await client.get("/auth/me", headers=salon["owner"])).status_code == 200
    fake.down = False
    r = await client.request("DELETE", "/auth/me", json=body, headers=salon["owner"])
    assert r.status_code == 204
    assert fake.subs["pre1"]["status"] == "cancelled"


async def test_only_owner_sees_subscription(client, fake, salon):
    other = await register(client, "otra@test.com", role="owner")
    for method in ("GET", "DELETE"):
        assert (await client.request(method, url(salon), headers=other)).status_code == 404


async def test_webhook_rejects_bad_signature_and_ignores_unknown(client, fake, salon):
    params = {"data.id": "x", "type": "subscription_preapproval"}
    assert (await client.post("/payments/mp/webhook", params=params)).status_code == 401
    assert (await webhook(client, "subscription_authorized_payment", "ajena")).status_code == 200


async def test_worker_recovers_lost_webhook(client, fake, salon):
    await start_trial(client, salon)
    await expire_trial()
    await subscribe(client, salon)
    fake.pay("pre1", datetime.now(UTC))
    async with SessionLocal() as db:
        await db.execute(
            update(SalonSubscription).values(synced_at=datetime.now(UTC) - timedelta(days=1))
        )
        await db.commit()
    await jobs.subscriptions_tick()
    assert await is_open(client, salon)


async def test_reminder_is_sent_once(client, fake, salon, monkeypatch):
    sent = []

    async def capture(owner_id, name, ends_at):
        sent.append(name)

    monkeypatch.setattr(notifications, "subscription_ending", capture)
    await start_trial(client, salon)
    assert sent == []
    async with SessionLocal() as db:
        soon = datetime.now(UTC) + timedelta(days=2)
        await db.execute(update(SalonSubscription).values(trial_ends_at=soon, access_until=soon))
        await db.commit()
    await jobs.subscriptions_tick()
    await jobs.subscriptions_tick()
    assert sent == [salon["salon"]["name"]]


def test_next_month_clamps_day():
    day = datetime(2027, 1, 31, tzinfo=UTC)
    assert subscriptions.next_month(day) == datetime(2027, 2, 28, tzinfo=UTC)
    assert subscriptions.next_month(datetime(2026, 12, 5, tzinfo=UTC)).year == 2027
