# Bella Studio App

Marketplace de turnos para salones de belleza. Lanzamiento: San Fernando, zona norte GBA.

Sistema **separado** de Bella Studio Gestión (`clcdavi/gestion-manicura`): repo y base propios.
Gestión se vende aparte y se integra opcionalmente por API (sincronizar turnos). Sin caja, stock ni contabilidad acá.

## Estructura

| Carpeta | Qué es | Estado |
| --- | --- | --- |
| `backend/` | API FastAPI + PostgreSQL + Alembic | Fase 1 |
| `mobile/` | App React Native + Expo (Android + iOS + web): clientes y panel dueño | Fase 2 ✅ |
| `infra/` | Deploy VPS Oracle ARM, Docker Compose, Cloudflare Tunnel | Fase 4 |

Panel del dueño: pestaña **Mi salón** en la misma app (perfil, fotos, visibilidad, servicios, equipo y horarios, promos, agenda).

## Backend local

```bash
docker compose up --build        # API en http://localhost:8000/docs
docker compose exec api python -m app.seed   # salones demo en San Fernando
```

Sin Docker:

```bash
cd backend
uv venv && uv pip install -e '.[dev]'
cp .env.example .env              # apuntar DATABASE_URL a tu Postgres
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload
```

Tests (necesitan Postgres con base `bella_test`):

```bash
.venv/bin/pytest
```

## Decisiones clave

- **Doble reserva imposible**: restricción de exclusión `GiST` en Postgres (`staff_id` + rango horario) sobre turnos activos. Resiste requests concurrentes; test incluido.
- **Seña**: turno queda `pending_deposit` y bloquea el horario `DEPOSIT_HOLD_MINUTES` (15). Sin pago, se libera. Confirmación manual del dueño hasta integrar Mercado Pago.
- **Visibilidad por campo**: dueño elige mostrar teléfono, WhatsApp, email, Instagram, dirección, precios, staff.
- **Montos** en centavos ARS (enteros). **Horarios** en `timestamptz`; agenda semanal en hora local del salón (`America/Argentina/Buenos_Aires`).
- **Cercanía**: Haversine en SQL. Migrar a PostGIS con volumen.

## Roadmap

1. Backend core: auth, salones, servicios, fotos (URL), staff + agenda, promos, búsqueda, turnos. ✅
2. App Expo clientes: buscar cerca, perfil salón, reservar, mis turnos. ✅
3. Panel dueño en la app + subida de fotos (disco local en beta; R2/S3 al escalar). ✅
4. Mercado Pago (seña online + webhook), notificaciones push/WhatsApp, deploy beta.
5. Integración Gestión por API.
