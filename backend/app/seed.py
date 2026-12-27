"""Datos de demo en San Fernando. Uso: python -m app.seed (solo desarrollo)."""

import asyncio
from datetime import time

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Promotion, Salon, Service, ServicePhoto, Staff, StaffSchedule, User, UserRole
from app.security import hash_password

DEMO = [
    {
        "slug": "bella-studio-san-fernando",
        "name": "Bella Studio San Fernando",
        "address": "Constitución 1050",
        "lat": -34.4426,
        "lng": -58.5573,
        "whatsapp": "11 5555-0101",
        "instagram": "bellastudio.sf",
        "description": "Uñas, pestañas y cejas a dos cuadras de la estación.",
        "deposit": 30,
        "services": [
            ("Esmaltado semipermanente", "uñas", 60, 15000),
            ("Kapping gel", "uñas", 90, 22000),
            ("Lifting de pestañas", "pestañas", 60, 18000),
            ("Perfilado de cejas", "cejas", 30, 8000),
        ],
        "staff": ["Ana", "Belén"],
        "promo": ("20% off en semi", 20),
    },
    {
        "slug": "nails-victoria",
        "name": "Nails Victoria",
        "address": "Av. Presidente Perón 2200, Victoria",
        "lat": -34.4540,
        "lng": -58.5466,
        "whatsapp": "11 5555-0202",
        "instagram": None,
        "description": "Estudio de uñas esculpidas y nail art.",
        "deposit": 0,
        "services": [
            ("Uñas esculpidas", "uñas", 120, 28000),
            ("Nail art (por uña)", "uñas", 15, 1500),
        ],
        "staff": ["Carla"],
        "promo": None,
    },
]


async def main() -> None:
    async with SessionLocal() as db:
        if await db.scalar(select(Salon.id).where(Salon.slug == DEMO[0]["slug"])):
            print("Demo ya cargada")
            return
        owner = User(
            email="demo@bellastudio.app",
            password_hash=hash_password("demo1234"),
            full_name="Dueña Demo",
            role=UserRole.owner,
        )
        db.add(owner)
        await db.flush()
        for d in DEMO:
            salon = Salon(
                owner_id=owner.id,
                slug=d["slug"],
                name=d["name"],
                address=d["address"],
                city="San Fernando",
                province="Buenos Aires",
                latitude=d["lat"],
                longitude=d["lng"],
                whatsapp=d["whatsapp"],
                instagram=d["instagram"],
                description=d["description"],
                default_deposit_percent=d["deposit"],
                is_published=True,
            )
            db.add(salon)
            salon.services = [
                Service(
                    name=n,
                    category=c,
                    duration_minutes=m,
                    price_cents=p * 100,
                    position=i,
                    photos=[ServicePhoto(url=f"https://picsum.photos/seed/{d['slug']}{i}/400")],
                )
                for i, (n, c, m, p) in enumerate(d["services"])
            ]
            salon.staff = [
                Staff(
                    name=name,
                    services=list(salon.services),
                    schedule=[
                        StaffSchedule(weekday=w, start_time=time(9), end_time=time(19))
                        for w in range(0, 6)
                    ],
                )
                for name in d["staff"]
            ]
            if d["promo"]:
                await db.flush()  # asigna el id del servicio
                title, discount = d["promo"]
                db.add(
                    Promotion(
                        salon_id=salon.id,
                        title=title,
                        discount_percent=discount,
                        service_id=salon.services[0].id,
                    )
                )
        await db.commit()
        print("Demo cargada: demo@bellastudio.app / demo1234")


if __name__ == "__main__":
    asyncio.run(main())
