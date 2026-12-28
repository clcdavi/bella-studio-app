from functools import lru_cache
from typing import Literal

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
    deposit_hold_minutes: int = 30
    # Sin Mercado Pago la seña se coordina a mano: el salón necesita más tiempo.
    manual_deposit_hold_hours: int = 24
    slot_step_minutes: int = 15
    # Topes por clienta, para que nadie acapare la agenda.
    max_pending_deposits: int = 3
    max_active_bookings: int = 8
    # Intentos por ventana de 15 minutos (login) y por hora (registro).
    login_attempts_per_device: int = 10
    login_attempts_per_email: int = 100
    login_attempts_per_ip: int = 100
    registrations_per_ip: int = 30
    # Pedidos de código para recuperar la contraseña: por 15 minutos (dispositivo) y por hora.
    reset_codes_per_device: int = 3
    reset_codes_per_email: int = 10
    reset_codes_per_ip: int = 30
    # Archivos subidos (fotos). En beta: disco local servido en /media.
    media_dir: str = "media"
    public_base_url: str = "http://localhost:8000"
    max_upload_mb: int = 8
    # Clave para cifrar tokens de terceros (Mercado Pago). Vacía = derivada de jwt_secret.
    data_encryption_key: str = ""

    # Mercado Pago (modelo marketplace: cada salón vincula su cuenta por OAuth).
    mp_client_id: str = ""
    mp_client_secret: str = ""
    mp_webhook_secret: str = ""
    mp_marketplace_fee_percent: float = 0.0
    mp_api_url: str = "https://api.mercadopago.com"
    mp_auth_url: str = "https://auth.mercadopago.com/authorization"
    # True = un salón nuevo no se ve hasta que administración lo aprueba.
    require_salon_approval: bool = False
    # Suscripción mensual fija por salón. Se activa al cargar precio y token: el cobro va a la
    # cuenta de Mercado Pago de la plataforma, no a la del salón.
    subscription_price_cents: int = 0
    subscription_trial_days: int = 30
    # Con la suscripción activa, días que el salón sigue visible si un cobro se demora o falla.
    subscription_grace_days: int = 7
    mp_platform_access_token: str = ""
    # Web de la app, para volver después de suscribirse.
    web_base_url: str = "http://localhost:8081"
    # Pantalla de Bella Studio Gestión que confirma la conexión con un toque.
    gestion_connect_url: str = (
        "https://bellastudio.pedidosrf.com/configuracion/marketplace/conectar"
    )
    # Gestión manda nombre, precio y duración. Apagado hasta avisar a los salones: cambia
    # precios a la vista.
    gestion_catalog_enabled: bool = False
    # Pedidos de conexión por IP cada 15 minutos. Holgado: todos llegan del servidor de Gestión.
    connect_attempts_per_ip: int = 60
    # Notificaciones push (Expo). Vacío = no se envían.
    expo_push_url: str = "https://exp.host/--/api/v2/push/send"
    push_enabled: bool = True
    reminder_hours_before: int = 24

    # Emails (recuperar contraseña) por SMTP. Sin host o remitente = desactivados.
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_security: Literal["ssl", "starttls", "none"] = "ssl"
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""

    # Deep link para volver a la app después de pagar.
    app_scheme: str = "bellastudio"

    @property
    def mail_enabled(self) -> bool:
        return bool(self.smtp_host and self.mail_from)

    @property
    def subscriptions_enabled(self) -> bool:
        return bool(self.subscription_price_cents > 0 and self.mp_platform_access_token)

    @property
    def mp_enabled(self) -> bool:
        return bool(self.mp_client_id and self.mp_client_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()
