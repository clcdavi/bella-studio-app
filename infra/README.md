# Infra (fase 4)

Destino beta: VPS Oracle Cloud sa-saopaulo-1, Ubuntu 22.04 **arm64**.

- Imágenes multi-arch (`python:3.12-slim`, `postgres:16`).
- Compose propio, red y volumen de base separados de Gestión.
- Subdominio nuevo de `pedidosrf.com` vía Cloudflare Tunnel.
- Nada se despliega sin aprobación.
