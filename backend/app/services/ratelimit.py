"""Límite de intentos por ventana fija, guardado en Postgres."""

import hashlib
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request, status
from sqlalchemy import case, delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RateLimit


def client_ip(request: Request) -> str:
    """IP real. Cloudflare pisa `CF-Connecting-IP`; `X-Forwarded-For` lo puede inventar
    el cliente. La API solo se expone por el túnel de Cloudflare."""
    return request.headers.get("cf-connecting-ip") or (
        request.client.host if request.client else "desconocida"
    )


def make_key(scope: str, *parts: str) -> str:
    # Hash: no guardamos emails ni IPs en claro.
    return f"{scope}:{hashlib.sha256('|'.join(parts).encode()).hexdigest()}"


async def hit(db: AsyncSession, key: str, limit: int, window: timedelta) -> None:
    """Suma un intento (atómico) y corta con 429 si pasó el límite. Hace commit."""
    now = datetime.now(UTC)
    expired = RateLimit.expires_at <= now
    stmt = (
        insert(RateLimit)
        .values(key=key, count=1, expires_at=now + window)
        .on_conflict_do_update(
            index_elements=[RateLimit.key],
            set_={
                "count": case((expired, 1), else_=RateLimit.count + 1),
                "expires_at": case((expired, now + window), else_=RateLimit.expires_at),
            },
        )
        .returning(RateLimit.count, RateLimit.expires_at)
    )
    count, expires_at = (await db.execute(stmt)).one()
    await db.commit()
    if count > limit:
        seconds = max(1, int((expires_at - now).total_seconds()))
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Demasiados intentos. Probá de nuevo en {seconds // 60 + 1} minutos.",
            headers={"Retry-After": str(seconds)},
        )


async def reset(db: AsyncSession, *keys: str) -> None:
    await db.execute(delete(RateLimit).where(RateLimit.key.in_(keys)))
    await db.commit()


async def purge_expired(db: AsyncSession) -> None:
    await db.execute(delete(RateLimit).where(RateLimit.expires_at <= datetime.now(UTC)))
    await db.commit()
