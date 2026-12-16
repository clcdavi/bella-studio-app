from tests.conftest import register


async def test_register_login_me(client):
    await register(client, "Cliente@Test.com")
    r = await client.post(
        "/auth/login", json={"email": "cliente@test.com", "password": "secreto123"}
    )
    assert r.status_code == 200
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = (await client.get("/auth/me", headers=headers)).json()
    assert me["email"] == "cliente@test.com"
    assert me["role"] == "client"


async def test_duplicate_email(client):
    await register(client, "a@test.com")
    r = await client.post(
        "/auth/register",
        json={"email": "a@test.com", "password": "secreto123", "full_name": "Otra"},
    )
    assert r.status_code == 409


async def test_cannot_self_register_admin(client):
    r = await client.post(
        "/auth/register",
        json={"email": "x@test.com", "password": "secreto123", "full_name": "X", "role": "admin"},
    )
    assert r.status_code == 422


async def test_bad_password(client):
    await register(client, "b@test.com")
    r = await client.post("/auth/login", json={"email": "b@test.com", "password": "malmalmal"})
    assert r.status_code == 401


async def test_requires_token(client):
    assert (await client.get("/auth/me")).status_code == 401
