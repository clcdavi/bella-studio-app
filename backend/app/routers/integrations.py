"""Integración con Bella Studio Gestión.

Dos superficies:
- `/owner/salons/{id}/gestion`: el dueño vincula, rota claves y configura el webhook.
- `/integrations/gestion/*`: API que consume Gestión con la clave del salón. Para obtenerla,
  `/connect` canjea el código de un solo uso que la dueña crea desde el panel.
"""

import ipaddress
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import urlencode, urlparse

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.deps import DB, OwnedSalon
from app.models import (
    ACTIVE_BOOKING_STATUSES,
    OWN_BLOCK_PREFIX,
    Booking,
    BookingStatus,
    GestionIntegration,
    OutboxEvent,
    Salon,
    Service,
    Staff,
    StaffBlock,
    User,
)
from app.routers.loyalty import list_pending, mark_delivered
from app.routers.owner import ALLOWED_TRANSITIONS
from app.schemas import MAX_PRICE_CENTS, OwnerRewardOut
from app.services import bookings as booking_rules
from app.services import gestion, loyalty, notifications, ratelimit
from app.services.availability import active_booking_clause
from app.services.media import InvalidImage, save_image

router = APIRouter(tags=["integración gestión"])
_bearer = HTTPBearer(auto_error=False)
MAX_BLOCK = timedelta(days=7)


# ---------- Esquemas ----------
class IntegrationIn(BaseModel):
    webhook_url: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None


class IntegrationOut(BaseModel):
    linked: bool
    api_key_prefix: str | None = None
    webhook_url: str | None = None
    is_active: bool = False
    last_used_at: datetime | None = None
    last_delivery_at: datetime | None = None
    last_error: str | None = None
    pending_events: int = 0
    catalog_enabled: bool = False  # Gestión manda servicios y precios


class CredentialsOut(IntegrationOut):
    api_key: str
    webhook_secret: str


class BlockIn(BaseModel):
    starts_at: datetime
    ends_at: datetime
    staff_ref: str | None = Field(default=None, max_length=64)
    staff_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _check(self) -> "BlockIn":
        if self.starts_at.tzinfo is None or self.ends_at.tzinfo is None:
            raise ValueError("Las fechas deben incluir zona horaria")
        if self.ends_at <= self.starts_at:
            raise ValueError("Fin debe ser posterior al inicio")
        if self.ends_at - self.starts_at > MAX_BLOCK:
            raise ValueError("Un bloqueo no puede durar más de 7 días")
        return self


class BlockOut(BaseModel):
    id: uuid.UUID
    external_id: str
    staff_id: uuid.UUID | None
    starts_at: datetime
    ends_at: datetime
    note: str | None
    conflicts: list[uuid.UUID] = []


class StaffRefIn(BaseModel):
    external_ref: str | None = Field(default=None, min_length=1, max_length=64)


class CreditIn(BaseModel):
    kind: Literal["pesos", "percent"]
    amount: int = Field(ge=0, le=2_000_000_000)

    @model_validator(mode="after")
    def _check(self) -> "CreditIn":
        if self.kind == "percent" and self.amount > 100_00:
            raise ValueError("El porcentaje no puede pasar de 100")
        return self


class LoyaltyIn(BaseModel):
    visit_ref: str | None = Field(default=None, min_length=1, max_length=64)
    credit: CreditIn | None = None


class CardSettingsIn(BaseModel):
    enabled: bool | None = None
    prize: str | None = Field(default=None, max_length=120)
    clear_art: bool = False


class CardSettingsOut(BaseModel):
    salon_name: str
    enabled: bool
    prize: str | None
    art_url: str | None
    pending: list[OwnerRewardOut]


class ExternalStatusIn(BaseModel):
    status: BookingStatus


class ConnectLinkOut(BaseModel):
    url: str
    expires_at: datetime


class ConnectCodeIn(BaseModel):
    code: str = Field(max_length=200)


class ConnectIn(ConnectCodeIn):
    webhook_url: str = Field(max_length=500)


class ConnectOut(BaseModel):
    api_key: str
    webhook_secret: str


class CollectedIn(BaseModel):
    collected_cents: int = Field(ge=0, le=MAX_PRICE_CENTS)
    settled: bool


class AccessIn(BaseModel):
    # Obligatorio: null es «sin límite», no «sin cambios».
    access_until: AwareDatetime | None


class CatalogItem(BaseModel):
    external_ref: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    is_active: bool

    @field_validator("name")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = " ".join(v.split())[:120]
        if not v:
            raise ValueError("Falta el nombre")
        return v


class CatalogService(CatalogItem):
    duration_minutes: int = Field(gt=0, le=1440)
    price_cents: int = Field(ge=0, le=MAX_PRICE_CENTS)


class CatalogIn(BaseModel):
    services: list[CatalogService] = Field(max_length=1000)
    staff: list[CatalogItem] = Field(max_length=500)

    @field_validator("services", "staff")
    @classmethod
    def _unique(cls, v: list[CatalogItem]) -> list[CatalogItem]:
        if len({i.external_ref for i in v}) != len(v):
            raise ValueError("Hay un external_ref repetido")
        return v


# ---------- Helpers ----------
def _validate_webhook_url(url: str) -> str:
    parsed = urlparse(url)
    production = get_settings().environment == "production"
    allowed = {"https"} if production else {"https", "http"}
    if parsed.scheme not in allowed or not parsed.hostname:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "URL de webhook inválida")
    if production:
        host = parsed.hostname
        try:
            ip = ipaddress.ip_address(host)
            private = ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
        except ValueError:
            private = host == "localhost" or host.endswith((".local", ".internal"))
        if private:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "El webhook debe ser una URL pública"
            )
    return url


async def _status_out(db: DB, integration: GestionIntegration | None) -> IntegrationOut:
    if integration is None:
        return IntegrationOut(linked=False, catalog_enabled=get_settings().gestion_catalog_enabled)
    pending = await db.scalar(
        select(func.count(OutboxEvent.id)).where(
            OutboxEvent.salon_id == integration.salon_id, OutboxEvent.delivered_at.is_(None)
        )
    )
    return IntegrationOut(
        linked=True,
        api_key_prefix=integration.api_key_prefix,
        webhook_url=integration.webhook_url,
        is_active=integration.is_active,
        last_used_at=integration.last_used_at,
        last_delivery_at=integration.last_delivery_at,
        last_error=integration.last_error,
        pending_events=pending or 0,
        catalog_enabled=get_settings().gestion_catalog_enabled,
    )


async def _integration_of(db: DB, salon: Salon) -> GestionIntegration | None:
    return await db.scalar(
        select(GestionIntegration).where(GestionIntegration.salon_id == salon.id)
    )


# ---------- Panel del dueño ----------
@router.get("/owner/salons/{salon_id}/gestion", response_model=IntegrationOut)
async def integration_status(salon: OwnedSalon, db: DB) -> IntegrationOut:
    return await _status_out(db, await _integration_of(db, salon))


@router.post("/owner/salons/{salon_id}/gestion", response_model=CredentialsOut)
async def link_or_rotate(salon: OwnedSalon, db: DB, data: IntegrationIn | None = None):
    """Crea la vinculación o rota las claves. Las claves se muestran solo esta vez."""
    integration = await _integration_of(db, salon)
    if integration is None:
        integration = GestionIntegration(salon_id=salon.id, is_active=True)
        db.add(integration)
    api_key, secret = gestion.new_credentials()
    gestion.apply_credentials(integration, api_key, secret)
    if data and data.webhook_url:
        integration.webhook_url = _validate_webhook_url(data.webhook_url)
    await db.commit()
    out = await _status_out(db, integration)
    return CredentialsOut(**out.model_dump(), api_key=api_key, webhook_secret=secret)


@router.patch("/owner/salons/{salon_id}/gestion", response_model=IntegrationOut)
async def update_integration(data: IntegrationIn, salon: OwnedSalon, db: DB) -> IntegrationOut:
    integration = await _integration_of(db, salon)
    if integration is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gestión no vinculada")
    if "webhook_url" in data.model_fields_set:
        integration.webhook_url = (
            _validate_webhook_url(data.webhook_url) if data.webhook_url else None
        )
    if data.is_active is not None:
        integration.is_active = data.is_active
    await db.commit()
    return await _status_out(db, integration)


@router.delete("/owner/salons/{salon_id}/gestion", status_code=status.HTTP_204_NO_CONTENT)
async def unlink(salon: OwnedSalon, db: DB) -> Response:
    """Desvincula y borra los bloqueos importados, para no dejar horarios congelados.
    Los que cargó la dueña en la Agenda se conservan."""
    await db.execute(
        delete(StaffBlock).where(
            StaffBlock.salon_id == salon.id,
            ~StaffBlock.external_id.startswith(OWN_BLOCK_PREFIX),
        )
    )
    await db.execute(
        delete(OutboxEvent).where(
            OutboxEvent.salon_id == salon.id, OutboxEvent.delivered_at.is_(None)
        )
    )
    await db.execute(delete(GestionIntegration).where(GestionIntegration.salon_id == salon.id))
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/owner/salons/{salon_id}/gestion/connect", response_model=ConnectLinkOut)
async def start_connect(salon: OwnedSalon, db: DB) -> ConnectLinkOut:
    """Enlace para confirmar la conexión en Gestión. Vence en 10 minutos y sirve una vez."""
    code, expires_at = await gestion.new_connect_code(db, salon.id)
    await db.commit()
    url = f"{get_settings().gestion_connect_url}?{urlencode({'code': code})}"
    return ConnectLinkOut(url=url, expires_at=expires_at)


# ---------- Conexión con un toque (la llama Gestión, todavía sin clave) ----------
INVALID_CODE = "El código venció o ya se usó. Volvé a tocar Conectar en la app."


async def _limit_connect(request: Request, db: DB) -> None:
    await ratelimit.hit(
        db,
        ratelimit.make_key("gestion-connect", ratelimit.client_ip(request)),
        get_settings().connect_attempts_per_ip,
        timedelta(minutes=15),
    )


def _mask_email(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}***@{domain}"


@router.post("/integrations/gestion/connect/preview", dependencies=[Depends(_limit_connect)])
async def preview_connect(data: ConnectCodeIn, db: DB) -> dict:
    """Qué salón se va a conectar. No gasta el código."""
    salon_id = await gestion.peek_connect_code(db, data.code)
    if salon_id is None:
        raise HTTPException(status.HTTP_410_GONE, INVALID_CODE)
    name, email = (
        await db.execute(
            select(Salon.name, User.email)
            .join(User, User.id == Salon.owner_id)
            .where(Salon.id == salon_id)
        )
    ).one()
    return {"salon": {"name": name}, "owner_email": _mask_email(email)}


@router.post(
    "/integrations/gestion/connect",
    response_model=ConnectOut,
    dependencies=[Depends(_limit_connect)],
)
async def finish_connect(data: ConnectIn, db: DB) -> ConnectOut:
    """Canjea el código por las claves. Si el salón ya estaba conectado, las rota."""
    webhook_url = _validate_webhook_url(data.webhook_url)  # antes de gastar el código
    salon_id = await gestion.use_connect_code(db, data.code)
    if salon_id is None:
        raise HTTPException(status.HTTP_410_GONE, INVALID_CODE)
    integration = await db.scalar(
        select(GestionIntegration).where(GestionIntegration.salon_id == salon_id)
    )
    if integration is None:
        integration = GestionIntegration(salon_id=salon_id)
        db.add(integration)
    api_key, secret = gestion.new_credentials()
    gestion.apply_credentials(integration, api_key, secret)
    integration.webhook_url = webhook_url
    integration.is_active = True
    integration.last_error = None
    await db.commit()
    return ConnectOut(api_key=api_key, webhook_secret=secret)


# ---------- API para Gestión ----------
async def get_integration(
    db: DB, creds: HTTPAuthorizationCredentials | None = Depends(_bearer)
) -> GestionIntegration:
    if creds is None or not creds.credentials.startswith(gestion.API_KEY_PREFIX):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Clave de integración requerida")
    integration = await db.scalar(
        select(GestionIntegration).where(
            GestionIntegration.api_key_hash == gestion.hash_key(creds.credentials)
        )
    )
    if integration is None or not integration.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Clave de integración inválida")
    now = datetime.now(UTC)
    if integration.last_used_at is None or now - integration.last_used_at > timedelta(minutes=1):
        integration.last_used_at = now
        await db.commit()
    return integration


Integration = Annotated[GestionIntegration, Depends(get_integration)]
API = "/integrations/gestion"


@router.get(f"{API}/me")
async def whoami(integration: Integration, db: DB) -> dict:
    salon = await db.get(Salon, integration.salon_id)
    staff = await db.scalars(
        select(Staff).where(Staff.salon_id == integration.salon_id).order_by(Staff.name)
    )
    services = await db.scalars(
        select(Service).where(Service.salon_id == integration.salon_id).order_by(Service.name)
    )
    return {
        "salon": {
            "id": str(salon.id),
            "name": salon.name,
            "slug": salon.slug,
            "timezone": salon.timezone,
        },
        "staff": [
            {
                "id": str(s.id),
                "name": s.name,
                "external_ref": s.external_ref,
                "is_active": s.is_active,
            }
            for s in staff
        ],
        "services": [
            {
                "id": str(s.id),
                "name": s.name,
                "duration_minutes": s.duration_minutes,
                "price_cents": s.price_cents,
                "external_ref": s.external_ref,
                "is_active": s.is_active,
            }
            for s in services
        ],
    }


@router.put(f"{API}/staff/{{staff_id}}/external-ref")
async def map_staff(staff_id: uuid.UUID, data: StaffRefIn, integration: Integration, db: DB):
    member = await db.scalar(
        select(Staff).where(Staff.id == staff_id, Staff.salon_id == integration.salon_id)
    )
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profesional no encontrada")
    if data.external_ref:
        taken = await db.scalar(
            select(Staff.id).where(
                Staff.salon_id == integration.salon_id,
                Staff.external_ref == data.external_ref,
                Staff.id != member.id,
            )
        )
        if taken:
            raise HTTPException(status.HTTP_409_CONFLICT, "Ese id ya está vinculado a otra")
    member.external_ref = data.external_ref
    await db.commit()
    return {"id": str(member.id), "external_ref": member.external_ref}


def _match(
    rows: list, items: list[CatalogItem]
) -> list[tuple[CatalogItem, Service | Staff | None]]:
    """Une por `external_ref`; lo que todavía no lo tiene, por nombre sin distinguir mayúsculas."""
    by_ref = {r.external_ref: r for r in rows if r.external_ref}
    by_name: dict[str, list] = {}
    # Con nombres repetidos se une primero el que está a la vista.
    for r in sorted(rows, key=lambda r: not r.is_active):
        if not r.external_ref:
            by_name.setdefault(" ".join(r.name.split()).casefold(), []).append(r)
    out = []
    for item in items:
        row = by_ref.get(item.external_ref)
        if row is None and (same := by_name.get(item.name.casefold())):
            row = same.pop(0)
        out.append((item, row))
    return out


@router.put(f"{API}/catalog")
async def sync_catalog(data: CatalogIn, integration: Integration, db: DB) -> dict:
    """Copia servicios y profesionales de Gestión. Idempotente.

    Lo nuevo se crea oculto y nada se publica solo: la dueña completa foto, categoría y quién
    lo hace. Lo que no viene en la lista no se toca.
    """
    if not get_settings().gestion_catalog_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Catálogo todavía no disponible")
    salon_id = integration.salon_id
    # De a un catálogo por salón. NO KEY: no frena las reservas en curso.
    await db.execute(select(Salon.id).where(Salon.id == salon_id).with_for_update(key_share=True))
    created = {"services": 0, "staff": 0}
    for model, items in ((Service, data.services), (Staff, data.staff)):
        rows = list(await db.scalars(select(model).where(model.salon_id == salon_id)))
        for item, row in _match(rows, items):
            values = item.model_dump(exclude={"is_active"})
            if row is None:
                db.add(model(salon_id=salon_id, is_active=False, **values))
                created["services" if model is Service else "staff"] += 1
                continue
            for key, value in values.items():
                setattr(row, key, value)
            if not item.is_active:
                row.is_active = False
    await db.commit()
    return {"created": created}


@router.put(f"{API}/subscription")
async def set_access(data: AccessIn, integration: Integration, db: DB) -> dict:
    """Hasta cuándo vale el abono del salón, que se cobra en Gestión."""
    salon = await db.get(Salon, integration.salon_id)
    salon.gestion_access_until = data.access_until
    await db.commit()
    return {"access_until": data.access_until}


async def _resolve_staff(db: DB, salon_id: uuid.UUID, data: BlockIn) -> uuid.UUID | None:
    if data.staff_id:
        found = await db.scalar(
            select(Staff.id).where(Staff.id == data.staff_id, Staff.salon_id == salon_id)
        )
    elif data.staff_ref:
        found = await db.scalar(
            select(Staff.id).where(Staff.salon_id == salon_id, Staff.external_ref == data.staff_ref)
        )
    else:
        return None
    if found is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Profesional sin vincular")
    return found


def _reject_own_block(external_id: str) -> None:
    if external_id.startswith(OWN_BLOCK_PREFIX):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Id reservado para la app")


@router.get(f"{API}/blocks")
async def list_own_blocks(
    integration: Integration, db: DB, date_from: AwareDatetime = Query(alias="from")
) -> list[dict]:
    """Todos los horarios que ocupó la dueña en la app, sin paginar: Gestión borra los que no
    estén en la lista. No incluye los que envió Gestión."""
    rows = await db.execute(
        gestion.blocks_with_staff()
        .where(
            StaffBlock.salon_id == integration.salon_id,
            StaffBlock.external_id.startswith(OWN_BLOCK_PREFIX),
            StaffBlock.ends_at > date_from,
        )
        .order_by(StaffBlock.starts_at, StaffBlock.id)
    )
    return [gestion.block_payload(block, member) for block, member in rows]


@router.put(f"{API}/blocks/{{external_id}}", response_model=BlockOut)
async def upsert_block(
    external_id: Annotated[str, Path(min_length=1, max_length=64)],
    data: BlockIn,
    integration: Integration,
    db: DB,
) -> BlockOut:
    """Crea o actualiza un horario ocupado (idempotente por `external_id`).

    Gestión es la fuente de verdad de sus turnos: el bloqueo se guarda aunque pise un
    turno del marketplace, y esos turnos vuelven en `conflicts` para avisar al salón.
    """
    _reject_own_block(external_id)
    salon_id = integration.salon_id
    staff_id = await _resolve_staff(db, salon_id, data)
    # Mismo orden de bloqueo que al reservar: filas de staff, por id.
    lock = select(Staff.id).where(Staff.salon_id == salon_id)
    if staff_id:
        lock = lock.where(Staff.id == staff_id)
    await db.execute(lock.order_by(Staff.id).with_for_update())

    block = await db.scalar(
        select(StaffBlock).where(
            StaffBlock.salon_id == salon_id, StaffBlock.external_id == external_id
        )
    )
    if block is None:
        block = StaffBlock(salon_id=salon_id, external_id=external_id)
        db.add(block)
    block.staff_id = staff_id
    block.starts_at = data.starts_at.astimezone(UTC)
    block.ends_at = data.ends_at.astimezone(UTC)
    block.note = data.note

    now = datetime.now(UTC)
    conflict_q = select(Booking.id).where(
        Booking.salon_id == salon_id,
        Booking.status.in_(ACTIVE_BOOKING_STATUSES),
        active_booking_clause(now),
        Booking.starts_at < block.ends_at,
        Booking.ends_at > block.starts_at,
    )
    if staff_id:
        conflict_q = conflict_q.where(Booking.staff_id == staff_id)
    conflicts = list(await db.scalars(conflict_q))
    await db.commit()
    return BlockOut(
        id=block.id,
        external_id=block.external_id,
        staff_id=block.staff_id,
        starts_at=block.starts_at,
        ends_at=block.ends_at,
        note=block.note,
        conflicts=conflicts,
    )


@router.delete(f"{API}/blocks/{{external_id}}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_block(external_id: str, integration: Integration, db: DB) -> Response:
    _reject_own_block(external_id)
    await db.execute(
        delete(StaffBlock).where(
            StaffBlock.salon_id == integration.salon_id, StaffBlock.external_id == external_id
        )
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(f"{API}/bookings")
async def list_bookings(
    integration: Integration,
    db: DB,
    updated_since: datetime | None = None,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
    limit: int = Query(default=200, ge=1, le=500),
) -> list[dict]:
    """Para resincronizar si se perdieron webhooks."""
    stmt = select(Booking).where(Booking.salon_id == integration.salon_id)
    if updated_since:
        stmt = stmt.where(Booking.updated_at > updated_since)
    if date_from:
        stmt = stmt.where(Booking.ends_at > date_from)
    if date_to:
        stmt = stmt.where(Booking.starts_at < date_to)
    rows = await db.scalars(
        stmt.options(*gestion.PAYLOAD_LOAD).order_by(Booking.updated_at).limit(limit)
    )
    return [gestion.booking_payload(b) for b in rows]


@router.post(f"{API}/bookings/{{booking_id}}/status")
async def set_status_from_gestion(
    booking_id: uuid.UUID,
    data: ExternalStatusIn,
    integration: Integration,
    db: DB,
    background: BackgroundTasks,
) -> dict:
    """Gestión confirma un turno de la app (seña a mano) o lo marca realizado, ausente o
    cancelado."""
    if data.status == BookingStatus.pending_deposit:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Estado no permitido")
    booking = await db.scalar(
        select(Booking)
        .where(Booking.id == booking_id, Booking.salon_id == integration.salon_id)
        .options(selectinload(Booking.payments))
        .with_for_update()
    )
    if booking is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Turno no encontrado")
    if booking.status == data.status:
        return {"id": str(booking.id), "status": booking.status.value}
    if data.status not in ALLOWED_TRANSITIONS.get(booking.status, set()):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"No se puede pasar de {booking.status.value} a {data.status.value}",
        )
    refund = data.status == BookingStatus.cancelled and await booking_rules.cancel(db, booking)
    booking.status = data.status
    if data.status == BookingStatus.confirmed:
        booking.hold_expires_at = None  # si no, se cancelaría al vencer la seña
    granted = data.status == BookingStatus.completed and await loyalty.grant_booking(db, booking)
    await db.commit()
    if granted:
        background.add_task(notifications.scratch_ready, booking.id)
    if data.status == BookingStatus.confirmed:
        background.add_task(notifications.booking_confirmed, booking.id)
    if data.status == BookingStatus.cancelled:
        background.add_task(notifications.booking_cancelled, booking.id, False)
    if refund:
        background.add_task(notifications.refund_needed, booking.id)
    return {"id": str(booking.id), "status": booking.status.value}


@router.put(f"{API}/bookings/{{booking_id}}/collected")
async def set_collected(
    booking_id: uuid.UUID, data: CollectedIn, integration: Integration, db: DB
) -> dict:
    """Lo pagado por adelantado en el salón. Reemplaza el valor anterior: puede bajar.

    No cambia `updated_at` ni avisa a Gestión, que ya lo sabe: evita un ida y vuelta.
    """
    found = await db.scalar(
        update(Booking)
        .where(Booking.id == booking_id, Booking.salon_id == integration.salon_id)
        .values(
            collected_cents=data.collected_cents,
            settled=data.settled,
            updated_at=Booking.updated_at,
        )
        .returning(Booking.id)
    )
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Turno no encontrado")
    await db.commit()
    return {"id": str(booking_id), **data.model_dump()}


@router.put(f"{API}/bookings/{{booking_id}}/loyalty")
async def update_loyalty(
    booking_id: uuid.UUID,
    data: LoyaltyIn,
    integration: Integration,
    db: DB,
    background: BackgroundTasks,
) -> dict:
    """Visitas y saldo de una clienta que ya fue atendida por un turno de la app.

    La clienta se identifica por ese turno realizado, nunca por teléfono: el teléfono de
    la app no está verificado y serviría para ver el saldo de otra persona.
    """
    booking = await db.scalar(
        select(Booking).where(Booking.id == booking_id, Booking.salon_id == integration.salon_id)
    )
    if booking is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Turno no encontrado")
    if booking.status != BookingStatus.completed:
        raise HTTPException(status.HTTP_409_CONFLICT, "El turno todavía no fue realizado")
    granted = bool(data.visit_ref) and await loyalty.grant(
        db, booking.salon_id, booking.client_id, external_ref=data.visit_ref
    )
    if data.credit:
        await loyalty.set_credit(
            db, booking.salon_id, booking.client_id, data.credit.kind, data.credit.amount
        )
    await db.commit()
    if granted:
        background.add_task(notifications.scratch_ready, booking.id)
    return {"granted": granted}


# ---------- Tarjeta de premios: configuración desde Gestión ----------
async def _card_settings(db: DB, salon: Salon) -> CardSettingsOut:
    return CardSettingsOut(
        salon_name=salon.name,
        enabled=salon.loyalty_enabled,
        prize=salon.loyalty_prize,
        art_url=salon.loyalty_art_url,
        pending=await list_pending(db, salon.id),
    )


@router.get(f"{API}/card", response_model=CardSettingsOut)
async def card_settings(integration: Integration, db: DB) -> CardSettingsOut:
    return await _card_settings(db, await db.get(Salon, integration.salon_id))


@router.patch(f"{API}/card", response_model=CardSettingsOut)
async def update_card_settings(
    data: CardSettingsIn, integration: Integration, db: DB
) -> CardSettingsOut:
    salon = await db.get(Salon, integration.salon_id)
    if data.enabled is not None:
        salon.loyalty_enabled = data.enabled
    if "prize" in data.model_fields_set:
        salon.loyalty_prize = (data.prize or "").strip() or None
    if data.clear_art:
        salon.loyalty_art_url = None
    await db.commit()
    return await _card_settings(db, salon)


@router.post(f"{API}/card/art", response_model=CardSettingsOut)
async def upload_card_art(
    integration: Integration, db: DB, file: UploadFile = File(...)
) -> CardSettingsOut:
    """Fondo propio de la tarjeta (17:11, con el logo en la mitad de arriba)."""
    salon = await db.get(Salon, integration.salon_id)
    data = await file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    try:
        url = await run_in_threadpool(save_image, data, str(salon.id))
    except InvalidImage as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    salon.loyalty_art_url = url
    await db.commit()
    return await _card_settings(db, salon)


@router.post(f"{API}/card/rewards/{{reward_id}}/deliver", status_code=status.HTTP_204_NO_CONTENT)
async def deliver_from_gestion(reward_id: uuid.UUID, integration: Integration, db: DB) -> Response:
    await mark_delivered(db, integration.salon_id, reward_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
