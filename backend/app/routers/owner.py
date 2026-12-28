"""Panel del dueño de salón: perfil, visibilidad, servicios, fotos, staff, promos y agenda."""

import re
import unicodedata
import uuid
from datetime import UTC, datetime

from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.deps import DB, CurrentOwner, OwnedSalon
from app.models import (
    ACTIVE_BOOKING_STATUSES,
    OWN_BLOCK_PREFIX,
    Booking,
    BookingStatus,
    GestionIntegration,
    Promotion,
    ReviewStatus,
    Salon,
    Service,
    ServicePhoto,
    Staff,
    StaffBlock,
    StaffSchedule,
)
from app.routers.bookings import DETAIL_LOAD
from app.schemas import (
    BookingDetailOut,
    BookingOut,
    BookingStatusIn,
    OwnerBlockIn,
    OwnerBlockOut,
    PhotoIn,
    PhotoOut,
    PromotionIn,
    PromotionOut,
    SalonCreate,
    SalonOwnerOut,
    SalonUpdate,
    ScheduleBlock,
    ServiceIn,
    ServiceOwnerOut,
    ServiceUpdate,
    StaffIn,
    StaffOwnerOut,
    VisibilityIn,
)
from app.services import bookings as booking_rules
from app.services import gestion, loyalty, notifications, subscriptions
from app.services.availability import active_booking_clause
from app.services.media import InvalidImage, save_image

router = APIRouter(prefix="/owner", tags=["panel dueño"])

MAX_PHOTOS_PER_SERVICE = 10


def slugify(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return value[:70] or "salon"


async def unique_slug(db: DB, base: str) -> str:
    slug, n = base, 1
    while await db.scalar(select(Salon.id).where(Salon.slug == slug)):
        n += 1
        slug = f"{base}-{n}"
    return slug


# ---------- Salones ----------
@router.get("/salons", response_model=list[SalonOwnerOut])
async def my_salons(owner: CurrentOwner, db: DB) -> list[Salon]:
    return list(await db.scalars(select(Salon).where(Salon.owner_id == owner.id)))


@router.post("/salons", response_model=SalonOwnerOut, status_code=status.HTTP_201_CREATED)
async def create_salon(data: SalonCreate, owner: CurrentOwner, db: DB) -> Salon:
    fields = data.model_dump(exclude={"slug"})
    if data.slug and await db.scalar(select(Salon.id).where(Salon.slug == data.slug)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Slug en uso")
    slug = data.slug or await unique_slug(db, slugify(data.name))
    salon = Salon(owner_id=owner.id, slug=slug, **fields)
    if get_settings().require_salon_approval:
        salon.review_status = ReviewStatus.pending
    db.add(salon)
    await db.commit()
    return salon


@router.get("/salons/{salon_id}", response_model=SalonOwnerOut)
async def get_my_salon(salon: OwnedSalon) -> Salon:
    return salon


async def _check_publishable(db: DB, salon: Salon) -> None:
    """Un salón publicado tiene que poder recibir al menos un turno."""
    has_service = await db.scalar(
        select(Service.id).where(Service.salon_id == salon.id, Service.is_active.is_(True)).limit(1)
    )
    if not has_service:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Cargá al menos un servicio activo antes de publicar",
        )
    can_attend = await db.scalar(
        select(Staff.id)
        .where(
            Staff.salon_id == salon.id,
            Staff.is_active.is_(True),
            Staff.schedule.any(),
            Staff.services.any(Service.is_active.is_(True)),
        )
        .limit(1)
    )
    if not can_attend:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Cargá en Equipo al menos una profesional con horarios y servicios",
        )


@router.patch("/salons/{salon_id}", response_model=SalonOwnerOut)
async def update_salon(
    data: SalonUpdate, salon: OwnedSalon, db: DB, background: BackgroundTasks
) -> Salon:
    was_published = salon.is_published
    changes = data.model_dump(exclude_unset=True)
    if changes.get("is_published"):
        await _check_publishable(db, salon)
    for key, value in changes.items():
        setattr(salon, key, value)
    if salon.is_published:
        await db.flush()
        await subscriptions.start_trials(db, salon.id)
    await db.commit()
    if salon.is_published and not was_published and salon.review_status == ReviewStatus.pending:
        background.add_task(notifications.salon_waiting_review, salon.name)
    return salon


@router.put("/salons/{salon_id}/visibility", response_model=SalonOwnerOut)
async def update_visibility(data: VisibilityIn, salon: OwnedSalon, db: DB) -> Salon:
    salon.visibility = {**salon.visibility, **data.model_dump(exclude_none=True)}
    await db.commit()
    return salon


# ---------- Imágenes ----------
@router.post("/salons/{salon_id}/uploads", status_code=status.HTTP_201_CREATED)
async def upload_image(salon: OwnedSalon, file: UploadFile = File(...)) -> dict[str, str]:
    """Sube una imagen y devuelve su URL para usar en logo, portada, fotos o promos."""
    # Un byte de más alcanza para que save_image rechace, sin cargar archivos enormes.
    data = await file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    try:
        url = await run_in_threadpool(save_image, data, str(salon.id))
    except InvalidImage as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    return {"url": url}


# ---------- Servicios ----------
FROM_GESTION = "Se cambia en Gestión"


async def _linked(db: DB, salon: Salon) -> bool:
    """Gestión manda los nombres, precios y duraciones de este salón."""
    return get_settings().gestion_catalog_enabled and bool(
        await db.scalar(
            select(GestionIntegration.id).where(GestionIntegration.salon_id == salon.id)
        )
    )


def _service_out(service: Service, linked: bool) -> ServiceOwnerOut:
    out = ServiceOwnerOut.model_validate(service)
    out.from_gestion = linked and service.external_ref is not None
    return out


async def _owned_service(db: DB, salon: Salon, service_id: uuid.UUID) -> Service:
    service = await db.scalar(
        select(Service)
        .where(Service.id == service_id, Service.salon_id == salon.id)
        .options(selectinload(Service.photos))
    )
    if service is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Servicio no encontrado")
    return service


@router.get("/salons/{salon_id}/services", response_model=list[ServiceOwnerOut])
async def list_services(salon: OwnedSalon, db: DB) -> list[ServiceOwnerOut]:
    linked = await _linked(db, salon)
    rows = await db.scalars(
        select(Service)
        .where(Service.salon_id == salon.id)
        .options(selectinload(Service.photos))
        .order_by(Service.position, Service.name)
    )
    return [_service_out(s, linked) for s in rows]


@router.post(
    "/salons/{salon_id}/services",
    response_model=ServiceOwnerOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_service(data: ServiceIn, salon: OwnedSalon, db: DB) -> Service:
    service = Service(salon_id=salon.id, **data.model_dump())
    db.add(service)
    await db.commit()
    return await _owned_service(db, salon, service.id)


@router.patch("/salons/{salon_id}/services/{service_id}", response_model=ServiceOwnerOut)
async def update_service(
    service_id: uuid.UUID, data: ServiceUpdate, salon: OwnedSalon, db: DB
) -> ServiceOwnerOut:
    service = await _owned_service(db, salon, service_id)
    changes = data.model_dump(exclude_unset=True)
    linked = await _linked(db, salon)
    if linked and service.external_ref:
        for key in ("name", "price_cents", "duration_minutes"):
            if key in changes and changes[key] != getattr(service, key):
                raise HTTPException(status.HTTP_409_CONFLICT, FROM_GESTION)
    for key, value in changes.items():
        setattr(service, key, value)
    await db.commit()
    return _service_out(await _owned_service(db, salon, service_id), linked)


@router.delete("/salons/{salon_id}/services/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_service(service_id: uuid.UUID, salon: OwnedSalon, db: DB) -> Response:
    # Baja lógica: conserva el historial de turnos.
    service = await _owned_service(db, salon, service_id)
    service.is_active = False
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/salons/{salon_id}/services/{service_id}/photos",
    response_model=PhotoOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_photo(
    service_id: uuid.UUID, data: PhotoIn, salon: OwnedSalon, db: DB
) -> ServicePhoto:
    service = await _owned_service(db, salon, service_id)
    if len(service.photos) >= MAX_PHOTOS_PER_SERVICE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Máximo 10 fotos por servicio")
    photo = ServicePhoto(service_id=service.id, **data.model_dump())
    db.add(photo)
    await db.commit()
    return photo


@router.delete(
    "/salons/{salon_id}/services/{service_id}/photos/{photo_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_photo(
    service_id: uuid.UUID, photo_id: uuid.UUID, salon: OwnedSalon, db: DB
) -> Response:
    service = await _owned_service(db, salon, service_id)
    photo = next((p for p in service.photos if p.id == photo_id), None)
    if photo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Foto no encontrada")
    await db.delete(photo)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- Staff ----------
def _staff_out(member: Staff, linked: bool) -> StaffOwnerOut:
    return StaffOwnerOut(
        id=member.id,
        name=member.name,
        photo_url=member.photo_url,
        is_active=member.is_active,
        external_ref=member.external_ref,
        service_ids=[s.id for s in member.services],
        schedule=[
            ScheduleBlock(weekday=b.weekday, start_time=b.start_time, end_time=b.end_time)
            for b in sorted(member.schedule, key=lambda b: (b.weekday, b.start_time))
        ],
        from_gestion=linked and member.external_ref is not None,
    )


def _validate_schedule(blocks: list[ScheduleBlock]) -> None:
    by_day: dict[int, list[ScheduleBlock]] = {}
    for b in blocks:
        if b.end_time <= b.start_time:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Fin debe ser posterior al inicio"
            )
        by_day.setdefault(b.weekday, []).append(b)
    for day_blocks in by_day.values():
        day_blocks.sort(key=lambda b: b.start_time)
        for prev, cur in zip(day_blocks, day_blocks[1:], strict=False):
            if cur.start_time < prev.end_time:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, "Franjas superpuestas en el mismo día"
                )


async def _apply_staff(db: DB, salon: Salon, member: Staff, data: StaffIn) -> None:
    _validate_schedule(data.schedule)
    services = list(
        await db.scalars(
            select(Service).where(Service.id.in_(data.service_ids), Service.salon_id == salon.id)
        )
    )
    if len(services) != len(set(data.service_ids)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Servicio inválido")
    member.name = data.name
    member.photo_url = data.photo_url
    member.is_active = data.is_active
    if "external_ref" in data.model_fields_set:
        ref = (data.external_ref or "").strip() or None
        if ref:
            taken = await db.scalar(
                select(Staff.id).where(
                    Staff.salon_id == salon.id, Staff.external_ref == ref, Staff.id != member.id
                )
            )
            if taken:
                raise HTTPException(status.HTTP_409_CONFLICT, "Ese id de Gestión ya está en uso")
        member.external_ref = ref
    member.services = services
    member.schedule = [StaffSchedule(**b.model_dump()) for b in data.schedule]


async def _owned_staff(db: DB, salon: Salon, staff_id: uuid.UUID) -> Staff:
    member = await db.scalar(
        select(Staff)
        .where(Staff.id == staff_id, Staff.salon_id == salon.id)
        .options(selectinload(Staff.services), selectinload(Staff.schedule))
        .execution_options(populate_existing=True)
    )
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profesional no encontrada")
    return member


@router.get("/salons/{salon_id}/staff", response_model=list[StaffOwnerOut])
async def list_staff(salon: OwnedSalon, db: DB) -> list[StaffOwnerOut]:
    rows = await db.scalars(
        select(Staff)
        .where(Staff.salon_id == salon.id)
        .options(selectinload(Staff.services), selectinload(Staff.schedule))
        .order_by(Staff.name)
    )
    linked = await _linked(db, salon)
    return [_staff_out(m, linked) for m in rows]


@router.post(
    "/salons/{salon_id}/staff", response_model=StaffOwnerOut, status_code=status.HTTP_201_CREATED
)
async def create_staff(data: StaffIn, salon: OwnedSalon, db: DB) -> StaffOwnerOut:
    member = Staff(salon_id=salon.id, name=data.name, services=[], schedule=[])
    await _apply_staff(db, salon, member, data)
    db.add(member)
    await db.commit()
    return _staff_out(await _owned_staff(db, salon, member.id), await _linked(db, salon))


@router.put("/salons/{salon_id}/staff/{staff_id}", response_model=StaffOwnerOut)
async def replace_staff(
    staff_id: uuid.UUID, data: StaffIn, salon: OwnedSalon, db: DB
) -> StaffOwnerOut:
    member = await _owned_staff(db, salon, staff_id)
    linked = await _linked(db, salon)
    if linked and member.external_ref and data.name != member.name:
        raise HTTPException(status.HTTP_409_CONFLICT, FROM_GESTION)
    await _apply_staff(db, salon, member, data)
    await db.commit()
    return _staff_out(await _owned_staff(db, salon, staff_id), linked)


# ---------- Promos ----------
@router.get("/salons/{salon_id}/promotions", response_model=list[PromotionOut])
async def list_promotions(salon: OwnedSalon, db: DB) -> list[Promotion]:
    return list(
        await db.scalars(
            select(Promotion)
            .where(Promotion.salon_id == salon.id)
            .order_by(Promotion.created_at.desc())
        )
    )


async def _check_promo(db: DB, salon: Salon, data: PromotionIn) -> None:
    if data.starts_on and data.ends_on and data.ends_on < data.starts_on:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Fechas inválidas")
    if data.service_id and not await db.scalar(
        select(Service.id).where(Service.id == data.service_id, Service.salon_id == salon.id)
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Servicio inválido")


@router.post(
    "/salons/{salon_id}/promotions",
    response_model=PromotionOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_promotion(data: PromotionIn, salon: OwnedSalon, db: DB) -> Promotion:
    await _check_promo(db, salon, data)
    promo = Promotion(salon_id=salon.id, **data.model_dump())
    db.add(promo)
    await db.commit()
    return promo


@router.put("/salons/{salon_id}/promotions/{promo_id}", response_model=PromotionOut)
async def replace_promotion(
    promo_id: uuid.UUID, data: PromotionIn, salon: OwnedSalon, db: DB
) -> Promotion:
    promo = await db.scalar(
        select(Promotion).where(Promotion.id == promo_id, Promotion.salon_id == salon.id)
    )
    if promo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Promo no encontrada")
    await _check_promo(db, salon, data)
    for key, value in data.model_dump().items():
        setattr(promo, key, value)
    await db.commit()
    return promo


@router.delete("/salons/{salon_id}/promotions/{promo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_promotion(promo_id: uuid.UUID, salon: OwnedSalon, db: DB) -> Response:
    promo = await db.scalar(
        select(Promotion).where(Promotion.id == promo_id, Promotion.salon_id == salon.id)
    )
    if promo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Promo no encontrada")
    await db.delete(promo)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- Agenda ----------
ALLOWED_TRANSITIONS = {
    BookingStatus.pending_deposit: {BookingStatus.confirmed, BookingStatus.cancelled},
    BookingStatus.confirmed: {
        BookingStatus.cancelled,
        BookingStatus.completed,
        BookingStatus.no_show,
    },
}


@router.get("/salons/{salon_id}/bookings", response_model=list[BookingDetailOut])
async def list_bookings(
    salon: OwnedSalon,
    db: DB,
    date_from: datetime = Query(alias="from"),
    date_to: datetime = Query(alias="to"),
    staff_id: uuid.UUID | None = None,
) -> list[BookingDetailOut]:
    stmt = (
        select(Booking)
        .options(*DETAIL_LOAD)
        .where(
            Booking.salon_id == salon.id,
            Booking.starts_at < date_to,
            Booking.ends_at > date_from,
        )
    )
    if staff_id:
        stmt = stmt.where(Booking.staff_id == staff_id)
    rows = await db.scalars(stmt.order_by(Booking.starts_at).limit(500))
    return [BookingDetailOut.from_booking(b, include_client=True) for b in rows]


@router.patch("/salons/{salon_id}/bookings/{booking_id}", response_model=BookingOut)
async def set_booking_status(
    booking_id: uuid.UUID,
    data: BookingStatusIn,
    salon: OwnedSalon,
    db: DB,
    background: BackgroundTasks,
) -> Booking:
    booking = await db.scalar(
        select(Booking)
        .where(Booking.id == booking_id, Booking.salon_id == salon.id)
        .with_for_update()
    )
    if booking is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Turno no encontrado")
    if data.status not in ALLOWED_TRANSITIONS.get(booking.status, set()):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"No se puede pasar de {booking.status.value} a {data.status.value}",
        )
    if data.status == BookingStatus.cancelled:
        await booking_rules.cancel(db, booking)
    booking.status = data.status
    if data.status == BookingStatus.confirmed:
        booking.hold_expires_at = None
        # Seña recibida a mano: se descuenta de lo que falta. Gestión puede corregirla.
        booking.collected_cents = max(booking.collected_cents, booking.deposit_cents)
    granted = data.status == BookingStatus.completed and await loyalty.grant_booking(db, booking)
    await gestion.enqueue(db, booking)
    await db.commit()
    if granted:
        background.add_task(notifications.scratch_ready, booking.id)
    if data.status == BookingStatus.confirmed:
        background.add_task(notifications.booking_confirmed, booking.id)
    elif data.status == BookingStatus.cancelled:
        background.add_task(notifications.booking_cancelled, booking.id, False)
    return booking


# ---------- Horarios ocupados ----------
def _block_out(block: StaffBlock, staff_name: str | None) -> OwnerBlockOut:
    return OwnerBlockOut(
        id=block.id,
        staff_id=block.staff_id,
        staff_name=staff_name,
        starts_at=block.starts_at,
        ends_at=block.ends_at,
        note=block.note,
        from_gestion=not block.external_id.startswith(OWN_BLOCK_PREFIX),
    )


@router.get("/salons/{salon_id}/blocks", response_model=list[OwnerBlockOut])
async def list_blocks(
    salon: OwnedSalon,
    db: DB,
    date_from: datetime = Query(alias="from"),
    date_to: datetime = Query(alias="to"),
) -> list[OwnerBlockOut]:
    rows = await db.execute(
        select(StaffBlock, Staff.name)
        .outerjoin(Staff, Staff.id == StaffBlock.staff_id)
        .where(
            StaffBlock.salon_id == salon.id,
            StaffBlock.starts_at < date_to,
            StaffBlock.ends_at > date_from,
        )
        .order_by(StaffBlock.starts_at, StaffBlock.id)
        .limit(500)
    )
    return [_block_out(block, name) for block, name in rows]


@router.post(
    "/salons/{salon_id}/blocks", response_model=OwnerBlockOut, status_code=status.HTTP_201_CREATED
)
async def create_block(data: OwnerBlockIn, salon: OwnedSalon, db: DB) -> OwnerBlockOut:
    """Ocupa un horario: turno por teléfono, feriado o vacaciones."""
    # Mismo orden de bloqueo que al reservar y al recibir bloqueos de Gestión.
    lock = select(Staff).where(Staff.salon_id == salon.id).order_by(Staff.id).with_for_update()
    if data.staff_id:
        lock = lock.where(Staff.id == data.staff_id)
    staff = list(await db.scalars(lock))
    if data.staff_id and not staff:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Profesional inválida")

    starts_at, ends_at = data.starts_at.astimezone(UTC), data.ends_at.astimezone(UTC)
    bookings = select(Booking.id).where(
        Booking.salon_id == salon.id,
        Booking.status.in_(ACTIVE_BOOKING_STATUSES),
        active_booking_clause(datetime.now(UTC)),
        Booking.starts_at < ends_at,
        Booking.ends_at > starts_at,
    )
    blocks = select(StaffBlock.id).where(
        StaffBlock.salon_id == salon.id,
        StaffBlock.starts_at < ends_at,
        StaffBlock.ends_at > starts_at,
    )
    if data.staff_id:
        bookings = bookings.where(Booking.staff_id == data.staff_id)
        blocks = blocks.where(
            or_(StaffBlock.staff_id == data.staff_id, StaffBlock.staff_id.is_(None))
        )
    if await db.scalar(bookings.limit(1)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Hay turnos reservados en ese horario. Cancelalos primero o elegí otro",
        )
    if await db.scalar(blocks.limit(1)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Ese horario ya está ocupado en la Agenda")

    block = StaffBlock(
        salon_id=salon.id,
        staff_id=data.staff_id,
        external_id=f"{OWN_BLOCK_PREFIX}{uuid.uuid4().hex}",
        starts_at=starts_at,
        ends_at=ends_at,
        note=(data.note or "").strip() or None,
    )
    db.add(block)
    await db.flush()
    await gestion.enqueue_block(db, block, "block.updated")
    name = staff[0].name if data.staff_id else None
    await db.commit()
    return _block_out(block, name)


@router.delete("/salons/{salon_id}/blocks/{block_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_block(block_id: uuid.UUID, salon: OwnedSalon, db: DB) -> Response:
    block = await db.scalar(
        select(StaffBlock).where(StaffBlock.id == block_id, StaffBlock.salon_id == salon.id)
    )
    if block is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Horario no encontrado")
    if not block.external_id.startswith(OWN_BLOCK_PREFIX):
        raise HTTPException(status.HTTP_409_CONFLICT, "Este horario se libera desde Gestión")
    await gestion.enqueue_block(db, block, "block.deleted")
    await db.delete(block)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
