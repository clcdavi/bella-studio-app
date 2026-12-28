"""Horarios ocupados que carga la dueña: turnos por teléfono, feriados y vacaciones."""

from datetime import timedelta

from tests.conftest import at, next_monday, register


async def _slots(client, salon, day):
    url = f"/salons/{salon['salon']['slug']}/services/{salon['service']['id']}/slots"
    r = await client.get(url, params={"date": day.isoformat()})
    return [s["starts_at"] for s in r.json()]


async def _book(client, salon, headers, starts_at):
    return await client.post(
        f"/salons/{salon['salon']['slug']}/bookings",
        json={"service_id": salon["service"]["id"], "starts_at": starts_at},
        headers=headers,
    )


async def _block(client, salon, start, end, **extra):
    return await client.post(
        f"/owner/salons/{salon['salon']['id']}/blocks",
        json={"starts_at": start, "ends_at": end, **extra},
        headers=salon["owner"],
    )


async def test_phone_booking_blocks_and_releases_slot(client, salon):
    day = next_monday()
    before = await _slots(client, salon, day)
    r = await _block(
        client, salon, at(day, 9), at(day, 10), staff_id=salon["staff"]["id"], note="Laura"
    )
    assert r.status_code == 201, r.text
    block = r.json()
    assert (block["staff_name"], block["note"], block["from_gestion"]) == ("Ana", "Laura", False)
    assert len(await _slots(client, salon, day)) < len(before)

    cli = await register(client, "cli@test.com")
    assert (await _book(client, salon, cli, at(day, 9))).status_code == 409

    base = f"/owner/salons/{salon['salon']['id']}/blocks"
    params = {"from": at(day, 0), "to": at(day, 23)}
    listed = (await client.get(base, params=params, headers=salon["owner"])).json()
    assert [b["id"] for b in listed] == [block["id"]]
    r = await client.delete(f"{base}/{block['id']}", headers=salon["owner"])
    assert r.status_code == 204
    assert await _slots(client, salon, day) == before
    assert (await _book(client, salon, cli, at(day, 9))).status_code == 201


async def test_vacations_close_whole_salon(client, salon):
    day = next_monday()
    r = await _block(client, salon, at(day, 0), at(day + timedelta(days=8), 0))
    assert r.status_code == 201
    assert await _slots(client, salon, day) == []
    assert await _slots(client, salon, day + timedelta(days=7)) == []
    assert await _slots(client, salon, day + timedelta(days=14))


async def test_block_rejects_overlaps_and_bad_data(client, salon):
    day = next_monday()
    cli = await register(client, "cli@test.com")
    assert (await _book(client, salon, cli, at(day, 9))).status_code == 201
    assert (await _block(client, salon, at(day, 0), at(day, 23))).status_code == 409
    assert (await _block(client, salon, at(day, 11), at(day, 12))).status_code == 201
    staff_id = salon["staff"]["id"]
    r = await _block(client, salon, at(day, 11), at(day, 12), staff_id=staff_id)
    assert r.status_code == 409
    assert (await _block(client, salon, at(day, 13), at(day, 12))).status_code == 422
    r = await _block(client, salon, "2030-01-01T10:00:00", "2030-01-01T11:00:00")
    assert r.status_code == 422  # sin zona horaria


async def test_blocks_are_private_to_their_owner(client, salon):
    day = next_monday()
    block = (await _block(client, salon, at(day, 9), at(day, 10))).json()
    other = await register(client, "otra@test.com", role="owner")
    base = f"/owner/salons/{salon['salon']['id']}/blocks"
    assert (await client.delete(f"{base}/{block['id']}", headers=other)).status_code == 404
    mine = (await client.post("/owner/salons", json={"name": "Otro"}, headers=other)).json()["id"]
    r = await client.post(
        f"/owner/salons/{mine}/blocks",
        json={"starts_at": at(day, 9), "ends_at": at(day, 10), "staff_id": salon["staff"]["id"]},
        headers=other,
    )
    assert r.status_code == 422


async def test_gestion_and_owner_blocks_stay_separate(client, salon):
    day, sid = next_monday(), salon["salon"]["id"]
    own = (await _block(client, salon, at(day, 9), at(day, 10))).json()
    r = await client.post(f"/owner/salons/{sid}/gestion", headers=salon["owner"])
    key = {"Authorization": f"Bearer {r.json()['api_key']}"}
    body = {"starts_at": at(day, 11), "ends_at": at(day, 12)}
    api = "/integrations/gestion/blocks"
    assert (await client.put(f"{api}/t1", json=body, headers=key)).status_code == 200
    assert (await client.put(f"{api}/app:x", json=body, headers=key)).status_code == 422
    assert (await client.delete(f"{api}/app:x", headers=key)).status_code == 422

    base = f"/owner/salons/{sid}/blocks"
    params = {"from": at(day, 0), "to": at(day, 23)}
    listed = (await client.get(base, params=params, headers=salon["owner"])).json()
    imported = next(b for b in listed if b["from_gestion"])
    r = await client.delete(f"{base}/{imported['id']}", headers=salon["owner"])
    assert r.status_code == 409

    await client.delete(f"/owner/salons/{sid}/gestion", headers=salon["owner"])
    listed = (await client.get(base, params=params, headers=salon["owner"])).json()
    assert [b["id"] for b in listed] == [own["id"]]
