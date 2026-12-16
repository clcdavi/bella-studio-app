import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/bella_test"
)
os.environ.setdefault("JWT_SECRET", "test-secret-de-al-menos-32-caracteres!!")

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from alembic import command  # noqa: E402
from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

TZ = ZoneInfo("America/Argentina/Buenos_Aires")
# San Fernando, Buenos Aires
SF_LAT, SF_LNG = -34.4417, -58.5594


@pytest.fixture(scope="session", autouse=True)
def migrate():
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    cfg.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
async def clean_db():
    yield
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} CASCADE"))


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api/v1") as c:
        yield c


async def register(client: AsyncClient, email: str, role: str = "client") -> dict:
    r = await client.post(
        "/auth/register",
        json={"email": email, "password": "secreto123", "full_name": "Test User", "role": role},
    )
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def next_monday() -> date:
    today = datetime.now(TZ).date() + timedelta(days=7)
    return today + timedelta(days=(7 - today.weekday()) % 7)


def at(day: date, hh: int, mm: int = 0) -> str:
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=TZ).isoformat()


@pytest.fixture
async def salon(client):
    """Salón publicado en San Fernando con 1 servicio (60 min) y 1 profesional lunes 9-13."""
    owner = await register(client, "duena@test.com", role="owner")
    r = await client.post(
        "/owner/salons",
        json={
            "name": "Bella Uñas San Fernando",
            "city": "San Fernando",
            "province": "Buenos Aires",
            "address": "Constitución 1000",
            "phone": "+54 11 5555-0000",
            "latitude": SF_LAT,
            "longitude": SF_LNG,
        },
        headers=owner,
    )
    assert r.status_code == 201, r.text
    s = r.json()
    sid = s["id"]
    r = await client.post(
        f"/owner/salons/{sid}/services",
        json={
            "name": "Esmaltado semipermanente",
            "category": "uñas",
            "duration_minutes": 60,
            "price_cents": 1500000,
        },
        headers=owner,
    )
    assert r.status_code == 201, r.text
    service = r.json()
    r = await client.post(
        f"/owner/salons/{sid}/staff",
        json={
            "name": "Ana",
            "service_ids": [service["id"]],
            "schedule": [{"weekday": 0, "start_time": "09:00", "end_time": "13:00"}],
        },
        headers=owner,
    )
    assert r.status_code == 201, r.text
    staff = r.json()
    r = await client.patch(f"/owner/salons/{sid}", json={"is_published": True}, headers=owner)
    assert r.status_code == 200, r.text
    return {"owner": owner, "salon": r.json(), "service": service, "staff": staff}
