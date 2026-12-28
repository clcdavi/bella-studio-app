from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.deps import DB, CurrentUser
from app.models import PushToken, User, UserRole
from app.schemas import (
    DeleteAccountIn,
    ForgotPasswordIn,
    LoginIn,
    RegisterIn,
    ResetPasswordIn,
    TokenOut,
    UserOut,
)
from app.security import create_access_token, hash_password, verify_password
from app.services import accounts, notifications, ratelimit

router = APIRouter(prefix="/auth", tags=["auth"])

LOGIN_WINDOW = timedelta(minutes=15)
REGISTER_WINDOW = timedelta(hours=1)
RESET_WINDOW = timedelta(hours=1)


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
async def register(data: RegisterIn, db: DB, request: Request) -> TokenOut:
    await ratelimit.hit(
        db,
        ratelimit.make_key("register-ip", ratelimit.client_ip(request)),
        get_settings().registrations_per_ip,
        REGISTER_WINDOW,
    )
    user = User(
        email=data.email.lower(),
        password_hash=hash_password(data.password),
        full_name=data.full_name,
        phone=data.phone,
        role=data.role,
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Ese email ya tiene cuenta. Ingresá con tu contraseña"
        ) from None
    return TokenOut(access_token=create_access_token(user.id, user.token_version))


@router.post("/login", response_model=TokenOut)
async def login(data: LoginIn, db: DB, request: Request) -> TokenOut:
    s = get_settings()
    ip, email = ratelimit.client_ip(request), data.email.lower()
    # El límite estricto es por email + IP: así un tercero no puede bloquear una cuenta ajena.
    by_device = ratelimit.make_key("login-device", email, ip)
    by_email = ratelimit.make_key("login-email", email)
    by_ip = ratelimit.make_key("login-ip", ip)
    await ratelimit.hit(db, by_device, s.login_attempts_per_device, LOGIN_WINDOW)
    await ratelimit.hit(db, by_ip, s.login_attempts_per_ip, LOGIN_WINDOW)
    await ratelimit.hit(db, by_email, s.login_attempts_per_email, LOGIN_WINDOW)
    user = await db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None or not user.is_active or not verify_password(data.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email o contraseña incorrectos")
    await ratelimit.reset(db, by_device, by_email)
    return TokenOut(access_token=create_access_token(user.id, user.token_version))


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user


@router.post("/me/owner", response_model=UserOut)
async def become_owner(user: CurrentUser, db: DB) -> User:
    """Una clienta suma su salón con la misma cuenta. Conserva sus turnos y puede reservar."""
    if user.role == UserRole.client:
        user.role = UserRole.owner
        await db.commit()
    return user


@router.post("/password/forgot", status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(
    data: ForgotPasswordIn, db: DB, request: Request, background: BackgroundTasks
) -> dict[str, str]:
    """Manda un código por email. Responde igual exista o no la cuenta."""
    s = get_settings()
    if not s.mail_enabled:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Todavía no podemos enviar emails. Probá más tarde"
        )
    ip, email = ratelimit.client_ip(request), data.email.lower()
    by_device = ratelimit.make_key("forgot-device", email, ip)
    await ratelimit.hit(db, by_device, s.reset_codes_per_device, LOGIN_WINDOW)
    by_ip = ratelimit.make_key("forgot-ip", ip)
    await ratelimit.hit(db, by_ip, s.reset_codes_per_ip, RESET_WINDOW)
    by_email = ratelimit.make_key("forgot-email", email)
    await ratelimit.hit(db, by_email, s.reset_codes_per_email, RESET_WINDOW)
    background.add_task(accounts.send_reset_code, email)
    return {"detail": "Si la cuenta existe, te enviamos un código"}


@router.post("/password/reset", response_model=TokenOut)
async def reset_password(data: ResetPasswordIn, db: DB, request: Request) -> TokenOut:
    """Cambia la contraseña con el código, cierra las demás sesiones y abre una nueva."""
    ip, email = ratelimit.client_ip(request), data.email.lower()
    by_ip = ratelimit.make_key("reset-ip", ip)
    await ratelimit.hit(db, by_ip, get_settings().login_attempts_per_ip, LOGIN_WINDOW)
    user = await accounts.reset_password(db, email, data.code, data.password)
    if user is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Código incorrecto o vencido")
    await ratelimit.reset(
        db,
        ratelimit.make_key("login-device", email, ip),
        ratelimit.make_key("login-email", email),
    )
    return TokenOut(access_token=create_access_token(user.id, user.token_version))


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_me(
    data: DeleteAccountIn, user: CurrentUser, db: DB, background: BackgroundTasks
) -> None:
    """Elimina la cuenta: borra los datos personales y cancela los turnos futuros."""
    key = ratelimit.make_key("delete-account", str(user.id))
    await ratelimit.hit(db, key, get_settings().login_attempts_per_device, LOGIN_WINDOW)
    if not verify_password(data.password, user.password_hash):
        # 403 y no 401: la sesión sigue siendo válida.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Contraseña incorrecta")
    deleted = await accounts.delete_account(db, user.id)
    await ratelimit.reset(db, key)
    for booking_id, refund in deleted.cancelled:
        background.add_task(notifications.booking_cancelled, booking_id, True)
        if refund:
            background.add_task(notifications.refund_needed, booking_id)
    background.add_task(accounts.remove_media, deleted.salon_ids)


class PushTokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200, pattern=r"^ExponentPushToken\[.+\]$")
    platform: str | None = Field(default=None, max_length=20)


@router.post("/push-tokens", status_code=status.HTTP_204_NO_CONTENT)
async def register_push_token(data: PushTokenIn, user: CurrentUser, db: DB) -> None:
    existing = await db.scalar(select(PushToken).where(PushToken.token == data.token))
    if existing:
        existing.user_id = user.id  # el dispositivo cambió de cuenta
        existing.platform = data.platform
    else:
        db.add(PushToken(user_id=user.id, token=data.token, platform=data.platform))
    await db.commit()


@router.delete("/push-tokens", status_code=status.HTTP_204_NO_CONTENT)
async def remove_push_token(data: PushTokenIn, user: CurrentUser, db: DB) -> None:
    await db.execute(
        delete(PushToken).where(PushToken.token == data.token, PushToken.user_id == user.id)
    )
    await db.commit()
