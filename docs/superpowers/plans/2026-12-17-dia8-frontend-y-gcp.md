# Día 8: frontend React/TS/Vite + preparación para GCP — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** SPA única (cliente público, login de personal, POS, KDS y bandeja ADMIN) servida en el mismo origen que la API, y el backend + kit de despliegue listos para Cloud Run detrás de un balanceador HTTPS de Google.

**Architecture:** `frontend/` (Vite + React 18 + TS estricto) consume solo `/api/*` del mismo origen: en local vía nginx (que proxea `/` a un servicio `web` con el build estático), en GCP vía un balanceador externo con NEG serverless por servicio (`/` → `web`, `/api/<svc>/` → Cloud Run con `pathPrefixRewrite`). Cada servicio Cloud Run tiene ingreso `internal-and-cloud-load-balancing`, egreso Direct VPC hacia Cloud SQL (MySQL 8, IP privada) y Memorystore; los secretos salen de Secret Manager. El código de UI se separa en `api/` (HTTP), modelos puros (`*Model.ts`, testeables sin DOM) y páginas.

**Tech Stack:** Node 22 LTS (imagen Docker; local hay Node 26), Vite 6, React 18, TypeScript 5 (`strict`), react-router-dom 6, Vitest + @testing-library/react + jsdom. Backend sin cambios de stack (FastAPI, pytest en Docker). GCP: Cloud Run, Cloud Run Jobs, Cloud SQL MySQL 8, Memorystore Redis 7, Secret Manager, Artifact Registry, External Application Load Balancer.

**Spec:** `docs/superpowers/plans/dia7-contexto.md` (§2 contratos, §4 pendientes GCP) + `README.md` (reglas de negocio). No hay spec de UI aparte: las decisiones de este plan son la spec de UI.

## Global Constraints

- Capas y tamaño: ningún `.py`, `.ts` o `.tsx` > 300 líneas (también tests). Routers sin SQL ni reglas; componentes React sin `fetch` directo (solo vía `src/api/`).
- Errores de API: siempre `{"detail", "code"}`; la UI distingue `invalid_credentials` 401, `password_change_required` 403, `too_many_attempts` 429 (+`Retry-After`), `invalid_command` 422, `not_found` 404, `transfer_requires_admin` 403.
- Login: `POST /api/identity/login {correo, password}` → `{access_token, role, user_id, nombre, must_change_password}`. Rotación: `POST /api/identity/password/change {current_password, new_password}` → token nuevo; el viejo da 401.
- Política de contraseña: 12–128 caracteres, distinta de la actual, sin la parte local del correo (el servidor decide; la UI solo orienta).
- Pedido web: `idempotency_key` = `crypto.randomUUID()` (36 ≥ 16). `201` con `tracking_token`; reintento con la misma clave → `200` con token **nuevo** (el anterior muere). `X-Order-Token` en `GET /api/orders/orders/{id}` y `POST .../payment/declare`; sin token válido → `404`.
- Entrada a cocina: ningún pedido web público ni ningún `TRANSFER` (incluido POS) llega a cocina sin el ADMIN. POS `CASH`/`LOCAL_CARD` → `ACCEPTED` directo.
- KDS: `GET /api/kitchen/stream` con `Authorization: Bearer`, consumido con `fetch` + `ReadableStream` (nunca `EventSource`). Eventos `event: ticket`; comentarios `: ping` cada 15 s.
- Roles: `ADMIN`, `CASHIER`, `KITCHEN` (no existe rol cliente; el público es anónimo). Ver cola: los tres; `start`/`ready`: KITCHEN, ADMIN; `deliver`: los tres; pagos `confirm`/`reject`: ADMIN.
- Token de personal en `sessionStorage` (`ryva.session`); seguimientos públicos en `localStorage` (`ryva.orders`). Nada sensible en URLs ni query strings.
- Scripts y Alembic: solo en la imagen `admin-api` (`docker compose exec admin-api ...`; en GCP, Cloud Run Jobs con esa imagen).
- Commits: 1 por tarea, `git commit -F <archivo sin BOM>`, con `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Nada de `gcloud` que cree recursos ni push sin aprobación explícita.
- Verificación final de cada tarea backend: `docker compose --profile test run --rm tests pytest -q -p no:cacheprovider tests`; frontend: `docker compose --profile test run --rm frontend-tests`.

## Review Focus

1. **Respuesta del alta perdida** (red cae tras el `POST`): el reintento debe usar la misma clave y reemplazar el token guardado; dos pestañas no deben crear dos pedidos → Task 10 (`retries with same key`, `pending key survives reload`).
2. **Stream SSE cortado** (Cloud Run corta a los 60 min, deploy, red móvil): la cola debe reconectar con backoff y re-sincronizar con `GET /tickets`, sin duplicar tickets → Task 11 (`reconnects and resyncs`).
3. **Token revocado a mitad de sesión** (cambio de rol, `activo=false`): cualquier 401 o evento `revoked` saca al usuario al login y corta el stream → Task 8, Task 11 y Task 4.
4. **Chunks SSE partidos** en cualquier byte (incluido a mitad de `\n\n` o de un carácter UTF-8 como "ñ") → Task 11 (`parser handles split chunks`).
5. **Cliente con `X-Forwarded-For` falsificado** detrás del balanceador: debe contar la IP que añadió Google, no la primera de la lista → Task 2 (`spoofed leftmost entry ignored`).

---

## Fase A — Backend listo para GCP (pytest)

### Task 1: Aceptar pedidos WEB solo como ADMIN

Hallazgo: `POST /api/orders/orders/{id}/accept` admite `CASHIER` y `tests/day4/test_pos_flow.py:98` lo fija para un pedido web `CASH`. Eso contradice la regla "ningún pedido web público entra a cocina sin confirmación del ADMIN". **Decisión del usuario (aprobada):** solo el ADMIN acepta pedidos web públicos; el CASHIER solo opera el POS (`/pos`) en efectivo/tarjeta.

**Files:** Modify `services/_common/domain/order_entry.py`, `services/_common/use_cases/order_transitions.py` (pasar rol del actor), `services/orders/app/routers/staff_orders.py`, `README.md` (sección "Entrada a cocina"); Test `tests/day8/test_web_accept_admin_only.py`; Modify `tests/day4/test_pos_flow.py:94-102` (pasa a token ADMIN, o comprueba el 403 del CASHIER).

**Interfaces:** Produces `ensure_web_accept_by_admin(origen: str, actor_role: str | None) -> None` (lanza `ForbiddenError` con `code="web_order_requires_admin"`). `accept_order(db, order_id, *, actor_user_id, actor_role: str | None)`; Telegram pasa `actor_role="ADMIN"` (el chat es del admin).

- [ ] Test: `test_cashier_cannot_accept_web_order` (403, `code == "web_order_requires_admin"`, pedido sigue `PENDING`, nada publicado en Redis); `test_admin_accepts_web_cash_order` (200, `ACCEPTED`); `test_telegram_accept_still_works`.
- [ ] Correr → FAIL. Implementar. Correr suite completa → PASS. Commit `fix(orders): only ADMIN accepts public web orders`.

### Task 2: IP real desde `X-Forwarded-For` detrás del balanceador

**Files:** Modify `services/identity/app/services/client_ip.py`, `services/identity/app/dependencies/throttle.py`, `.env.example`; Test `tests/day8/test_client_ip_forwarded_for.py`.

**Interfaces:** Produces `client_ip_from_forwarded_for(header: str | None, hops: int) -> str | None` y `resolve_client_ip(peer, forwarded, trusted, *, source: Literal["x-real-ip", "x-forwarded-for"] = "x-real-ip", hops: int = 1) -> str`. Entorno: `CLIENT_IP_HEADER` (por defecto `x-real-ip`), `TRUSTED_PROXY_HOPS` (entero ≥ 1, por defecto 1; inválido → 1 con warning). La regla del par TCP confiable no cambia; en Cloud Run se fija `TRUSTED_PROXY_CIDRS=0.0.0.0/0,::/0`, válido **solo** porque el ingreso está restringido al balanceador (Task 14 lo verifica).

Algoritmo: separar por comas, quitar espacios, tomar la entrada `hops`-ésima contando desde la derecha; si no hay tantas entradas o no es IP válida → `None` (se cae a la IP del par). El balanceador de Google añade `<cliente>,<ip-del-lb>`, así que en GCP `hops=2`.

- [ ] Tests: `test_spoofed_leftmost_entry_ignored` (`"6.6.6.6, 203.0.113.7, 130.211.0.1"`, hops 2 → `"203.0.113.7"`); `test_too_few_entries_falls_back_to_peer`; `test_invalid_entry_falls_back_to_peer`; `test_untrusted_peer_ignores_header`; `test_default_mode_unchanged` (sigue leyendo `X-Real-IP`); `test_invalid_hops_env_defaults_to_one`.
- [ ] FAIL → implementar → suite PASS → commit `feat(identity): read client IP from X-Forwarded-For behind trusted LB`.

### Task 3: `Retry-After` con el TTL real y tope de `X-Order-Token`

Deuda del Día 7 que la UI expone directamente (contador del login, enlaces de seguimiento).

**Files:** Modify `services/identity/app/repositories/redis_attempt_store.py`, `services/identity/app/services/login_throttle.py`, `services/orders/app/routers/public_orders.py` (`presented_order_token`); Test `tests/day8/test_retry_after_and_token_cap.py`.

**Interfaces:** `RedisAttemptStore.ttl_seconds(key: str) -> int | None`. `Retry-After` = `max(1, ttl)`; si Redis falla o no hay TTL → `900`. `X-Order-Token` de más de 128 caracteres se trata como ausente (→ `404`, nunca `422`).

- [ ] Tests: `test_retry_after_reflects_remaining_ttl` (forzar TTL 120 con helper de `tests/support/redis_helpers.py` → `1 <= Retry-After <= 120`); `test_retry_after_defaults_when_ttl_unknown`; `test_oversized_order_token_is_404`.
- [ ] FAIL → implementar → suite PASS → commit `fix(identity,orders): real Retry-After TTL and cap X-Order-Token length`.

### Task 4: Revalidar el stream SSE de cocina

**Files:** Modify `services/_common/auth.py` (exponer `resolve_user_from_token`, sin cambiar comportamiento), `services/kitchen/app/services/ticket_broadcaster.py`, `services/kitchen/app/routers/stream.py`; Create `services/kitchen/app/services/stream_authorizer.py`; Test `tests/day8/test_kitchen_stream_revalidation.py`.

**Interfaces:**
- `sse_events(broadcaster, is_disconnected, heartbeat_seconds=15.0, *, still_authorized: Callable[[], Awaitable[bool]] | None = None, revalidate_seconds: float = 60.0) -> AsyncIterator[str]`. Al fallar la revalidación emite `event: revoked\ndata: {}\n\n` y termina.
- `make_stream_authorizer(raw_token: str, allowed_roles: frozenset[str]) -> Callable[[], Awaitable[bool]]`: abre `SessionLocal` propia en `run_in_threadpool`, usa `resolve_user_from_token`; `False` si el token ya no vale, el usuario no está activo, tiene rotación pendiente o perdió el rol.
- Entorno `KDS_STREAM_REVALIDATE_SECONDS` (por defecto 60).

- [ ] Tests: `test_stream_ends_with_revoked_event_when_authorizer_fails` (authorizer falso, `revalidate_seconds=0.01`); `test_stream_keeps_running_while_authorized`; `test_authorizer_false_after_password_change`; `test_authorizer_false_after_role_change`.
- [ ] FAIL → implementar → suite PASS (incluye guardas de arquitectura) → commit `feat(kitchen): revalidate SSE stream session periodically`.

### Task 5: Imágenes listas para Cloud Run

**Files:** Modify los 6 `services/*/Dockerfile` (`CMD` en forma shell: `exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`); Modify `tests/support/architecture_rules.py`, `tests/architecture/test_service_layout.py`.

**Interfaces:** `check_dockerfiles_honor_port(services_root: Path) -> list[str]`.

- [ ] Test `test_every_service_dockerfile_honors_port` (falla hoy en los 6). FAIL → cambiar Dockerfiles → `docker compose up -d --build` + 6 `/health` 200 vía nginx → suite PASS → commit `build: honor $PORT in service images for Cloud Run`.

### Task 6: Migraciones compatibles con MySQL 8 (Cloud SQL)

Las migraciones solo se probaron en MariaDB 11.4.

**Files:** Modify `docker-compose.yml` (servicio `mysql8` en perfil `mysqlcheck`, sin puertos, red interna); Create `scripts/check_mysql8_migrations.ps1`.

- [ ] Script: levanta `mysql8`, corre con la imagen `admin-api` y `DATABASE_URL` apuntando a él `alembic upgrade head` → `alembic downgrade base` → `alembic upgrade head` → `alembic check`, y baja el perfil. Esperado: código 0 y "No new upgrade operations detected".
- [ ] Si falla, arreglar la migración afectada sin cambiar el head en MariaDB (nueva revisión solo si cambia el esquema). Suite PASS → commit `test(db): verify Alembic migrations on MySQL 8`.

## Fase B — Frontend (`frontend/`, Vitest)

Estructura: `src/api/` (HTTP por servicio), `src/auth/`, `src/cart/`, `src/orders/`, `src/kitchen/`, `src/admin/`, `src/pages/`, `src/app/` (router y layout). Cada carpeta: modelo puro + hook/cliente + página.

### Task 7: Andamiaje, cliente HTTP y guardas

**Files:** Create `frontend/{package.json,tsconfig.json,vite.config.ts,index.html,Dockerfile,.dockerignore}`, `frontend/src/main.tsx`, `frontend/src/app/App.tsx`, `frontend/src/api/http.ts`, `frontend/src/api/errors.ts`, `frontend/src/__tests__/architecture.test.ts`, `frontend/src/api/http.test.ts`; Modify `docker-compose.yml` (servicio `frontend-tests`, perfil `test`), `.gitignore` (`frontend/node_modules`, `frontend/dist`).

**Interfaces (Produces):**
- `type ApiErrorCode = "invalid_credentials" | "password_change_required" | "too_many_attempts" | "invalid_command" | "not_found" | "transfer_requires_admin" | "web_order_requires_admin" | "network" | "unknown"`.
- `class ApiError extends Error { status: number; code: ApiErrorCode; detail: string; retryAfterSeconds?: number }`.
- `apiFetch<T>(path: string, opts?: { method?: string; body?: unknown; token?: string; orderToken?: string; signal?: AbortSignal; onUnauthorized?: () => void }) -> Promise<T>`. Error de red → `ApiError(status 0, "network")`.
- Vite: `server.proxy['/api'] = 'http://127.0.0.1:8080'`. `Dockerfile` con etapas `deps`, `test` (`npm ci && npm test -- --run && npx tsc --noEmit`), `build` y `web` (`nginx:1.27-alpine` + `frontend/nginx.spa.conf`, se completa en Task 13).

- [ ] Tests: `parses detail and code`; `429 exposes retryAfterSeconds from header`; `non-JSON error yields code unknown`; `sends Authorization and X-Order-Token only when provided`; `network failure yields code network`; `401 calls onUnauthorized`; guarda `no ts/tsx file over 300 lines` y `no fetch( outside src/api`.
- [ ] FAIL → implementar → `docker compose --profile test run --rm frontend-tests` PASS → commit `feat(frontend): scaffold Vite React TS app with typed API client`.

### Task 8: Sesión de personal, rotación obligatoria y login con 429

**Files:** Create `frontend/src/auth/{sessionStore.ts,AuthProvider.tsx,RequireRole.tsx}`, `frontend/src/api/identity.ts`, `frontend/src/pages/{LoginPage.tsx,PasswordChangePage.tsx}` y sus tests.

**Interfaces (Produces):** `useAuth(): { session: Session | null; login(correo, password): Promise<void>; changePassword(current, next): Promise<void>; logout(): void; authedFetch: typeof apiFetch }` con `type Session = { token: string; role: "ADMIN" | "CASHIER" | "KITCHEN"; nombre: string; mustChangePassword: boolean }`. `<RequireRole roles={[...]}>`: sin sesión → `/staff/login`; `mustChangePassword` → `/staff/password`.

- [ ] Tests: `must_change_password redirects to password page`; `403 password_change_required on any call redirects to password page`; `changePassword replaces stored token`; `401 logs out and clears sessionStorage`; `429 shows countdown and disables submit until zero` (fake timers, `Retry-After: 3`); `invalid_credentials shows generic message` (no revela si el correo existe); `password page hints 12–128 and shows server 422 detail`.
- [ ] FAIL → implementar → PASS → commit `feat(frontend): staff session with forced rotation and login throttling UX`.

### Task 9: Menú público, carrito y modificadores

**Files:** Create `frontend/src/api/catalog.ts`, `frontend/src/cart/{cartModel.ts,useCart.ts}`, `frontend/src/pages/MenuPage.tsx` y tests.

**Interfaces (Produces):** tipos `Category/Product/ModifierGroup/Modifier` espejo de `CatalogCategoryOut` (precios como `string` decimal, nunca `number` para sumar: usar centavos enteros). `validateSelection(group: ModifierGroup, selectedIds: string[]) -> string | null` (mensaje si `< minimo` o `> maximo`); `addLine(cart, line) -> Cart`; `cartTotalCents(cart) -> number` (solo informativo: el servidor recalcula); `toOrderItems(cart) -> OrderItemCreateIn[]` (`modifier_ids`, sin precios).

- [ ] Tests: `min/max validation per group`; `unavailable product cannot be added`; `total uses integer cents ("0.10"+"0.20" = 30)`; `toOrderItems omits prices`; `menu page renders categories in orden`.
- [ ] FAIL → implementar → PASS → commit `feat(frontend): public menu and cart with modifier validation`.

### Task 10: Checkout idempotente y seguimiento con `X-Order-Token`

**Files:** Create `frontend/src/api/orders.ts`, `frontend/src/orders/{trackingStore.ts,submitOrder.ts}`, `frontend/src/pages/{CheckoutPage.tsx,TrackingPage.tsx}` y tests.

**Interfaces (Produces):**
- `submitOrder(items, paymentMethod: "CASH" | "LOCAL_CARD" | "TRANSFER", deps?) -> Promise<{ orderId: string; trackingToken: string }>`: guarda `{key, items}` en `sessionStorage['ryva.pendingOrder']` **antes** de enviar; reintenta hasta 3 veces con la misma clave ante `network` o 5xx (backoff 1 s, 2 s, 4 s); al éxito guarda el token en `trackingStore` y borra la clave pendiente. Al recargar con una clave pendiente, la UI ofrece "reintentar" con esa misma clave.
- `trackingStore`: `save(orderId, token)` (reemplaza), `get(orderId)`, `remove(orderId)`, `list()`.
- `TrackingPage` (`/pedido/:id`): `GET` con `X-Order-Token` cada 10 s mientras el estado no sea `DELIVERED`/`CANCELLED`; `404` → "Pedido no encontrado o enlace caducado" y `remove`. Pedido `PENDING` web: "Esperando confirmación del restaurante". `TRANSFER` con pago `PENDING`: botón "Ya transferí" → `declare`; `DECLARED`: "Transferencia en revisión por el administrador".

- [ ] Tests: `retries with same key after network error`; `200 retry replaces stored token`; `pending key survives reload and is reused`; `404 clears tracking entry`; `declare sends X-Order-Token`; `polling stops at DELIVERED`.
- [ ] FAIL → implementar → PASS → commit `feat(frontend): idempotent checkout and token-based order tracking`.

### Task 11: KDS en tiempo real con `fetch` + `ReadableStream`

**Files:** Create `frontend/src/kitchen/{sseParser.ts,ticketStream.ts,ticketsModel.ts}`, `frontend/src/api/kitchen.ts`, `frontend/src/pages/KdsPage.tsx` y tests.

**Interfaces (Produces):**
- `createSseParser(): { push(chunk: Uint8Array): SseEvent[] }` con `type SseEvent = { event: string; data: string }` (usa `TextDecoder` con `stream: true`; ignora líneas `:`).
- `openTicketStream({ token, onTicket, onRevoked, onStatus, signal, fetchImpl? }) -> void`: backoff 1 s → 30 s (×2, con jitter); en cada (re)conexión llama `onStatus("connected")` para que la página re-sincronice con `GET /tickets`; `401`/`403`/`revoked` → no reconecta y llama `onRevoked`.
- `applyTicketEvent(tickets, event) -> Ticket[]` (upsert por `order_id`; `DELIVERED` sale de la cola).
- Botones por rol: `start`/`ready` para KITCHEN y ADMIN; `deliver` para los tres.

- [ ] Tests: `parser handles split chunks` (cortes en cada byte, incluido dentro de "ñ" y de `\n\n`); `ignores ping comments`; `reconnects and resyncs` (no duplica tickets); `stops on 401 and on revoked event`; `cashier sees deliver but not start`; `uses fetch with Authorization, never EventSource` (guarda: `EventSource` no aparece en `src/`).
- [ ] FAIL → implementar → PASS → commit `feat(frontend): real-time KDS over authenticated fetch stream`.

### Task 12: POS y bandeja ADMIN

**Files:** Create `frontend/src/api/{pos.ts,admin.ts}`, `frontend/src/pages/{PosPage.tsx,AdminOrdersPage.tsx}` y tests. Reusa `cartModel` (Task 9).

**Interfaces (Produces):** `createPosOrder(items, paymentMethod, token)` (clave UUID propia, mismo reintento que Task 10 sin tracking). `listOrders({estado, origen}, token)`, `confirmPayment(paymentId, token)`, `rejectPayment(paymentId, token)`, `acceptOrder(orderId, token)`.

- [ ] Tests: `POS CASH shows sent to kitchen`; `POS TRANSFER shows waiting for admin`; `admin sees confirm/reject on TRANSFER and no accept`; `accept shown only for WEB CASH/LOCAL_CARD and only to ADMIN` (si Task 1 se descarta: también CASHIER); `cashier cannot open admin inbox` (redirige).
- [ ] FAIL → implementar → PASS → commit `feat(frontend): POS and admin payments inbox`.

## Fase C — Integración y despliegue

### Task 13: Servir el SPA en el mismo origen (local)

**Files:** Create `frontend/nginx.spa.conf` (`try_files $uri /index.html`; `/assets/` con `Cache-Control: public, max-age=31536000, immutable`; `index.html` con `no-cache`); Modify `docker-compose.yml` (servicio `web` construido con `target: web`, solo red interna), `gateway/nginx.conf` (`location /` → `web:80`; `location /api/kitchen/stream` con `proxy_buffering off`, `proxy_read_timeout 3600s`; cabecera `Content-Security-Policy: default-src 'self'; connect-src 'self'; frame-ancestors 'none'`); Test `tests/day8/test_gateway_config.py`.

- [ ] Tests (estáticos sobre los archivos): `stream location disables buffering`; `root location proxies to web`; `csp header present`; `spa fallback configured`.
- [ ] FAIL → implementar → `docker compose up -d --build`; humo manual en `http://127.0.0.1:8080`: pedido web TRANSFER → declarar → ADMIN confirma → aparece en KDS en < 2 s sin recargar. Suite backend + frontend PASS → commit `feat(gateway): serve SPA same-origin and tune SSE proxying`.

### Task 14: Kit de despliegue GCP (sin ejecutarlo)

**Files:** Create `deploy/gcp/README.md` (runbook), `deploy/gcp/deploy.ps1` (parametrizado por `-ProjectId -Region -Tag`; por defecto `-WhatIf` imprime los comandos), `deploy/gcp/urlmap.yaml`, `deploy/gcp/cloudrun.env` (solo variables no secretas); Test `tests/day8/test_deploy_kit.py`.

Decisiones que el kit fija:
- Cloud Run por servicio: `--ingress internal-and-cloud-load-balancing`, `--port 8000`, Direct VPC egress (`--network --subnet --vpc-egress private-ranges-only`), `--set-secrets` para `JWT_SECRET_KEY`, `MYSQL_PASSWORD`, `REDIS_PASSWORD`, `INTERNAL_SERVICE_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`.
- identity: `CLIENT_IP_HEADER=x-forwarded-for`, `TRUSTED_PROXY_HOPS=2`, `TRUSTED_PROXY_CIDRS=0.0.0.0/0,::/0`.
- kitchen: `--timeout 3600 --no-cpu-throttling` (stream + suscriptor Redis). notification-worker: `--min-instances 1 --max-instances 1 --no-cpu-throttling` (poller único).
- `web`: imagen `frontend` target `web`. Balanceador: `/` → `web`; `/api/<svc>/*` → servicio con `pathPrefixRewrite: /`; certificado gestionado.
- Cloud Run Jobs con la imagen `admin-api`: `migrate` (`alembic upgrade head`, paso obligatorio antes de desplegar servicios) y `bootstrap-admin` (la contraseña sale una vez en el log del job: el runbook indica rotarla al primer login).
- `REDIS_DB=0` en Memorystore; `DATABASE_URL` no se usa (host privado de Cloud SQL en `MARIADB_HOST`).

- [ ] Tests: `every service deploy uses restricted ingress`; `no secret literal in deploy files` (ningún valor para las 6 claves fuera de `--set-secrets`); `migrate job uses admin-api image`; `urlmap routes every api prefix with rewrite`.
- [ ] FAIL → escribir kit → `deploy.ps1 -WhatIf` imprime todo sin llamar a `gcloud` → suite PASS → commit `docs(deploy): GCP Cloud Run deployment kit`.

### Task 15: README y checkpoint del Día 8

**Files:** Modify `README.md` (frontend, rutas de la SPA, perfiles `test`/`mysqlcheck`, nuevas variables); Create `docs/superpowers/plans/dia8-contexto.md`.

- [ ] Suite backend + frontend completas en verde; anotar conteos reales. Commit `docs: update README and add day 8 checkpoint`. Push solo con aprobación.

---

## Fuera de alcance (deuda que sigue aparcada)

`_role_of` duplicado, `joinedload` que bloquea la fila del rol, conexión Redis por login (revisar con Memorystore si aparece latencia), warning de Starlette/anyio, BD única compartida. Ejecutar el despliegue real (crear recursos y cobrar) queda para cuando el usuario lo apruebe.
