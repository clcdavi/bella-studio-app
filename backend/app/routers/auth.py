from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.deps import DB, CurrentUser
from app.models import PushToken, User
from app.schemas import LoginIn, RegisterIn, TokenOut, UserOut
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
async def register(data: RegisterIn, db: DB) -> TokenOut:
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
        raise HTTPException(status.HTTP_409_CONFLICT, "Email ya registrado") from None
    return TokenOut(access_token=create_access_token(user.id))


@router.post("/login", response_model=TokenOut)
async def login(data: LoginIn, db: DB) -> TokenOut:
    user = await db.scalar(select(User).where(func.lower(User.email) == data.email.lower()))
    if user is None or not user.is_active or not verify_password(data.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email o contraseña incorrectos")
    return TokenOut(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user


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
