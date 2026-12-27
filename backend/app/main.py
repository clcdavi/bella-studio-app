from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.routers import auth, bookings, integrations, loyalty, owner, payments, public
from app.services.media import media_root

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
app.include_router(integrations.router, prefix=API)
app.mount("/media", StaticFiles(directory=media_root()), name="media")


@app.get("/health", tags=["infra"])
async def health() -> dict[str, str]:
    return {"status": "ok"}
