# RYVA BURGERS · Arquitectura Microservicios (Bloque 1)

Infraestructura base dockerizada con API Gateway Nginx, 6 microservicios FastAPI, MariaDB 11.4 y Redis 7 aislados en red interna Docker.

## Servicios
- `nginx`: Único punto de entrada HTTP (`127.0.0.1:${NGINX_PORT:-8080}:80`).
- `identity`: `/api/identity/health`
- `catalog`: `/api/catalog/health`
- `orders`: `/api/orders/health`
- `kitchen`: `/api/kitchen/health`
- `notification-worker`: `/api/notifications/health`
- `admin-api`: `/api/admin/health`
- `mariadb`: Base de datos interna (puerto `3306` no expuesto al host).
- `redis`: Caché/cola interna (puerto `6379` no expuesto al host).

## Arranque rápido (Día 1)
1. Asegúrate de tener `.env` generado a partir de `.env.example` con claves aleatorias.
2. Ejecuta:
   ```powershell
   docker compose up -d --build
   docker compose ps
   ```
3. Verifica salud a través de Nginx en `http://127.0.0.1:8080/health` y `/api/<servicio>/health`.
