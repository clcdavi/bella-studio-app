"""Panel del dueño de salón: perfil, visibilidad, servicios, fotos, staff, promos y agenda."""

import re
import unicodedata
import uuid
from datetime import datetime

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
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.deps import DB, CurrentOwner, OwnedSalon
from app.models import (
    Booking,
    BookingStatus,
    Promotion,
    Salon,
    Service,
    ServicePhoto,
    Staff,
    StaffSchedule,
)
from app.routers.bookings import DETAIL_LOAD
from app.schemas import (
    BookingDetailOut,
    BookingOut,
    BookingStatusIn,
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
from app.services import gestion, loyalty, notifications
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
    db.add(salon)
    await db.commit()
    return salon


@router.get("/salons/{salon_id}", response_model=SalonOwnerOut)
async def get_my_salon(salon: OwnedSalon) -> Salon:
    return salon


@router.patch("/salons/{salon_id}", response_model=SalonOwnerOut)
async def update_salon(data: SalonUpdate, salon: OwnedSalon, db: DB) -> Salon:
    changes = data.model_dump(exclude_unset=True)
    if changes.get("is_published"):
        has_service = await db.scalar(
            select(Service.id).where(Service.salon_id == salon.id, Service.is_active.is_(True))
        )
        if not has_service:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Cargá al menos un servicio activo antes de publicar",
            )
    for key, value in changes.items():
        setattr(salon, key, value)
    await db.commit()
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
async def list_services(salon: OwnedSalon, db: DB) -> list[Service]:
    return list(
        await db.scalars(
            select(Service)
            .where(Service.salon_id == salon.id)
            .options(selectinload(Service.photos))
            .order_by(Service.position, Service.name)
        )
    )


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
) -> Service:
    service = await _owned_service(db, salon, service_id)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(service, key, value)
    await db.commit()
    return await _owned_service(db, salon, service_id)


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
def _staff_out(member: Staff) -> StaffOwnerOut:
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
    return [_staff_out(m) for m in rows]


@router.post(
    "/salons/{salon_id}/staff", response_model=StaffOwnerOut, status_code=status.HTTP_201_CREATED
)
async def create_staff(data: StaffIn, salon: OwnedSalon, db: DB) -> StaffOwnerOut:
    member = Staff(salon_id=salon.id, name=data.name, services=[], schedule=[])
    await _apply_staff(db, salon, member, data)
    db.add(member)
    await db.commit()
    return _staff_out(await _owned_staff(db, salon, member.id))


@router.put("/salons/{salon_id}/staff/{staff_id}", response_model=StaffOwnerOut)
async def replace_staff(
    staff_id: uuid.UUID, data: StaffIn, salon: OwnedSalon, db: DB
) -> StaffOwnerOut:
    member = await _owned_staff(db, salon, staff_id)
    await _apply_staff(db, salon, member, data)
    await db.commit()
    return _staff_out(await _owned_staff(db, salon, staff_id))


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
        booking.hold_expires_at = None  # seña recibida (manual hasta integrar Mercado Pago)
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
