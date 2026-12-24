# RYVA BURGERS · Microservicios + SPA

Stack dockerizado: gateway nginx, 6 microservicios FastAPI, un SPA React (servicio `web`), MariaDB 11.4 y Redis 7 en una red Docker interna. Solo nginx publica un puerto (`127.0.0.1:${NGINX_PORT:-8080}`) y sirve el SPA y la API en el **mismo origen**.

Estado: Día 11 del sprint 01. Backend listo para Cloud Run (IP real tras el balanceador, `$PORT`, migraciones y login verificados en MySQL 8.4.13 LTS, límites de conexión y lectura en la BD, stream del KDS revalidado con timeout), frontend completo (cliente público, login de personal, POS, KDS y bandeja ADMIN) con sesión, checkout y POS resistentes a respuestas tardías o perdidas, pruebas E2E en navegador real contra el gateway, y kit de despliegue en `deploy/gcp/` con preflight (sin ejecutar contra GCP). Checkpoint: `docs/superpowers/plans/dia11-contexto.md`.

## Servicios

| Servicio | Prefijo vía nginx | Responsabilidad |
|---|---|---|
| `web` | `/` | SPA (build de Vite servido por nginx; fallback a `index.html`) |
| `identity` | `/api/identity` | `POST /login`, `GET /me`, `POST /password/change` |
| `catalog` | `/api/catalog` | Menú público: `/menu`, `/categories`, `/products` |
| `orders` | `/api/orders` | Pedidos web (`/orders`), POS (`/pos`), declaración de transferencia, `accept` |
| `kitchen` | `/api/kitchen` | KDS: `/tickets`, transiciones `start`/`ready`/`deliver`, SSE `/stream` |
| `notification-worker` | `/api/notifications` | Outbox → Telegram y webhook `/webhook/telegram` |
| `admin-api` | `/api/admin` | Usuarios, catálogo, pagos (`confirm`/`reject`), reportes |
| `mariadb`, `redis` | — | Solo en la red interna |

Cada servicio de API expone `/health` (vía nginx: `/api/<servicio>/health`). El gateway añade `Content-Security-Policy: default-src 'self'; connect-src 'self'; frame-ancestors 'none'` a todas las respuestas y sirve `/api/kitchen/stream` sin buffer y con `proxy_read_timeout 3600s`.

## Frontend (`frontend/`)

Vite 6 + React 18 + TypeScript estricto. Capas: `src/api/` (único lugar con `fetch`), modelos puros (`*Model.ts`, `sseParser.ts`), hooks/contextos y `src/pages/`. Ningún `.ts`/`.tsx` supera 300 líneas y `EventSource` está prohibido (guardas en `src/__tests__/architecture.test.ts`).

| Ruta | Quién | Qué hace |
|---|---|---|
| `/` | público | Menú por categorías (`orden`), modificadores con mínimo/máximo, carrito con total orientativo |
| `/checkout` | público | Pedido web idempotente (`crypto.randomUUID()`); si se pierde la respuesta reintenta con la misma clave (1 s, 2 s, 4 s) y, tras recargar o reabrir la pestaña, ofrece «Reintentar envío» (la clave pendiente se guarda 24 h en `localStorage`; un `4xx` definitivo la descarta) |
| `/pedido/:id` | público | Seguimiento con `X-Order-Token` cada 10 s hasta `DELIVERED`/`REJECTED`/`CANCELLED`; «Ya transferí» para `TRANSFER`; `404` = enlace caducado |
| `/staff/login` | personal | Login con mensaje genérico y cuenta atrás ante `429` (`Retry-After`) |
| `/staff/password` | personal | Rotación obligatoria (12–128, el servidor decide) |
| `/staff/cocina` | KITCHEN, ADMIN, CASHIER | KDS en vivo (`fetch` + `ReadableStream` con Bearer); reconecta con backoff 1→30 s y re-sincroniza con `GET /tickets` al conectar y cada 30 s (recupera pedidos cuyo aviso a cocina se perdió); `start`/`ready` solo KITCHEN y ADMIN |
| `/staff/pos` | CASHIER, ADMIN | Venta en local: `CASH`/`LOCAL_CARD` → cocina; `TRANSFER` → espera al ADMIN. Si se pierde la respuesta ofrece «Reintentar envío» con la misma clave, también tras recargar (se guarda 2 h en `localStorage`; la descarta un `4xx` definitivo, no un `401`/`403`/`408`/`429`) |
| `/staff/admin` | ADMIN | Bandeja: confirmar/rechazar transferencias, aceptar pedidos web `CASH`/`LOCAL_CARD` |

La sesión de personal vive en `sessionStorage` (`ryva.session`), los tokens de seguimiento en `localStorage` (`ryva.orders`) y nada sensible va en la URL. Cualquier `401` (o el evento `revoked` del stream) cierra la sesión; un `403 password_change_required` lleva a `/staff/password`.

Desarrollo con recarga en caliente (Node 22+; proxy de `/api` al gateway en `127.0.0.1:8080`):

```powershell
cd frontend; npm ci; npm run dev
```

## Arranque

1. Copia `.env.example` a `.env` y rellena todos los secretos con valores aleatorios (`.env` nunca se versiona).
2. Levanta el stack y aplica las migraciones:
   ```powershell
   docker compose up -d --build
   docker compose exec admin-api alembic upgrade head
   ```
   Si cambia `gateway/nginx.conf`, recrea el gateway: `docker compose up -d --force-recreate nginx`.
3. Primer administrador (funciona también en producción; se niega si ya existe un ADMIN activo). La contraseña de un solo uso se imprime **una sola vez** por stdout:
   ```powershell
   docker compose exec admin-api python -m backend.scripts.bootstrap_admin --email <correo> --nombre "<nombre>"
   ```
4. Datos y cuentas de desarrollo (aborta con `ENVIRONMENT=production`):
   ```powershell
   docker compose exec admin-api python -m backend.scripts.seed_demo --dev-users
   ```
   `--reset-dev-passwords` regenera las contraseñas de las cuentas dev y revoca sus sesiones.
5. Abre `http://127.0.0.1:8080/` (cliente) o `http://127.0.0.1:8080/staff/login` (personal).

## Pruebas

```powershell
docker compose --profile test run --rm tests pytest -q -p no:cacheprovider tests
docker compose --profile test run --rm --build frontend-tests
.\scripts\check_mysql8_migrations.ps1
.\scripts\check_deploy_preflight.ps1
```

- Backend: el runner usa la base `ryva_burgers_test` y la base lógica de Redis `1`, así que no toca los datos de desarrollo. Las guardas de `tests/architecture/` fallan si se rompe la separación por capas (sin SQL ni reglas de negocio en routers, `main.py` ≤ 40 líneas, ningún `.py` > 300 líneas, ni siquiera en `tests/`) o si un Dockerfile no respeta `$PORT`.
- Frontend (perfil `test`): `tsc --noEmit` + Vitest sin red (`network_mode: none`).
- MySQL 8.4 (perfil `mysqlcheck`): levanta un MySQL 8.4 efímero, comprueba el login con `caching_sha2_password` y corre `upgrade → downgrade → upgrade → alembic check` con la imagen `admin-api` (paridad con Cloud SQL).
- Preflight del despliegue: corre `deploy.ps1 -Execute` contra `gcloud` y `docker` falsos y comprueba que se niega con parámetros vacíos o secretos no habilitados, y que las variables llegan intactas en un YAML temporal que siempre se borra.

### E2E en navegador real (`e2e/`)

Playwright contra el gateway nginx de un stack aparte (proyecto Compose `ryva-e2e`, `http://127.0.0.1:8090`), con sus propios volúmenes, secretos (`.env.e2e`, generado) y Telegram simulado. No lee `.env` ni toca los datos de desarrollo; pueden convivir. Usa el Microsoft Edge instalado (`E2E_CHANNEL=chrome` para Chrome).

```powershell
npm --prefix e2e ci
.\scripts\e2e_stack.ps1 -Action up
npm --prefix e2e test
.\scripts\e2e_stack.ps1 -Action down
```

- Tras cambiar el SPA: `-Action web`. Tras cambiar el backend: `-Action up`. `down` borra solo los volúmenes de `ryva-e2e`.
- Tarda poco más de un minuto: la resincronización del KDS se espera de verdad (30 s).
- Cada prueba crea sus cuentas y pedidos: corren en paralelo y se pueden repetir. Haz `down` y `up` cada ~20 vueltas: la bandeja del ADMIN lista como mucho 200 pedidos y las pruebas del POS la consultan.
- Si borras `.env.e2e` a mano, ejecuta `down` antes de `up`: la base conserva la contraseña anterior.

## Reglas de negocio y seguridad

**Entrada a cocina.** Ningún pedido web público ni ningún `TRANSFER` (tampoco en POS) llega a cocina sin confirmación del ADMIN: queda `PENDING`. Solo el `ADMIN` (o Telegram, que actúa como ADMIN) acepta pedidos web públicos con `POST /orders/{id}/accept`; el `CASHIER` recibe `403 web_order_requires_admin` y solo opera `/pos`. Un POS con `CASH` o `LOCAL_CARD` entra directo como `ACCEPTED` y se publica en Redis. Flujo del KDS: `PENDING → ACCEPTED → PREPARING → READY → DELIVERED`.

**Contraseñas.** Política única (identity y alta de personal en admin-api): de 12 a 128 caracteres, distinta de la actual y sin la parte local del correo. Toda cuenta nueva nace con `must_change_password=true`: hasta rotarla, cualquier servicio responde `403 password_change_required` (salvo `GET /me` y `POST /password/change`). Solo el propio usuario puede completar la rotación; admin-api no puede apagarla.

**Sesiones revocables.** El JWT lleva el claim `ver`, que debe coincidir con `USERS.token_version`. La versión sube al cambiar la contraseña, al resetear contraseñas dev y cuando un admin cambia `activo`, el rol o `must_change_password`; los tokens anteriores responden 401 en todos los servicios. El stream del KDS revalida la sesión cada `KDS_STREAM_REVALIDATE_SECONDS` (60 por defecto): si ya no vale, emite `event: revoked` y cierra.

**Pedidos públicos (`X-Order-Token`).** `POST /orders` devuelve un `tracking_token` (en la BD solo se guarda su hash SHA-256). Para leer el pedido (`GET /orders/{id}`) o declarar la transferencia hay que enviar ese token en la cabecera `X-Order-Token`, ser el dueño autenticado o ser personal. En cualquier otro caso responde `404`, igual que un pedido inexistente (también si el token supera 128 caracteres). La vista pública omite `user_id`, `idempotency_key`, `confirmado_por` y el historial.
- `idempotency_key` exige al menos 16 caracteres.
- Un reintento con la misma clave no duplica nada (pedido, outbox ni comanda) y **reemite** el token: el anterior deja de valer.
- `GET /orders/by-idempotency/{key}` es solo para ADMIN y CASHIER.

**Límite de login.** Login y cambio de contraseña reservan cada intento de forma atómica en Redis (`SET NX EX` + `INCR`), con clave `sha256(correo|ip)`: el correo nunca se guarda en claro. Tras 5 intentos sin éxito en 15 minutos responde `429 too_many_attempts` con `Retry-After` igual al TTL restante (900 si Redis no lo sabe). Un login correcto reinicia el contador; en el cambio de contraseña, acertar la actual lo reinicia (los fallos de política no bloquean la rotación). Si Redis falla, el login sigue funcionando y queda un warning en el log.

**IP del cliente.** Solo se cree una cabecera si la conexión viene de una red en `TRUSTED_PROXY_CIDRS`. En local se lee `X-Real-IP` (la fija nginx). Detrás del balanceador de Google se usa `CLIENT_IP_HEADER=x-forwarded-for` con `TRUSTED_PROXY_HOPS=2`: se toma la entrada que añadió Google (contando desde la derecha), así que una primera entrada falsificada por el cliente se ignora.

**Telegram.** Un bloqueo de negocio en el webhook responde `200 {"ok": false}`; `401/403/503` quedan solo para fallos del secret.

## Configuración

Todas las variables están documentadas en `.env.example`. Opcionales:
- `REDIS_DB` (por defecto `0`; el runner de pruebas usa `1`).
- `TRUSTED_PROXY_CIDRS` (CIDRs separados por comas; vacío = no confiar en ningún proxy).
- `CLIENT_IP_HEADER` (`x-real-ip` por defecto, o `x-forwarded-for`) y `TRUSTED_PROXY_HOPS` (entero ≥ 1, por defecto 1).
- `KDS_STREAM_REVALIDATE_SECONDS` (por defecto 60) y `KDS_STREAM_REVALIDATE_TIMEOUT_SECONDS` (por defecto 5): si la revalidación no responde a tiempo el stream sigue, y tras 3 fallos seguidos se cierra sin `revoked` para que el cliente reconecte.
- `DB_CONNECT_TIMEOUT_SECONDS` (por defecto 5) y `DB_READ_TIMEOUT_SECONDS` (por defecto 10, cada lectura o escritura): límites de la BD en los servicios. Una sentencia más lenta (también una espera de bloqueo) falla con `5xx`; repetir el alta de un pedido es seguro por la clave de idempotencia; en las demás acciones (aceptar, confirmar pagos, cambiar contraseña) el cambio pudo guardarse: recarga antes de repetir. Alembic y `backend/scripts` no tienen límite de lectura.

## Despliegue en GCP

`deploy/gcp/README.md` es el runbook: Cloud Run con ingreso `internal-and-cloud-load-balancing` tras un balanceador HTTPS externo (NEG serverless por servicio y `urlmap.yaml`), Cloud SQL MySQL 8 y Memorystore por Direct VPC egress, secretos en Secret Manager y Cloud Run Jobs con la imagen `admin-api` para `alembic upgrade head` (antes de cada despliegue) y el primer ADMIN. `deploy/gcp/deploy.ps1` solo imprime los comandos salvo que se pase `-Execute`.
