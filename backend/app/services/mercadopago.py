"""Integración con Mercado Pago (Checkout Pro, modelo marketplace).

Cada salón vincula su propia cuenta por OAuth: la seña se acredita al salón.
La plataforma puede cobrar una comisión (`marketplace_fee`).
"""

import hashlib
import hmac
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Booking, MercadoPagoAccount
from app.services.crypto import decrypt, encrypt

log = logging.getLogger(__name__)
# Permite inyectar un transport falso en tests.
transport: httpx.AsyncBaseTransport | None = None


class MercadoPagoError(Exception):
    pass


async def _request(method: str, path: str, **kwargs: Any) -> httpx.Response:
    try:
        async with httpx.AsyncClient(
            base_url=get_settings().mp_api_url, timeout=15, transport=transport
        ) as c:
            return await c.request(method, path, **kwargs)
    except httpx.HTTPError as exc:
        raise MercadoPagoError(f"Sin respuesta de Mercado Pago ({type(exc).__name__})") from exc


def redirect_uri() -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/api/v1/payments/mp/oauth/callback"


# ---------- OAuth ----------
def make_state(salon_id: str) -> str:
    s = get_settings()
    payload = {
        "salon": salon_id,
        "purpose": "mp_oauth",
        "exp": datetime.now(UTC) + timedelta(minutes=15),
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


def read_state(state: str) -> str | None:
    s = get_settings()
    try:
        payload = jwt.decode(state, s.jwt_secret, algorithms=[s.jwt_algorithm])
    except jwt.PyJWTError:
        return None
    return payload.get("salon") if payload.get("purpose") == "mp_oauth" else None


def authorization_url(salon_id: str) -> str:
    s = get_settings()
    params = {
        "client_id": s.mp_client_id,
        "response_type": "code",
        "platform_id": "mp",
        "state": make_state(salon_id),
        "redirect_uri": redirect_uri(),
    }
    return f"{s.mp_auth_url}?{urlencode(params)}"


async def _token_request(data: dict[str, str]) -> dict[str, Any]:
    s = get_settings()
    r = await _request(
        "POST",
        "/oauth/token",
        data={"client_id": s.mp_client_id, "client_secret": s.mp_client_secret, **data},
    )
    if r.status_code >= 400:
        raise MercadoPagoError(f"OAuth falló ({r.status_code})")
    return r.json()


def _apply_token(account: MercadoPagoAccount, data: dict[str, Any]) -> None:
    account.mp_user_id = str(data.get("user_id", account.mp_user_id or ""))
    account.access_token_enc = encrypt(data["access_token"])
    if data.get("refresh_token"):
        account.refresh_token_enc = encrypt(data["refresh_token"])
    account.public_key = data.get("public_key", account.public_key)
    account.live_mode = bool(data.get("live_mode", True))
    expires_in = data.get("expires_in")
    account.expires_at = (
        datetime.now(UTC) + timedelta(seconds=int(expires_in)) if expires_in else None
    )


async def exchange_code(account: MercadoPagoAccount, code: str) -> None:
    data = await _token_request(
        {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri()}
    )
    _apply_token(account, data)


def _needs_refresh(account: MercadoPagoAccount) -> bool:
    soon = datetime.now(UTC) + timedelta(days=7)
    return bool(account.expires_at and account.expires_at < soon and account.refresh_token_enc)


async def access_token(db: AsyncSession, account: MercadoPagoAccount) -> str:
    """Devuelve un access token vigente; lo renueva si vence en menos de 7 días.

    Al renovar hace commit: el refresh token anterior deja de servir, así que el nuevo se
    guarda aunque después falle lo demás. Llamar antes de modificar otros datos.
    """
    if _needs_refresh(account):
        # Lock de fila: dos pedidos simultáneos no deben gastar el mismo refresh token.
        await db.scalar(
            select(MercadoPagoAccount)
            .where(MercadoPagoAccount.id == account.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        try:
            if _needs_refresh(account):
                refresh_token = decrypt(account.refresh_token_enc)
                _apply_token(
                    account,
                    await _token_request(
                        {"grant_type": "refresh_token", "refresh_token": refresh_token}
                    ),
                )
        except MercadoPagoError:
            # Falló la renovación, pero el token actual puede seguir vigente.
            if account.expires_at <= datetime.now(UTC):
                raise
            log.warning("No se pudo renovar el token de Mercado Pago (%s)", account.id)
        finally:
            await db.commit()
    return decrypt(account.access_token_enc)


# ---------- Pagos ----------
async def create_deposit_preference(
    token: str, booking: Booking, title: str, salon_id: str
) -> dict[str, Any]:
    s = get_settings()
    base = s.public_base_url.rstrip("/")
    amount = round(booking.deposit_cents / 100, 2)
    body: dict[str, Any] = {
        "items": [
            {
                "id": str(booking.service_id),
                "title": title[:250],
                "quantity": 1,
                "currency_id": "ARS",
                "unit_price": amount,
            }
        ],
        "external_reference": str(booking.id),
        "notification_url": f"{base}/api/v1/payments/mp/webhook?salon_id={salon_id}",
        "back_urls": {
            k: f"{base}/api/v1/payments/mp/return?result={k}"
            for k in ("success", "pending", "failure")
        },
        "auto_return": "approved",
        "statement_descriptor": "BELLA STUDIO",
    }
    if booking.hold_expires_at:
        body["expires"] = True
        body["expiration_date_to"] = booking.hold_expires_at.astimezone(UTC).isoformat(
            timespec="milliseconds"
        )
    if s.mp_marketplace_fee_percent > 0:
        body["marketplace_fee"] = round(amount * s.mp_marketplace_fee_percent / 100, 2)
    r = await _request(
        "POST",
        "/checkout/preferences",
        json=body,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Idempotency-Key": f"deposit-{booking.id}",
        },
    )
    if r.status_code >= 400:
        raise MercadoPagoError(f"No se pudo crear el pago ({r.status_code})")
    return r.json()


async def get_payment(token: str, payment_id: str) -> dict[str, Any]:
    r = await _request(
        "GET", f"/v1/payments/{payment_id}", headers={"Authorization": f"Bearer {token}"}
    )
    if r.status_code >= 400:
        raise MercadoPagoError(f"No se pudo leer el pago ({r.status_code})")
    return r.json()


# ---------- Webhook ----------
def valid_signature(
    x_signature: str | None, x_request_id: str | None, data_id: str | None, secret: str
) -> bool:
    """Valida `x-signature` (HMAC-SHA256), igual que el SDK oficial."""
    if not x_signature:
        return False
    parts = dict(p.strip().split("=", 1) for p in x_signature.split(",") if "=" in p)
    ts, received = parts.get("ts"), parts.get("v1")
    if not ts or not received:
        return False
    manifest = ""
    if data_id:
        manifest += f"id:{data_id};"
    if x_request_id:
        manifest += f"request-id:{x_request_id};"
    manifest += f"ts:{ts};"
    computed = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, received)
