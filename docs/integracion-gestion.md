# Integración con Bella Studio Gestión

Opcional, por salón. El marketplace y Gestión siguen siendo sistemas separados (bases propias).
Gestión es la fuente de verdad de su agenda; el marketplace solo de sus reservas online.

## Conectar

1. Panel → **Bella Studio Gestión** → **Conectar**. La app crea un código `bsc_…` de un solo uso que vence en 10 minutos (se guarda solo el hash; pedir otro anula el anterior) y abre `GESTION_CONNECT_URL?code=…`.
2. Gestión muestra los dos salones y el admin confirma. Estos dos pedidos van sin `Authorization`:

| Pedido | Respuesta |
|---|---|
| `POST /connect/preview` `{"code"}` | `{"salon": {"name"}, "owner_email": "a***@gmail.com"}`. No gasta el código |
| `POST /connect` `{"code","webhook_url"}` | `{"api_key": "bsk_…", "webhook_secret": "whsec_…"}`. Crea o rota las claves |

Código inválido, usado o vencido: 410. `webhook_url` inválida: 422, sin gastar el código. Máximo 60 pedidos por IP cada 15 minutos.

## Marketplace → Gestión (webhooks)

`POST {webhook_url}` en cada alta, pago, cancelación o cambio de estado de un turno de la app, y al ocupar o liberar un horario.
Patrón outbox: el evento se guarda en la misma transacción y el worker lo entrega con reintentos
(backoff exponencial, hasta 12 intentos). El cuerpo es siempre el **estado actual** del turno:
procesar idempotente por `booking.id` (crear o actualizar el turno; `cancelled` = cancelar).

Headers: `X-Bella-Event` (`booking.created` | `booking.updated` | `block.updated` | `block.deleted`), `X-Bella-Delivery` (id único),
`X-Bella-Signature: t=<unix>,v1=<hex>` donde `v1 = HMAC_SHA256(secret, "<t>." + body)`.
Rechazar si la firma no coincide o `t` tiene más de 5 minutos. Responder 2xx.

```json
{
  "id": "…", "type": "booking.created", "salon_id": "…", "created_at": "…",
  "booking": {
    "id": "…", "status": "confirmed", "starts_at": "2026-12-21T13:00:00+00:00",
    "ends_at": "…", "price_cents": 1500000, "deposit_cents": 450000, "deposit_paid": true, "paid_cents": 450000,
    "client_notes": null,
    "service": {"id": "…", "name": "Esmaltado semipermanente", "duration_minutes": 60, "external_ref": "12"},
    "staff": {"id": "…", "name": "Ana", "external_ref": "7"},
    "client": {"name": "Lucía", "phone": "+54 11 …"}
  }
}
```

- `paid_cents`: todo lo acreditado por Mercado Pago (seña + resto). Solo sube: una devolución no lo baja. Cada pago cambia `updated_at` y manda `booking.updated`.
- `deposit_paid: false` en un turno cancelado con `paid_cents` > 0 = hay que devolverlo.
- `price_cents` y `duration_minutes` son los de la reserva, aunque el servicio cambie después.

Horarios ocupados: `{"type": "block.updated", "block": {"id","starts_at","ends_at","note","staff": {"id","name","external_ref"} | null}}` (`null` = todo el salón) y `{"type": "block.deleted", "block": {"id"}}`.

Los turnos creados así en Gestión **no** deben volver como bloqueos (evita el eco).

## Gestión → marketplace (API)

Base `/api/v1/integrations/gestion`, header `Authorization: Bearer bsk_…`.

| Método | Ruta | Uso |
|---|---|---|
| GET | `/me` | Salón, profesionales y servicios (para mapear) |
| PUT | `/staff/{staff_id}/external-ref` | `{"external_ref": "7"}` vincula profesional |
| PUT | `/blocks/{external_id}` | Horario ocupado (idempotente). `{"starts_at","ends_at","staff_ref"?,"note"?}`. Sin `staff_ref` = todo el salón. Devuelve `conflicts` con turnos de la app que se pisan |
| GET | `/blocks?from=` | Todos los horarios ocupados en la app con `ends_at > from`, sin paginar. No incluye los de Gestión |
| DELETE | `/blocks/{external_id}` | Libera el horario (idempotente) |
| GET | `/bookings?updated_since=&from=&to=` | Resincronizar si se perdieron webhooks |
| POST | `/bookings/{id}/status` | `confirmed` (seña a mano), `completed`, `no_show` o `cancelled` desde Gestión |
| PUT | `/bookings/{id}/collected` | `{"collected_cents","settled"}`: pagado por adelantado en el salón. Reemplaza el valor. `settled` = ya se cobró todo. No cambia `updated_at` ni dispara avisos |
| PUT | `/catalog` | `{"services": [{"external_ref","name","duration_minutes","price_cents","is_active"}], "staff": [{"external_ref","name","is_active"}]}`. Completo e idempotente |
| PUT | `/subscription` | `{"access_until": "…" \| null}`: hasta cuándo vale el abono. `null` = sin límite |
| PUT | `/bookings/{id}/loyalty` | Tarjeta de premios: `{"visit_ref"?: "g-55", "credit"?: {"kind": "pesos"\|"percent", "amount": 300000}}` |
| GET / PATCH | `/card` | Configuración de la tarjeta: `{"enabled"?, "prize"?, "clear_art"?}`. Devuelve también los premios por entregar |
| POST | `/card/art` | Fondo propio (`multipart`, campo `file`) |
| POST | `/card/rewards/{id}/deliver` | Marca un premio como entregado |

Fechas con zona horaria (ISO 8601). Un bloqueo dura como máximo 7 días.
Los bloqueos ocultan horarios en la app y la reserva valida contra ellos con lock por profesional.
Desvincular borra los bloqueos importados. Los que la dueña carga en la Agenda de la app se conservan y usan el prefijo reservado `app:` (un `external_id` así devuelve 422).

## Catálogo

- **Apagado** hasta poner `GESTION_CATALOG_ENABLED=true`: mientras tanto responde 404. Cambia precios a la vista: avisar antes a los salones conectados.
- Une por `external_ref`; la primera vez, por nombre sin distinguir mayúsculas.
- Lo nuevo se crea **oculto**. `is_active: false` oculta; `true` no publica algo oculto. Lo que no viene no se toca.
- Mientras el salón esté conectado, nombre, precio y duración de lo sincronizado son de solo lectura en la app (409).

## Pagos

Falta = `price_cents` − `paid_cents` − `collected_cents`, o cero si `settled`. Lo calcula el servidor al crear el enlace.
La clienta paga con `POST /me/bookings/{id}/pay` `{"kind": "deposit" | "total"}`; `total` es todo lo que falta.
Si un pago entra cuando ya no faltaba tanto, queda acreditado y la dueña recibe un aviso para devolver la diferencia.
Si la dueña toca «Seña recibida» en la app, la seña se suma a `collected_cents`; ese valor no viaja a Gestión.

## Abono

Se cobra en Gestión. Pasado `access_until` el salón deja de verse y de recibir reservas; las hechas siguen en pie. Se conserva al desconectar.

**Antes de encender el cobro:**

- Definir qué pasa con los salones de la app que no tienen Gestión.
- Autenticar `PUT /subscription` con una credencial propia del servidor de Gestión, además de la clave del salón.

## Tarjeta de premios

Se activa por salón (Panel → **Tarjeta de premios**). Cada turno realizado habilita un círculo para
raspar; el 5 da un Bella Dólar y el 10 el premio del salón. El servidor decide qué hay en cada uno.

- `{id}` en `/loyalty` es un turno de la app **ya realizado** de esa clienta. Es lo que la identifica:
  el teléfono no está verificado, así que no alcanza para mostrar un saldo.
- `visit_ref`: visita cargada en Gestión (no reservada por la app). Idempotente.
- `credit`: saldo actual. `amount` en centavos, o en centésimos si es porcentaje (12,5 % = 1250).
  La app solo lo muestra; se usa y descuenta en Gestión. Si aumenta, el Bella Dólar ganado queda entregado.
