# Bella Studio App

Marketplace de turnos para salones de belleza. Lanzamiento: San Fernando, zona norte GBA.

Sistema **separado** de Bella Studio Gestión (`clcdavi/gestion-manicura`): repo y base propios.
Gestión se vende aparte y se integra opcionalmente por API (sincronizar turnos). Sin caja, stock ni contabilidad acá.

## Estructura

| Carpeta | Qué es | Estado |
| --- | --- | --- |
| `backend/` | API FastAPI + PostgreSQL + Alembic | Fase 1 |
| `mobile/` | App React Native + Expo (Android + iOS + web): clientes y panel dueño | Fase 2 ✅ |
| `infra/` | Deploy VPS Oracle ARM, Docker Compose, Cloudflare Tunnel | Listo, sin desplegar |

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
- **Seña**: turno queda `pending_deposit` y bloquea el horario `DEPOSIT_HOLD_MINUTES` (30). Sin pago, se libera. Sin Mercado Pago vinculado se coordina a mano y dura `MANUAL_DEPOSIT_HOLD_HOURS` (24, nunca más allá del turno).
- **Pago**: la clienta elige seña o total al reservar; el resto lo puede pagar después desde Mis turnos.
- **Mercado Pago (marketplace)**: cada salón vincula su cuenta por OAuth; la seña va directo al salón (comisión opcional `MP_MARKETPLACE_FEE_PERCENT`). Webhook con firma HMAC confirma el turno. Pago tardío con horario tomado → `refund_needed`. Cancelar un turno con seña paga también lo marca y avisa al salón; la devolución se hace desde Mercado Pago. Tokens cifrados en base. Sin cuenta vinculada: el dueño confirma la seña a mano.
- **Promos**: el descuento se aplica solo al precio, según la fecha y el día de la semana **del turno**. Cada salón configura en Panel → Promos: %, servicio, fechas, días y si descuenta solo o es un aviso. Con varias, gana la mayor; no se acumulan.
- **Horarios ocupados**: la dueña carga en Agenda → Ocupar horario los turnos por teléfono, feriados y vacaciones, de una profesional o de todo el salón. Se guardan junto a los que manda Gestión, pero cada lado libera solo los suyos. Con Gestión conectada, los suyos también aparecen allá.
- **Publicar**: exige un servicio activo y una profesional activa con horarios que lo haga.
- **Límites**: intentos de login y registro (tabla `rate_limits`), 3 señas pendientes y 8 turnos activos por clienta.
- **Recuperar contraseña**: código de 6 números por email (15 min, 5 intentos, un solo uso). Cambiarla cierra las demás sesiones. Necesita SMTP (ver abajo).
- **Eliminar cuenta**: desde Cuenta o `https://<web>/eliminar-cuenta` (enlace que piden las tiendas). La fila queda anónima para no borrar turnos y pagos del salón. Cancela los turnos futuros; la seña se devuelve solo si está en plazo. Una dueña con turnos de clientas por atender no puede eliminarla; si no los hay, el salón se despublica y se borran contacto, fotos, promos y vínculos.
- **Visibilidad por campo**: dueño elige mostrar teléfono, WhatsApp, email, Instagram, dirección, precios, staff. Con la dirección oculta, la distancia es aproximada (~1 km).
- **Seña con precios ocultos**: la app avisa que el turno pide seña (`requires_deposit`) sin mostrar el monto, porque permitiría deducir el precio.
- **Montos** en centavos ARS (enteros). **Horarios** en `timestamptz`; agenda semanal en hora local del salón (`America/Argentina/Buenos_Aires`).
- **Cercanía**: Haversine en SQL. Migrar a PostGIS con volumen.

## Roadmap

1. Backend core: auth, salones, servicios, fotos (URL), staff + agenda, promos, búsqueda, turnos. ✅
2. App Expo clientes: buscar cerca, perfil salón, reservar, mis turnos. ✅
3. Panel dueño en la app + subida de fotos (disco local en beta; R2/S3 al escalar). ✅
4. Mercado Pago (seña online + webhook). ✅
5. Notificaciones push (nuevo turno, confirmación, cancelación, recordatorio 24 h) y archivos de deploy. ✅ Deploy beta pendiente.
6. Integración Gestión por API (hecho, ver [docs/integracion-gestion.md](docs/integracion-gestion.md)).
7. Tarjeta de premios virtual: un círculo para raspar por turno realizado. ✅

## Administración de salones

Cuenta → Administrar salones: buscar, aprobar y suspender con motivo. La dueña ve el motivo en Mi salón.

- Dar permiso a una cuenta existente: `docker compose exec api python -m app.admin EMAIL` (`--quitar` para sacarlo). No se puede desde la app.
- Una cuenta de administración también entra al panel de cualquier salón.
- `REQUIRE_SALON_APPROVAL=true`: los salones nuevos esperan aprobación para verse. Apagado, se ven al publicar y se pueden suspender después.
- Suspender oculta el salón y corta los cobros futuros de la suscripción. Los turnos ya reservados siguen en pie.

## Activar suscripción de salones

> **No activar.** El abono se paga en Bella Studio Gestión y vale para la web y la app (ver [docs/integracion-gestion.md](docs/integracion-gestion.md#abono)). La pantalla se quitó del panel; el código y las tablas quedan apagados con `SUBSCRIPTION_PRICE_CENTS=0`.

Abono mensual fijo por salón, con prueba gratis. Apagada por defecto: sin precio o sin token, publicar es gratis.

1. En la aplicación de Mercado Pago, activar los webhooks *Planes y suscripciones* y *Pagos* → `https://<api>/api/v1/payments/mp/webhook`. La clave secreta va en `MP_WEBHOOK_SECRET`.
2. Cargar en `infra/.env` `SUBSCRIPTION_PRICE_CENTS` (centavos), `SUBSCRIPTION_TRIAL_DAYS` y `MP_PLATFORM_ACCESS_TOKEN`. Recrear `api` y `worker`.

- La prueba empieza al publicar por primera vez. Los salones ya publicados la empiezan al activar.
- Si se suscribe durante la prueba, el primer cobro es al terminarla.
- Vencido el acceso, el salón deja de verse y de recibir turnos. Conserva panel, agenda y datos.
- Con la suscripción activa hay `SUBSCRIPTION_GRACE_DAYS` de gracia para reintentos de cobro. Al cancelar, se ve hasta el fin de lo pagado.
- Cambiar el precio vale para altas nuevas; las suscripciones activas siguen con el anterior.
- El alta se ofrece solo en la web: las tiendas exigen su propio medio de pago para suscripciones vendidas dentro de la app.

## Activar emails

Cargar `SMTP_*` y `MAIL_FROM` en `infra/.env` y recrear `api`. Sirve cualquier proveedor SMTP. Sin configurar, la app avisa que todavía no puede enviar emails.

Con [Cloudflare Email Sending](https://developers.cloudflare.com/email-service/api/send-emails/smtp/) (requiere Workers Paid para escribirle a cualquier dirección): habilitar el dominio, crear un token *Email Sending: Edit* y usar `SMTP_HOST=smtp.mx.cloudflare.net`, `SMTP_PORT=465`, `SMTP_USER=api_token`, `SMTP_PASSWORD=<token>`.

## Activar Mercado Pago

1. Crear aplicación en el [panel de developers](https://www.mercadopago.com.ar/developers/panel/app) (Checkout Pro, modelo marketplace).
2. Redirect URL: `https://<api>/api/v1/payments/mp/oauth/callback`.
3. Webhooks: evento *Pagos* → `https://<api>/api/v1/payments/mp/webhook`. Copiar la clave secreta a `MP_WEBHOOK_SECRET`.
4. Cargar `MP_CLIENT_ID` y `MP_CLIENT_SECRET`.
