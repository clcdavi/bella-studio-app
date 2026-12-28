# Integración con Bella Studio Gestión

Opcional, por salón. El marketplace y Gestión siguen siendo sistemas separados (bases propias).
Gestión es la fuente de verdad de su agenda; el marketplace solo de sus reservas online.

## Vincular

1. Panel del dueño → **Bella Studio Gestión** → cargar la URL del webhook de Gestión → **Vincular**.
2. Copiar en Gestión la **clave de API** (`bsk_…`) y el **secreto del webhook** (`whsec_…`). Se muestran una vez; rotarlas invalida las anteriores.
3. En **Equipo y horarios**, cargar el **ID en Gestión** de cada profesional (o mapear vía API).

## Marketplace → Gestión (webhooks)

`POST {webhook_url}` en cada alta, pago, cancelación o cambio de estado de un turno de la app.
Patrón outbox: el evento se guarda en la misma transacción y el worker lo entrega con reintentos
(backoff exponencial, hasta 12 intentos). El cuerpo es siempre el **estado actual** del turno:
procesar idempotente por `booking.id` (crear o actualizar el turno; `cancelled` = cancelar).

Headers: `X-Bella-Event` (`booking.created` | `booking.updated`), `X-Bella-Delivery` (id único),
`X-Bella-Signature: t=<unix>,v1=<hex>` donde `v1 = HMAC_SHA256(secret, "<t>." + body)`.
Rechazar si la firma no coincide o `t` tiene más de 5 minutos. Responder 2xx.

```json
{
  "id": "…", "type": "booking.created", "salon_id": "…", "created_at": "…",
  "booking": {
    "id": "…", "status": "confirmed", "starts_at": "2026-12-21T13:00:00+00:00",
    "ends_at": "…", "price_cents": 1500000, "deposit_cents": 450000, "deposit_paid": true,
    "client_notes": null,
    "service": {"id": "…", "name": "Esmaltado semipermanente", "duration_minutes": 60},
    "staff": {"id": "…", "name": "Ana", "external_ref": "7"},
    "client": {"name": "Lucía", "phone": "+54 11 …"}
  }
}
```

Los turnos creados así en Gestión **no** deben volver como bloqueos (evita el eco).

## Gestión → marketplace (API)

Base `/api/v1/integrations/gestion`, header `Authorization: Bearer bsk_…`.

| Método | Ruta | Uso |
|---|---|---|
| GET | `/me` | Salón, profesionales y servicios (para mapear) |
| PUT | `/staff/{staff_id}/external-ref` | `{"external_ref": "7"}` vincula profesional |
| PUT | `/blocks/{external_id}` | Horario ocupado (idempotente). `{"starts_at","ends_at","staff_ref"?,"note"?}`. Sin `staff_ref` = todo el salón. Devuelve `conflicts` con turnos de la app que se pisan |
| DELETE | `/blocks/{external_id}` | Libera el horario (idempotente) |
| GET | `/bookings?updated_since=&from=&to=` | Resincronizar si se perdieron webhooks |
| POST | `/bookings/{id}/status` | `completed`, `no_show` o `cancelled` desde Gestión |
| PUT | `/bookings/{id}/loyalty` | Tarjeta de premios: `{"visit_ref"?: "g-55", "credit"?: {"kind": "pesos"\|"percent", "amount": 300000}}` |
| GET / PATCH | `/card` | Configuración de la tarjeta: `{"enabled"?, "prize"?, "clear_art"?}`. Devuelve también los premios por entregar |
| POST | `/card/art` | Fondo propio (`multipart`, campo `file`) |
| POST | `/card/rewards/{id}/deliver` | Marca un premio como entregado |

Fechas con zona horaria (ISO 8601). Un bloqueo dura como máximo 7 días.
Los bloqueos ocultan horarios en la app y la reserva valida contra ellos con lock por profesional.
Desvincular borra los bloqueos importados. Los que la dueña carga en la Agenda de la app se conservan, no se envían a Gestión y usan el prefijo reservado `app:` (un `external_id` así devuelve 422).

## Tarjeta de premios

Se activa por salón (Panel → **Tarjeta de premios**). Cada turno realizado habilita un círculo para
raspar; el 5 da un Bella Dólar y el 10 el premio del salón. El servidor decide qué hay en cada uno.

- `{id}` en `/loyalty` es un turno de la app **ya realizado** de esa clienta. Es lo que la identifica:
  el teléfono no está verificado, así que no alcanza para mostrar un saldo.
- `visit_ref`: visita cargada en Gestión (no reservada por la app). Idempotente.
- `credit`: saldo actual. `amount` en centavos, o en centésimos si es porcentaje (12,5 % = 1250).
  La app solo lo muestra; se usa y descuenta en Gestión. Si aumenta, el Bella Dólar ganado queda entregado.
