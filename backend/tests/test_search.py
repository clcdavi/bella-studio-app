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
    await client.post(
        f"/owner/salons/{sid}/services",
        json={"name": "Corte", "category": "pelo", "duration_minutes": 30, "price_cents": 900000},
        headers=owner,
    )
    await client.patch(f"/owner/salons/{sid}", json={"is_published": True}, headers=owner)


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
