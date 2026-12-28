"""Seña online con Mercado Pago: vinculación del salón, cobro y webhook."""

import logging
import uuid
from datetime import UTC, datetime
from html import escape

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.deps import DB, CurrentUser, OwnedSalon
from app.models import (
    Booking,
    BookingStatus,
    MercadoPagoAccount,
    Payment,
    PaymentStatus,
    Staff,
)
from app.services import gestion, notifications, subscriptions
from app.services import mercadopago as mp

log = logging.getLogger(__name__)
router = APIRouter(tags=["pagos"])

SUBSCRIPTION_KINDS = ("subscription_preapproval", "subscription_authorized_payment")
MP_STATUS = {
    "approved": PaymentStatus.approved,
    "rejected": PaymentStatus.rejected,
    "cancelled": PaymentStatus.cancelled,
    "refunded": PaymentStatus.refunded,
    "charged_back": PaymentStatus.refunded,
}


def _require_mp() -> None:
    if not get_settings().mp_enabled:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Mercado Pago no configurado")


BUTTON_CSS = (
    "display:inline-block;margin-top:24px;padding:14px 22px;background:#18181B;"
    "color:#fff;border-radius:12px;text-decoration:none"
)


def _page(title: str, text: str, deep_link: str | None = None) -> HTMLResponse:
    button = (
        f'<a href="{escape(deep_link)}" style="{BUTTON_CSS}">Volver a la app</a>'
        if deep_link
        else ""
    )
    html = (
        '<!doctype html><html lang="es"><meta name="viewport" content="width=device-width">'
        f"<title>{escape(title)}</title>"
        '<body style="font-family:system-ui;text-align:center;padding:48px 24px;color:#09090B">'
        f"<h1 style='font-size:24px'>{escape(title)}</h1>"
        f"<p style='color:#71717A'>{escape(text)}</p>"
        f"{button}</body></html>"
    )
    return HTMLResponse(html)


# ---------- Vinculación (dueño) ----------
@router.get("/owner/salons/{salon_id}/mercadopago")
async def mp_status(salon: OwnedSalon, db: DB) -> dict:
    account = await db.scalar(
        select(MercadoPagoAccount).where(MercadoPagoAccount.salon_id == salon.id)
    )
    return {
        "available": get_settings().mp_enabled,
        "connected": account is not None,
        "mp_user_id": account.mp_user_id if account else None,
        "live_mode": account.live_mode if account else None,
    }


@router.post("/owner/salons/{salon_id}/mercadopago/connect")
async def mp_connect(salon: OwnedSalon) -> dict:
    _require_mp()
    return {"authorization_url": mp.authorization_url(str(salon.id))}


@router.delete("/owner/salons/{salon_id}/mercadopago", status_code=status.HTTP_204_NO_CONTENT)
async def mp_disconnect(salon: OwnedSalon, db: DB) -> Response:
    account = await db.scalar(
        select(MercadoPagoAccount).where(MercadoPagoAccount.salon_id == salon.id)
    )
    if account:
        await db.delete(account)
        await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/payments/mp/oauth/callback", include_in_schema=False)
async def mp_oauth_callback(db: DB, code: str | None = None, state: str | None = None):
    salon_id = mp.read_state(state or "")
    if not code or not salon_id:
        return _page("No se pudo vincular", "El enlace venció o es inválido. Probá de nuevo.")
    account = await db.scalar(
        select(MercadoPagoAccount).where(MercadoPagoAccount.salon_id == uuid.UUID(salon_id))
    ) or MercadoPagoAccount(salon_id=uuid.UUID(salon_id))
    try:
        await mp.exchange_code(account, code)
    except mp.MercadoPagoError:
        log.exception("OAuth Mercado Pago falló")
        return _page("No se pudo vincular", "Mercado Pago rechazó la vinculación. Probá de nuevo.")
    db.add(account)
    await db.commit()
    scheme = get_settings().app_scheme
    return _page(
        "¡Mercado Pago vinculado!",
        "Tus clientes ya pueden pagar la seña online.",
        f"{scheme}://mi-salon",
    )


# ---------- Pago de seña (cliente) ----------
@router.post("/me/bookings/{booking_id}/deposit")
async def pay_deposit(booking_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    _require_mp()
    booking = await db.scalar(
        select(Booking)
        .where(Booking.id == booking_id, Booking.client_id == user.id)
        .options(selectinload(Booking.salon), selectinload(Booking.service))
    )
    if booking is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Turno no encontrado")
    now = datetime.now(UTC)
    if booking.status != BookingStatus.pending_deposit or not booking.deposit_cents:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este turno no tiene seña pendiente")
    if booking.hold_expires_at and booking.hold_expires_at <= now:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "La reserva venció. Elegí el horario de nuevo."
        )
    account = await db.scalar(
        select(MercadoPagoAccount).where(MercadoPagoAccount.salon_id == booking.salon_id)
    )
    if account is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este salón coordina la seña por WhatsApp")
    try:
        token = await mp.access_token(db, account)
        pref = await mp.create_deposit_preference(
            token,
            booking,
            f"Seña {booking.service.name} - {booking.salon.name}",
            str(booking.salon_id),
        )
    except mp.MercadoPagoError as exc:
        log.warning("Preferencia MP falló: %s", exc)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Mercado Pago no respondió. Probá de nuevo."
        ) from None
    db.add(
        Payment(
            booking_id=booking.id,
            preference_id=pref.get("id"),
            amount_cents=booking.deposit_cents,
            status=PaymentStatus.pending,
        )
    )
    await db.commit()
    url = pref.get("sandbox_init_point") if not account.live_mode else pref.get("init_point")
    return {"checkout_url": url or pref.get("init_point")}


@router.get("/payments/mp/return", include_in_schema=False)
async def mp_return(result: str = "pending"):
    scheme = get_settings().app_scheme
    texts = {
        "success": ("¡Seña pagada!", "Tu turno queda confirmado en unos segundos."),
        "pending": ("Pago en proceso", "Te avisamos cuando se acredite."),
        "failure": ("El pago no se completó", "Podés intentarlo de nuevo desde Mis turnos."),
    }
    title, text = texts.get(result, texts["pending"])
    return _page(title, text, f"{scheme}://turnos")


# ---------- Webhook ----------
@router.post("/payments/mp/webhook", include_in_schema=False)
async def mp_webhook(request: Request, db: DB, background: BackgroundTasks):
    """Mercado Pago avisa cambios de pago. Respondemos 200 rápido; nunca confiamos en
    el cuerpo: consultamos el pago a la API con el token del salón."""
    s = get_settings()
    params = request.query_params
    body: dict = {}
    try:
        body = await request.json()
    except ValueError:
        pass
    data_id = params.get("data.id") or str((body.get("data") or {}).get("id") or "") or None
    kind = params.get("type") or body.get("type") or params.get("topic")
    if s.mp_webhook_secret and not mp.valid_signature(
        request.headers.get("x-signature"),
        request.headers.get("x-request-id"),
        params.get("data.id"),
        s.mp_webhook_secret,
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Firma inválida")
    if kind in SUBSCRIPTION_KINDS and data_id and s.mp_platform_access_token:
        try:
            if kind == "subscription_authorized_payment":
                data_id = (await mp.get_subscription_charge(data_id)).get("preapproval_id")
            if data_id:
                await subscriptions.sync_by_preapproval(db, str(data_id))
        except mp.MercadoPagoError:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Reintentar") from None
        return {"ok": True}
    if kind != "payment" or not data_id:
        return {"ok": True}
    try:
        salon_id = uuid.UUID(params.get("salon_id", ""))
    except ValueError:
        return {"ok": True}
    account = await db.scalar(
        select(MercadoPagoAccount).where(MercadoPagoAccount.salon_id == salon_id)
    )
    if account is None:
        return {"ok": True}
    try:
        token = await mp.access_token(db, account)
        payment_data = await mp.get_payment(token, data_id)
    except mp.MercadoPagoError:
        # 5xx: Mercado Pago reintenta más tarde.
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Reintentar") from None
    result = await apply_payment(db, salon_id, payment_data)
    if result:
        booking_id, confirmed = result
        background.add_task(
            notifications.booking_confirmed if confirmed else notifications.refund_needed,
            booking_id,
        )
    return {"ok": True}


async def _slot_is_free(db: DB, booking: Booking) -> bool:
    """El horario de una reserva vencida no pasó ni fue ocupado desde Gestión.

    Los choques con otros turnos de la app los detecta la restricción de la base.
    """
    if booking.starts_at <= datetime.now(UTC):
        return False
    # Mismo lock que al reservar y al recibir bloqueos de Gestión.
    await db.execute(select(Staff.id).where(Staff.id == booking.staff_id).with_for_update())
    return not await gestion.blocked(
        db, booking.salon_id, booking.staff_id, booking.starts_at, booking.ends_at
    )


async def apply_payment(db: DB, salon_id: uuid.UUID, data: dict) -> tuple[uuid.UUID, bool] | None:
    """Aplica el estado del pago. Si hay algo nuevo que avisar devuelve (turno, confirmado);
    confirmado=False significa que el salón debe devolver la seña."""
    try:
        booking_id = uuid.UUID(str(data.get("external_reference", "")))
    except ValueError:
        return None
    booking = await db.scalar(
        select(Booking)
        .where(Booking.id == booking_id, Booking.salon_id == salon_id)
        .with_for_update()
    )
    if booking is None:
        return None
    mp_id = str(data.get("id"))
    new_status = MP_STATUS.get(data.get("status", ""), PaymentStatus.pending)
    payment = await db.scalar(select(Payment).where(Payment.provider_payment_id == mp_id))
    if payment is None:
        payment = await db.scalar(
            select(Payment)
            .where(Payment.booking_id == booking.id, Payment.provider_payment_id.is_(None))
            .order_by(Payment.created_at.desc())
        ) or Payment(booking_id=booking.id, amount_cents=booking.deposit_cents)
        payment.provider_payment_id = mp_id
        db.add(payment)
    payment.raw = {k: data.get(k) for k in ("id", "status", "status_detail", "transaction_amount")}
    was_refund = payment.status == PaymentStatus.refund_needed
    payment.status = new_status

    await db.flush()

    if new_status != PaymentStatus.approved:
        await db.commit()
        return None
    was_confirmed = booking.status == BookingStatus.confirmed
    if booking.status == BookingStatus.pending_deposit:
        booking.status = BookingStatus.confirmed
        booking.hold_expires_at = None
    elif booking.status == BookingStatus.cancelled:
        released_by_system = bool(
            booking.hold_expires_at
            and booking.cancelled_at
            and booking.cancelled_at >= booking.hold_expires_at
        )
        if not released_by_system or not await _slot_is_free(db, booking):
            payment.status = PaymentStatus.refund_needed
        else:
            # La reserva venció antes de acreditarse el pago: se reactiva si sigue libre.
            try:
                async with db.begin_nested():
                    booking.status = BookingStatus.confirmed
                    booking.cancelled_at = None
                    await db.flush()
                booking.hold_expires_at = None
            except IntegrityError:
                await db.refresh(booking)
                payment.status = PaymentStatus.refund_needed
    if not was_confirmed and booking.status == BookingStatus.confirmed:
        await gestion.enqueue(db, booking)
    await db.commit()
    if not was_confirmed and booking.status == BookingStatus.confirmed:
        return booking.id, True
    if payment.status == PaymentStatus.refund_needed and not was_refund:
        return booking.id, False
    return None
