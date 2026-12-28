import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Salon
from tests.conftest import SF_LAT, SF_LNG, register


async def _far_salon(client):
    owner = await register(client, "cba@test.com", role="owner")
    sid = (
        await client.post(
            "/owner/salons",
            json={
                "name": "Salón Córdoba",
                "city": "Córdoba",
                "latitude": -31.42,
                "longitude": -64.18,
            },
            headers=owner,
        )
    ).json()["id"]
    r = await client.post(
        f"/owner/salons/{sid}/services",
        json={"name": "Corte", "category": "pelo", "duration_minutes": 30, "price_cents": 900000},
        headers=owner,
    )
    await client.post(
        f"/owner/salons/{sid}/staff",
        json={
            "name": "Eva",
            "service_ids": [r.json()["id"]],
            "schedule": [{"weekday": 0, "start_time": "09:00", "end_time": "13:00"}],
        },
        headers=owner,
    )
    r = await client.patch(f"/owner/salons/{sid}", json={"is_published": True}, headers=owner)
    assert r.status_code == 200, r.text


async def test_nearby_search(client, salon):
    await _far_salon(client)
    # Desde Tigre (~5 km de San Fernando)
    r = await client.get("/salons", params={"lat": -34.4260, "lng": -58.5797, "radius_km": 10})
    data = r.json()
    assert [s["slug"] for s in data] == ["bella-unas-san-fernando"]
    assert 0 < data[0]["distance_km"] < 10

    r = await client.get("/salons", params={"lat": SF_LAT, "lng": SF_LNG, "radius_km": 200})
    assert len(r.json()) == 1


async def test_text_and_category_search(client, salon):
    await _far_salon(client)
    assert len((await client.get("/salons")).json()) == 2
    assert [s["name"] for s in (await client.get("/salons", params={"q": "esmaltado"})).json()] == [
        "Bella Uñas San Fernando"
    ]
    assert [
        s["name"] for s in (await client.get("/salons", params={"category": "pelo"})).json()
    ] == ["Salón Córdoba"]


@pytest.mark.parametrize("q", ["uñas", "unas", "UÑAS", " esmaltádo "])
async def test_search_ignores_accents_and_matches_category(client, salon, q):
    await client.patch(
        f"/owner/salons/{salon['salon']['id']}",
        json={"name": "Estudio Lola"},
        headers=salon["owner"],
    )
    await _far_salon(client)
    r = await client.get("/salons", params={"q": q})
    assert [s["name"] for s in r.json()] == ["Estudio Lola"]


async def test_search_wildcards_are_literal(client, salon):
    assert (await client.get("/salons", params={"q": "%"})).json() == []


async def test_pages_cover_every_salon(client, salon):
    async with SessionLocal() as db:
        owner_id = await db.scalar(select(Salon.owner_id))
        # Mismo nombre a propósito: el orden tiene que ser estable igual.
        db.add_all(
            Salon(owner_id=owner_id, slug=f"igual-{i}", name="Igual", is_published=True)
            for i in range(24)
        )
        await db.commit()
    seen = []
    for offset in (0, 20):
        seen += [s["id"] for s in (await client.get("/salons", params={"offset": offset})).json()]
    assert len(seen) == len(set(seen)) == 25
