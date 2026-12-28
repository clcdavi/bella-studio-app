import logging

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import DataError

from app.config import get_settings
from app.routers import (
    admin,
    auth,
    bookings,
    integrations,
    loyalty,
    owner,
    payments,
    public,
    subscriptions,
)
from app.services.media import media_root

log = logging.getLogger(__name__)
settings = get_settings()
if settings.environment == "production" and settings.jwt_secret == "cambiar-en-produccion":
    raise RuntimeError("JWT_SECRET sin configurar en producción")

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="API del marketplace Bella Studio: salones, servicios y turnos.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

API = "/api/v1"
app.include_router(auth.router, prefix=API)
app.include_router(public.router, prefix=API)
app.include_router(bookings.router, prefix=API)
app.include_router(owner.router, prefix=API)
app.include_router(loyalty.router, prefix=API)
app.include_router(payments.router, prefix=API)
app.include_router(admin.router, prefix=API)
app.include_router(subscriptions.router, prefix=API)
app.include_router(integrations.router, prefix=API)
app.mount("/media", StaticFiles(directory=media_root()), name="media")


@app.exception_handler(DataError)
async def invalid_data(request: Request, exc: DataError) -> JSONResponse:
    """Red de seguridad: un valor que la base no admite es error del pedido, no del servidor."""
    log.warning("Dato inválido en %s %s", request.method, request.url.path)
    return JSONResponse(
        {"detail": "Revisá los datos ingresados"}, status.HTTP_422_UNPROCESSABLE_CONTENT
    )


@app.get("/health", tags=["infra"])
async def health() -> dict[str, str]:
    return {"status": "ok"}
