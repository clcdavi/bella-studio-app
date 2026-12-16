from tests.conftest import register


async def test_client_cannot_use_owner_panel(client, salon):
    cli = await register(client, "cli@test.com")
    r = await client.get("/owner/salons", headers=cli)
    assert r.status_code == 403


async def test_owner_cannot_touch_other_salon(client, salon):
    other = await register(client, "otra@test.com", role="owner")
    sid = salon["salon"]["id"]
    r = await client.patch(f"/owner/salons/{sid}", json={"name": "Hackeado"}, headers=other)
    assert r.status_code == 404


async def test_slug_generated(client, salon):
    assert salon["salon"]["slug"] == "bella-unas-san-fernando"


async def test_cannot_publish_without_services(client):
    owner = await register(client, "nueva@test.com", role="owner")
    sid = (await client.post("/owner/salons", json={"name": "Vacío"}, headers=owner)).json()["id"]
    r = await client.patch(f"/owner/salons/{sid}", json={"is_published": True}, headers=owner)
    assert r.status_code == 422


async def test_visibility_hides_fields(client, salon):
    sid, slug = salon["salon"]["id"], salon["salon"]["slug"]
    public = (await client.get(f"/salons/{slug}")).json()
    assert public["phone"] == "+54 11 5555-0000"
    assert public["services"][0]["price_cents"] == 1500000
    assert public["staff"][0]["name"] == "Ana"

    r = await client.put(
        f"/owner/salons/{sid}/visibility",
        json={"phone": False, "prices": False, "staff": False},
        headers=salon["owner"],
    )
    assert r.status_code == 200
    assert r.json()["visibility"]["address"] is True

    public = (await client.get(f"/salons/{slug}")).json()
    assert public["phone"] is None
    assert public["services"][0]["price_cents"] is None
    assert public["staff"] == []
    assert public["address"] == "Constitución 1000"


async def test_visibility_rejects_unknown_field(client, salon):
    sid = salon["salon"]["id"]
    r = await client.put(
        f"/owner/salons/{sid}/visibility", json={"dni": False}, headers=salon["owner"]
    )
    assert r.status_code == 422


async def test_photos_and_promos(client, salon):
    sid, slug = salon["salon"]["id"], salon["salon"]["slug"]
    svc = salon["service"]["id"]
    r = await client.post(
        f"/owner/salons/{sid}/services/{svc}/photos",
        json={"url": "https://cdn.example.com/u1.jpg"},
        headers=salon["owner"],
    )
    assert r.status_code == 201
    r = await client.post(
        f"/owner/salons/{sid}/promotions",
        json={"title": "20% off martes", "discount_percent": 20, "service_id": svc},
        headers=salon["owner"],
    )
    assert r.status_code == 201
    r = await client.post(
        f"/owner/salons/{sid}/promotions",
        json={"title": "Vencida", "starts_on": "2020-01-01", "ends_on": "2020-01-31"},
        headers=salon["owner"],
    )
    assert r.status_code == 201
    public = (await client.get(f"/salons/{slug}")).json()
    assert public["services"][0]["photos"] == ["https://cdn.example.com/u1.jpg"]
    assert [p["title"] for p in public["promotions"]] == ["20% off martes"]


async def test_overlapping_schedule_rejected(client, salon):
    sid = salon["salon"]["id"]
    r = await client.post(
        f"/owner/salons/{sid}/staff",
        json={
            "name": "Bea",
            "schedule": [
                {"weekday": 1, "start_time": "09:00", "end_time": "12:00"},
                {"weekday": 1, "start_time": "11:00", "end_time": "14:00"},
            ],
        },
        headers=salon["owner"],
    )
    assert r.status_code == 422


async def test_unpublished_salon_hidden(client, salon):
    sid, slug = salon["salon"]["id"], salon["salon"]["slug"]
    await client.patch(f"/owner/salons/{sid}", json={"is_published": False}, headers=salon["owner"])
    assert (await client.get(f"/salons/{slug}")).status_code == 404
