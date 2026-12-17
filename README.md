# RYVA BURGERS · Backend de microservicios

Backend dockerizado: gateway nginx, 6 microservicios FastAPI, MariaDB 11.4 y Redis 7 en una red Docker interna. Solo nginx publica un puerto (`127.0.0.1:${NGINX_PORT:-8080}`).

Estado: Día 7 del sprint 01 (backend completo con capas, rotación obligatoria, sesiones revocables, acceso público a pedidos por token y límite de login). Aún no hay frontend ni despliegue en GCP (Día 8).

## Servicios

| Servicio | Prefijo vía nginx | Responsabilidad |
|---|---|---|
| `identity` | `/api/identity` | `POST /login`, `GET /me`, `POST /password/change` |
| `catalog` | `/api/catalog` | Menú público: `/menu`, `/categories`, `/products` |
| `orders` | `/api/orders` | Pedidos web (`/orders`), POS (`/pos`), declaración de transferencia |
| `kitchen` | `/api/kitchen` | KDS: `/tickets`, transiciones `start`/`ready`/`deliver`, SSE `/stream` |
| `notification-worker` | `/api/notifications` | Outbox → Telegram y webhook `/webhook/telegram` |
| `admin-api` | `/api/admin` | Usuarios, catálogo, pagos (`confirm`/`reject`), reportes |
| `mariadb`, `redis` | — | Solo en la red interna |

Cada servicio expone `/health` (vía nginx: `/api/<servicio>/health`).

## Arranque

1. Copia `.env.example` a `.env` y rellena todos los secretos con valores aleatorios (`.env` nunca se versiona).
2. Levanta el stack y aplica las migraciones:
   ```powershell
   docker compose up -d --build
   docker compose exec admin-api alembic upgrade head
   ```
3. Primer administrador (funciona también en producción; se niega si ya existe un ADMIN activo). La contraseña de un solo uso se imprime **una sola vez** por stdout:
   ```powershell
   docker compose exec admin-api python -m backend.scripts.bootstrap_admin --email <correo> --nombre "<nombre>"
   ```
4. Datos y cuentas de desarrollo (aborta con `ENVIRONMENT=production`):
   ```powershell
   docker compose exec admin-api python -m backend.scripts.seed_demo --dev-users
   ```
   `--reset-dev-passwords` regenera las contraseñas de las cuentas dev y revoca sus sesiones.

## Pruebas

```powershell
docker compose --profile test run --rm tests pytest -q -p no:cacheprovider tests
```

El runner usa la base `ryva_burgers_test` y la base lógica de Redis `1`, así que no toca los datos de desarrollo. Las guardas de `tests/architecture/` fallan si se rompe la separación por capas (sin SQL ni reglas de negocio en routers, `main.py` ≤ 40 líneas, ningún `.py` > 300 líneas, ni siquiera en `tests/`).

## Reglas de negocio y seguridad

**Entrada a cocina.** Ningún pedido web público ni ningún `TRANSFER` (tampoco en POS) llega a cocina sin confirmación del ADMIN: queda `PENDING`. Solo el `ADMIN` (o Telegram, que actúa como ADMIN) acepta pedidos web públicos con `POST /orders/{id}/accept`; el `CASHIER` recibe `403 web_order_requires_admin` y solo opera `/pos`. Un POS con `CASH` o `LOCAL_CARD` entra directo como `ACCEPTED` y se publica en Redis. Flujo del KDS: `PENDING → ACCEPTED → PREPARING → READY → DELIVERED`.

**Contraseñas.** Política única (identity y alta de personal en admin-api): de 12 a 128 caracteres, distinta de la actual y sin la parte local del correo. Toda cuenta nueva nace con `must_change_password=true`: hasta rotarla, cualquier servicio responde `403 password_change_required` (salvo `GET /me` y `POST /password/change`). Solo el propio usuario puede completar la rotación; admin-api no puede apagarla.

**Sesiones revocables.** El JWT lleva el claim `ver`, que debe coincidir con `USERS.token_version`. La versión sube al cambiar la contraseña, al resetear contraseñas dev y cuando un admin cambia `activo`, el rol o `must_change_password`; los tokens anteriores responden 401 en todos los servicios.

**Pedidos públicos (`X-Order-Token`).** `POST /orders` devuelve un `tracking_token` (en la BD solo se guarda su hash SHA-256). Para leer el pedido (`GET /orders/{id}`) o declarar la transferencia hay que enviar ese token en la cabecera `X-Order-Token`, ser el dueño autenticado o ser personal. En cualquier otro caso responde `404`, igual que un pedido inexistente. La vista pública omite `user_id`, `idempotency_key`, `confirmado_por` y el historial.
- `idempotency_key` exige al menos 16 caracteres.
- Un reintento con la misma clave no duplica nada (pedido, outbox ni comanda) y **reemite** el token: el anterior deja de valer.
- `GET /orders/by-idempotency/{key}` es solo para ADMIN y CASHIER.

**Límite de login.** Login y cambio de contraseña reservan cada intento de forma atómica en Redis (`SET NX EX` + `INCR`), con clave `sha256(correo|ip)`: el correo nunca se guarda en claro. Tras 5 intentos sin éxito en 15 minutos responde `429 too_many_attempts` con `Retry-After: 900`. Un login correcto reinicia el contador; en el cambio de contraseña, acertar la actual lo reinicia (los fallos de política no bloquean la rotación). Si Redis falla, el login sigue funcionando y queda un warning en el log. La IP sale de `X-Real-IP` solo si la conexión viene de una red en `TRUSTED_PROXY_CIDRS` (docker-compose la fija para nginx).

**Telegram.** Un bloqueo de negocio en el webhook responde `200 {"ok": false}`; `401/403/503` quedan solo para fallos del secret.

## Configuración

Todas las variables están documentadas en `.env.example`. Dos opcionales del Día 7:
- `REDIS_DB` (por defecto `0`; el runner de pruebas usa `1`).
- `TRUSTED_PROXY_CIDRS` (CIDRs separados por comas; vacío = no confiar en ningún proxy).
