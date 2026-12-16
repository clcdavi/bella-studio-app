from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Bella Studio Marketplace"
    environment: str = "development"
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/bella"
    jwt_secret: str = "cambiar-en-produccion"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 24 * 7
    default_timezone: str = "America/Argentina/Buenos_Aires"
    currency: str = "ARS"
    cors_origins: list[str] = ["*"]
    # Minutos que se reserva un turno a la espera de la seña antes de liberarse.
    deposit_hold_minutes: int = 15
    slot_step_minutes: int = 15
    # Archivos subidos (fotos). En beta: disco local servido en /media.
    media_dir: str = "media"
    public_base_url: str = "http://localhost:8000"
    max_upload_mb: int = 8


@lru_cache
def get_settings() -> Settings:
    return Settings()
