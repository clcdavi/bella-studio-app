# Deploy beta (VPS Oracle, arm64)

Stack propio, aislado de Gestión: red `bella_marketplace`, base y volúmenes propios, túnel de Cloudflare propio.

| Servicio | Qué hace |
| --- | --- |
| `db` | PostgreSQL 16 |
| `api` | FastAPI (migra al arrancar) |
| `worker` | Libera reservas vencidas y manda recordatorios (cada 60 s) |
| `web` | Versión web de la app (nginx) |
| `backup` | Diario en `infra/backups/`: base (14 días) y fotos (3 días). Si falla, reintenta y queda `unhealthy` |
| `cloudflared` | Túnel: expone `api` y `web` sin abrir puertos |

Consumo estimado: ~1 GB de RAM (picos de ~1,5 GB al subir fotos).

## Primera vez

```bash
ssh <vps>
git clone https://github.com/clcdavi/bella-studio-app.git && cd bella-studio-app/infra
cp .env.prod.example .env && nano .env        # secretos y token del túnel
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec api python -m app.seed   # opcional: demo
```

Cloudflare Zero Trust → Networks → Tunnels: crear túnel, copiar el token a `.env` y agregar rutas:

- `api-bellaapp.pedidosrf.com` → `http://api:8000`
- `bellaapp.pedidosrf.com` → `http://web:80`

## Actualizar

```bash
git pull && docker compose -f docker-compose.prod.yml up -d --build
```

Con imágenes ya construidas en GHCR (workflow `images.yml`, arm64 + amd64):

```bash
docker compose -f docker-compose.prod.yml pull && docker compose -f docker-compose.prod.yml up -d
```

## Restaurar backup

```bash
gunzip -c backups/bella-AAAA-MM-DD.sql.gz | docker compose -f docker-compose.prod.yml exec -T db psql -U bella bella
docker compose -f docker-compose.prod.yml exec -T -u root api tar -xzf - -C /app/media < backups/media-AAAA-MM-DD.tar.gz
```

Los backups quedan en el mismo VPS: si se pierde el servidor, se pierden. Copiar `backups/` a otro lugar.

Backup manual: `docker compose -f docker-compose.prod.yml exec backup sh /backup.sh once`
