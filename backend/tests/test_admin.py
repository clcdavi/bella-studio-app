"""Administración: aprobar y suspender salones."""

import pytest

from app.admin import set_admin
from app.config import get_settings
from app.services import notifications
from tests.conftest import at, next_monday, register
from tests.test_subscriptions import fake, start_trial, subscribe, url  # noqa: F401


@pytest.fixture
async def admin(client):
    headers = await register(client, "admin@test.com")
    assert await set_admin("ADMIN@test.com") == "admin@test.com: admin"
    return headers


async def review(client, salon, admin, status, note=None):
    return await client.post(
        f"/admin/salons/{salon['salon']['id']}/review",
        json={"status": status, "note": note},
        headers=admin,
    )


async def is_visible(client, salon) -> bool:
    listed = bool((await client.get("/salons")).json())
    detail = (await client.get(f"/salons/{salon['salon']['slug']}")).status_code == 200
    assert listed == detail
    return listed


async def names(client, admin, **params):
    r = await client.get("/admin/salons", params=params, headers=admin)
    return [s["name"] for s in r.json()]


async def test_only_admin_can_enter(client, salon):
    for headers in (salon["owner"], await register(client, "cli@test.com")):
        assert (await client.get("/admin/salons", headers=headers)).status_code == 403
        assert (await review(client, salon, headers, "approved")).status_code == 403
    assert (await client.get("/admin/salons")).status_code == 401


async def test_revoking_admin_applies_at_once(client, admin):
    assert (await client.get("/admin/salons", headers=admin)).status_code == 200
    await set_admin("admin@test.com", enabled=False)
    assert (await client.get("/admin/salons", headers=admin)).status_code == 403
    assert "No existe" in await set_admin("nadie@test.com")


async def test_suspend_hides_salon_and_owner_cannot_undo_it(client, salon, admin):
    cli = await register(client, "cli@test.com")
    book = f"/salons/{salon['salon']['slug']}/bookings"
    body = {"service_id": salon["service"]["id"], "starts_at": at(next_monday(), 9)}
    assert (await client.post(book, json=body, headers=cli)).status_code == 201

    assert (await review(client, salon, admin, "suspended", "  ")).status_code == 422
    r = await review(client, salon, admin, "suspended", "Fotos falsas")
    assert (r.status_code, r.json()["upcoming_bookings"]) == (200, 1)
    assert not await is_visible(client, salon)
    body["starts_at"] = at(next_monday(), 11)
    assert (await client.post(book, json=body, headers=cli)).status_code == 404
    assert len((await client.get("/me/bookings", headers=cli)).json()) == 1

    path = f"/owner/salons/{salon['salon']['id']}"
    r = await client.patch(
        path, json={"is_published": True, "review_status": "approved"}, headers=salon["owner"]
    )
    assert (r.json()["review_status"], r.json()["review_note"]) == ("suspended", "Fotos falsas")
    assert not await is_visible(client, salon)

    r = await review(client, salon, admin, "approved")
    assert r.json()["review_note"] is None
    assert await is_visible(client, salon)


async def test_new_salons_wait_for_approval_when_required(client, admin, monkeypatch, request):
    monkeypatch.setattr(get_settings(), "require_salon_approval", True)
    sent = []

    async def capture(name):
        sent.append(name)

    monkeypatch.setattr(notifications, "salon_waiting_review", capture)
    from tests.conftest import salon as salon_fixture

    salon = await salon_fixture.__wrapped__(client)
    assert salon["salon"]["review_status"] == "pending"
    assert sent == [salon["salon"]["name"]]
    assert not await is_visible(client, salon)
    assert await names(client, admin, view="pending") == [salon["salon"]["name"]]
    await review(client, salon, admin, "approved")
    assert await is_visible(client, salon)
    assert await names(client, admin, view="pending") == []


async def test_filters_and_search(client, salon, admin):
    name = salon["salon"]["name"]
    assert await names(client, admin, view="published", q="DUENA@") == [name]
    assert await names(client, admin, q="%") == []
    assert await names(client, admin, view="suspended") == []
    await review(client, salon, admin, "suspended", "x")
    assert await names(client, admin, view="suspended") == [name]
    assert await names(client, admin, view="published") == []


async def test_suspending_stops_charges(client, fake, salon, admin):  # noqa: F811
    await start_trial(client, salon)
    await subscribe(client, salon)
    fake.subs["pre1"]["status"] = "authorized"
    await client.get(url(salon), headers=salon["owner"])

    fake.down = True  # Mercado Pago caído: se suspende igual y queda a la vista
    r = await review(client, salon, admin, "suspended", "Reclamos")
    assert (r.json()["review_status"], r.json()["subscription_status"]) == ("suspended", "active")
    assert not await is_visible(client, salon)
    fake.down = False
    r = await review(client, salon, admin, "suspended", "Reclamos")
    assert r.json()["subscription_status"] == "cancelled"
    assert fake.subs["pre1"]["status"] == "cancelled"
    assert (await subscribe(client, salon)).status_code == 409


async def test_waiting_for_approval_does_not_spend_trial(client, fake, admin, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "require_salon_approval", True)
    from tests.conftest import salon as salon_fixture

    salon = await salon_fixture.__wrapped__(client)
    assert (await start_trial(client, salon))["trial_ends_at"] is None
    await review(client, salon, admin, "approved")
    out = (await client.get(url(salon), headers=salon["owner"])).json()
    assert out["trial_ends_at"] is not None
