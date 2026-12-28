"""Da o quita permisos de administración a una cuenta que ya existe. Solo desde el servidor.

Uso: python -m app.admin EMAIL [--quitar]
"""

import asyncio
import sys

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import User, UserRole


async def set_admin(email: str, enabled: bool = True) -> str:
    async with SessionLocal() as db:
        user = await db.scalar(
            select(User).where(func.lower(User.email) == email.lower(), User.is_active.is_(True))
        )
        if user is None:
            return "No existe una cuenta activa con ese email"
        if enabled:
            user.role = UserRole.admin
        elif user.role == UserRole.admin:
            user.role = UserRole.owner
        await db.commit()
        return f"{user.email}: {user.role.value}"


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--quitar"]
    if len(args) != 1:
        sys.exit(__doc__)
    print(asyncio.run(set_admin(args[0], "--quitar" not in sys.argv)))
