import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import Salon, User, UserRole
from app.security import decode_access_token

DB = Annotated[AsyncSession, Depends(get_db)]
_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    db: DB, creds: HTTPAuthorizationCredentials | None = Depends(_bearer)
) -> User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No autenticado")
    claims = decode_access_token(creds.credentials)
    user = await db.get(User, claims[0]) if claims else None
    if user is None or not user.is_active or user.token_version != claims[1]:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token inválido")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_current_owner(user: CurrentUser) -> User:
    if user.role not in (UserRole.owner, UserRole.admin):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Solo dueños de salón")
    return user


CurrentOwner = Annotated[User, Depends(get_current_owner)]


async def get_current_admin(user: CurrentUser) -> User:
    if user.role != UserRole.admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Solo administración")
    return user


CurrentAdmin = Annotated[User, Depends(get_current_admin)]


async def get_owned_salon(salon_id: uuid.UUID, owner: CurrentOwner, db: DB) -> Salon:
    salon = await db.scalar(select(Salon).where(Salon.id == salon_id))
    if salon is None or (salon.owner_id != owner.id and owner.role != UserRole.admin):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Salón no encontrado")
    return salon


OwnedSalon = Annotated[Salon, Depends(get_owned_salon)]
