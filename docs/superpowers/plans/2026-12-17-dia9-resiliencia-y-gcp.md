# Día 9 · Resiliencia del frontend y preflight de GCP — Plan de implementación

> **Para agentes:** SUB-SKILL REQUERIDA: superpowers:subagent-driven-development o superpowers:executing-plans. Pasos con checkbox (`- [ ]`).

**Goal:** Cerrar los tres pendientes de UX/resiliencia del Día 8, endurecer la revalidación del stream KDS, fijar `mysql:8.0` a un parche exacto, sacar las herramientas de test de las imágenes de producción y que `deploy.ps1` no pueda ejecutarse a medias.

**Architecture:** Frontend: la sesión compara el token usado con el vigente antes de cerrar nada; la clave pendiente del checkout pasa a `localStorage` con caducidad y se descarta ante un `4xx` definitivo. Backend: `sse_events` limita cada revalidación con un timeout y, tras 3 fallos seguidos, termina el stream sin `revoked` para que el cliente reconecte y vuelva a autenticarse. Deploy: guardas previas en `deploy.ps1` fijadas con pruebas estáticas.

**Tech Stack:** React 18 + TS + Vitest; FastAPI + pytest; PowerShell 5.1 (deploy); Docker Compose.

**Spec:** `docs/superpowers/plans/dia8-contexto.md` §4 + petición del Día 9 (este plan).

## Contexto

- Estado verificado: `feat/sprint01-fullstack-gcp` limpia, `0 0` frente a `origin`, HEAD `8ca7b88`. Backend 336 / frontend 88 en verde según el checkpoint (se vuelven a correr en la Tarea 0).
- Supuestos (el usuario no respondió): bloque 2 = **preflight de despliegue** (no las pruebas de flujo completo); MySQL = **seguir en 8.0 con un parche exacto** (8.0 llegó a su fin de vida en abril de 2026: queda anotado como decisión pendiente, 8.4 LTS); **POS fuera** (sigue en la deuda).
- Diagnóstico:
  1. `AuthProvider.authedFetch` (`frontend/src/auth/AuthProvider.tsx:66`) llama a `store(null)` ante cualquier `401`, aunque el token que lo provocó ya no sea el vigente. Lo mismo pasa con `password_change_required` y con `onRevoked: logout` en `KdsPage.tsx:39`.
  2. `submitOrder.send` (`frontend/src/orders/submitOrder.ts:40`) guarda la clave antes de enviar y solo la borra si sale bien: tras un `422`/`409`, «Reintentar envío» repite el mismo fallo.
  3. La clave vive en `sessionStorage`: si se cierra la pestaña se pierde, y un envío nuevo usa otra clave → pedido duplicado.
  4. `_authorization_holds` (`services/kitchen/app/services/ticket_broadcaster.py:68`) espera sin límite a `asyncio.to_thread(...)`: una BD colgada bloquea los pings y la detección de desconexión; cada revalidación nueva abre otro hilo.
  5. `docker-compose.yml:229` usa `image: mysql:8.0` (flotante).
  6. `cryptography` **sí se usa en todas las imágenes Python**: PyMySQL la necesita para `caching_sha2_password`/`sha256_password` (el plugin por defecto de MySQL 8 y Cloud SQL), y los 6 servicios conectan a la BD. Se queda, con un comentario que lo explique. Lo que sobra en producción es `pytest` (y `httpx` solo lo usa `notification-worker` en runtime, así que se queda en la base).
  7. `deploy.ps1 -Execute` arranca aunque queden `<CLOUD_SQL_PRIVATE_IP>`/`<DOMINIO>` sin rellenar y no comprueba que existan los secretos antes de construir y subir las imágenes.

## Global Constraints

- 1 commit por tarea, TDD (rojo → verde → commit). Mensajes en el estilo del repo (`fix(frontend): …`, `feat(kitchen): …`).
- Ningún `.ts`/`.tsx`/`.py` > 300 líneas (guardas de arquitectura existentes). Prohibido `EventSource`.
- Frontend: `cd frontend; npx vitest run; npx tsc --noEmit`. Backend: `docker compose --profile test run --rm tests pytest -q -p no:cacheprovider tests`.
- Nada de `gcloud ... -Execute` real: el despliegue cuesta dinero y requiere aprobación aparte.
- No hacer push sin aprobación.

## Review Focus

1. Otro usuario inicia sesión mientras sigue en vuelo una petición del anterior → la nueva sesión sobrevive al `401`/`403` tardío (Tarea 1).
2. Hay dos pestañas abiertas en el checkout con el mismo carrito → comparten la clave en `localStorage` y el servidor devuelve el mismo pedido; no hay duplicado (Tarea 3).
3. `429` o error de red al crear el pedido → la clave **no** se borra; solo se borra con un `4xx` definitivo (Tarea 2).
4. `createdAt` corrupto, en el futuro o de hace más de 24 h → se ignora y se borra; nunca rompe la página (Tarea 3).
5. BD colgada y el cliente se desconecta → el generador termina igual (sigue comprobando `is_disconnected`) y no acumula hilos (Tarea 4).

---

### Tarea 0: Plan del Día 9 en el repo

**Files:** Create `docs/superpowers/plans/2026-12-17-dia9-resiliencia-y-gcp.md` (copia de este plan).

- [ ] Correr ambas suites y anotar los conteos (esperado: 336 y 88 en verde).
- [ ] Commit: `docs: day 9 plan`.

### Tarea 1: Un 401/403 tardío de un token anterior no toca la sesión vigente

**Files:** Modify `frontend/src/auth/AuthProvider.tsx`, `frontend/src/pages/KdsPage.tsx`. Test `frontend/src/auth/AuthProvider.test.tsx`.

**Interfaces:**
- Produces: `logout(token?: string): void`. Sin argumento cierra la sesión siempre; con `token`, solo si `sessionRef.current?.token === token`.
- `authedFetch` captura `usedToken = opts.token ?? active?.token` antes de `await`. `onUnauthorized` → `logout(usedToken)`; `password_change_required` marca `mustChangePassword` solo si `sessionRef.current?.token === usedToken`.
- `KdsPage`: `onRevoked: () => logout(token)`.

- [ ] **Test (rojo):**
  - `late 401 from a previous token keeps the new session`: sesión `tok-old`; la llamada con `tok-old` queda colgada (fetch diferido); `login` devuelve `tok-new`; se resuelve el `401` → `storedSession()?.token === "tok-new"` y sigue visible «zona protegida».
  - `late 403 password_change_required from a previous token does not flag the new session` → `storedSession()?.mustChangePassword === false`.
  - `logout(token) ignores a token that is no longer current`.
  - Los 5 tests existentes siguen verdes (un `401` del token vigente sigue cerrando sesión).
- [ ] `npx vitest run src/auth` → FAIL; implementar; → PASS; `npx tsc --noEmit`.
- [ ] Commit: `fix(frontend): ignore 401/403 from a superseded staff token`.

### Tarea 2: Un 4xx definitivo descarta la clave pendiente

**Files:** Modify `frontend/src/api/retry.ts`, `frontend/src/orders/submitOrder.ts`, `frontend/src/pages/CheckoutPage.tsx`. Test `frontend/src/orders/submitOrder.test.ts`, `frontend/src/pages/CheckoutPage.test.tsx`.

**Interfaces:**
- Produces (`retry.ts`): `isWorthResuming(err: unknown): boolean` = `isTransient(err)` o `status` ∈ {408, 429}.
- `send()`: en el `catch`, si `!isWorthResuming(err)` → `clearPendingOrder()`, y luego relanza.

- [ ] **Test (rojo):** en `submitOrder.test.ts`: `422 clears the pending key`, `409 clears the pending key`, `429 keeps the pending key`, `network failure after all retries keeps the pending key`. En `CheckoutPage.test.tsx`: `after a 422 there is no "Reintentar envío", the cart is kept and a new submit uses a new key` (el body del segundo POST trae otra `idempotency_key`; el alert contiene «Revisa tu pedido»).
- [ ] FAIL → implementar → PASS.
- [ ] Commit: `fix(frontend): drop pending order key after a definitive 4xx`.

### Tarea 3: La clave pendiente sobrevive al cierre de la pestaña

**Files:** Create `frontend/src/orders/pendingStore.ts` (+ `pendingStore.test.ts`). Modify `submitOrder.ts`, `CheckoutPage.tsx`, `CheckoutPage.test.tsx`.

**Interfaces:**
- Produces: `PENDING_TTL_MS = 24 * 60 * 60 * 1000`; `loadPending(now?: number): PendingOrder | null`; `savePending(p: PendingOrder, now?: number): void`; `clearPending(): void`. Se guarda en `localStorage["ryva.pendingOrder"]` como `{ ...PendingOrder, createdAt }`.
- `loadPending` migra un valor antiguo de `sessionStorage["ryva.pendingOrder"]` (y lo borra de allí), ignora y borra valores corruptos, sin `createdAt`, con `createdAt > now` o con más de 24 h.
- `submitOrder.ts` reexporta `loadPendingOrder`/`clearPendingOrder` desde aquí (las firmas públicas no cambian).
- `CheckoutPage`: mientras `busy`, registra un `beforeunload` que llama a `preventDefault()` (el navegador avisa antes de cerrar); lo quita al terminar.

- [ ] **Test (rojo):** `pending survives in localStorage (new tab sees it)`, `expired pending (>24 h) is ignored and removed`, `future or missing createdAt is ignored`, `legacy sessionStorage value is migrated`, `corrupt JSON is ignored`; en `CheckoutPage`: `pending from a previous tab shows "Reintentar envío" on mount` y `beforeunload is prevented only while sending`.
- [ ] FAIL → implementar → PASS; `npx tsc --noEmit`.
- [ ] Actualizar la línea `/checkout` del README («la clave pendiente se guarda 24 h en `localStorage`»).
- [ ] Commit: `fix(frontend): keep pending order key across tab close`.

### Tarea 4: Timeout en la revalidación del stream KDS

**Files:** Modify `services/kitchen/app/services/ticket_broadcaster.py`, `services/kitchen/app/services/stream_authorizer.py`, `services/kitchen/app/routers/stream.py`, `.env.example`, `deploy/gcp/cloudrun.env`. Test `tests/day9/test_kds_revalidation_timeout.py`.

**Interfaces:**
- `sse_events(..., revalidate_timeout: float = 5.0, max_failed_checks: int = 3)`. Cada `still_authorized()` va dentro de `asyncio.wait_for(..., revalidate_timeout)`. Si hay timeout o excepción → warning y fallo **abierto** (el stream sigue). Con `max_failed_checks` fallos seguidos, el stream termina **sin** `event: revoked` (el cliente reconecta, y al conectar vuelve a autenticarse). Un éxito reinicia el contador.
- `make_stream_authorizer`: guarda el futuro en vuelo; si el anterior sigue corriendo, no abre otro hilo y lanza `TimeoutError` (cuenta como fallo).
- `stream_revalidate_timeout_seconds()` lee `KDS_STREAM_REVALIDATE_TIMEOUT_SECONDS` (por defecto 5) con la misma validación que `stream_revalidate_seconds()`; extraer `_positive_float_env(name, default)` y reutilizarla en las dos.

- [ ] **Test (rojo)**, con valores pequeños (heartbeat 0.05 s, revalidación 0.01 s, timeout 0.02 s):
  - `hung authorizer does not block pings`: `still_authorized` no termina nunca y se recibe `": ping\n\n"`.
  - `three consecutive failed checks end the stream without revoked`.
  - `a successful check resets the failure count`.
  - `disconnect ends the stream while a check hangs` (Review Focus 5).
  - `authorizer does not start a second thread while one is in flight` (función bloqueada con `threading.Event`; cuenta 1 llamada).
  - `invalid KDS_STREAM_REVALIDATE_TIMEOUT_SECONDS falls back to 5`.
- [ ] FAIL → implementar → PASS (suite backend completa).
- [ ] Documentar la variable en el README (§Configuración) y en `.env.example`.
- [ ] Commit: `fix(kitchen): bound KDS stream revalidation with a timeout`.

### Tarea 5: `mysql:8.0` fijado a un parche exacto

**Files:** Modify `docker-compose.yml`, `scripts/check_mysql8_migrations.ps1` (comentario), `deploy/gcp/README.md`. Test `tests/day9/test_image_pins.py`.

- [ ] **Test (rojo):** `test_mysql_check_image_is_pinned_to_a_patch`: la imagen del servicio `mysql8` cumple `^mysql:8\.0\.\d+$`; `test_deploy_readme_names_same_mysql_patch`: `deploy/gcp/README.md` contiene la misma versión `8.0.<n>` como versión de Cloud SQL.
- [ ] Elegir `<n>` = el último parche de 8.0 publicado en Docker Hub que también ofrezca Cloud SQL (`gcloud sql instances describe` → `databaseVersion`, o la versión por defecto de `MYSQL_8_0` al crear la instancia). Confirmarlo con el usuario si las dos fuentes no coinciden.
- [ ] Fijar la versión, correr `.\scripts\check_mysql8_migrations.ps1` → `upgrade → downgrade → upgrade → check` en verde.
- [ ] Anotar en el README de deploy: 8.0 está fuera de soporte desde abril de 2026; la migración a 8.4 LTS queda como decisión pendiente.
- [ ] Commit: `chore(db): pin MySQL 8 check image to an exact patch`.

### Tarea 6: Herramientas de test fuera de las imágenes de producción

**Files:** Modify `services/requirements.base.txt`, `tests/Dockerfile`. Create `tests/requirements.txt`. Test `tests/day9/test_requirements.py`.

- [ ] **Test (rojo):** `test_runtime_requirements_have_no_test_runner` (la base no incluye `pytest`); `test_cryptography_kept_for_pymysql_mysql8_auth` (`cryptography` sigue en la base, con un comentario que mencione `caching_sha2_password`); `test_tests_image_installs_test_requirements` (`tests/Dockerfile` instala `tests/requirements.txt`, que hace `-r` a la base).
- [ ] Mover `pytest==8.3.4` (y lo que el runner instale aparte, p. ej. `pyyaml`, si `tests/Dockerfile` lo añade a mano) a `tests/requirements.txt`. `httpx` se queda en la base (lo usa `telegram_client.py` en runtime).
- [ ] `docker compose build` + suite backend + `.\scripts\check_mysql8_migrations.ps1` (demuestra que el login a MySQL 8 sigue funcionando con `cryptography`).
- [ ] Commit: `chore(deps): keep test runner out of service images`.

### Tarea 7: Preflight de `deploy.ps1` y runbook del primer despliegue

**Files:** Modify `deploy/gcp/deploy.ps1`, `deploy/gcp/README.md`. Test `tests/day9/test_deploy_preflight.py`.

**Interfaces (deploy.ps1):**
- `function Assert-DeployInputs`: con `-Execute` (y sin `-WhatIf`), lanza un error que lista cada parámetro cuyo valor siga siendo `^<.+>$`. Se llama antes de `== 1.`.
- `function Test-SecretsExist`: para cada nombre `ryva-…` sacado de `$CommonSecrets` + `$TelegramSecrets`, `Invoke-Step 'gcloud' @('secrets','versions','describe','latest','--secret',<name>,'--project',$ProjectId)`. Va como paso `== 0. Preflight`, antes de construir.
- Con `-RunBootstrapAdmin`, también rechaza `<CORREO_ADMIN>`.

- [ ] **Test estático (rojo):** `test_execute_refuses_placeholders` (existe `Assert-DeployInputs`, compara con `^<.+>$` y se invoca antes de `'== 1.`); `test_preflight_checks_every_secret` (todo nombre de secreto de las dos tablas pasa por `Test-SecretsExist`, antes de `docker build`); los tests del Día 8 siguen en verde.
- [ ] Implementar. Verificación manual en Windows: `.\deploy\gcp\deploy.ps1 -ProjectId p -Tag t -Execute` falla **sin ejecutar ningún comando** y nombra `SqlPrivateIp`, `RedisHost`, `TelegramAdminChatId` y `Domain`. Sin `-Execute`, imprime `[WhatIf] gcloud secrets versions describe …` para los 6 secretos.
- [ ] Runbook en `deploy/gcp/README.md`: lista de comprobación del primer despliegue (secretos creados → IAM `secretAccessor` → `-WhatIf` revisado → aprobación → `-Execute` → job `ryva-migrate` → `-RunBootstrapAdmin`) y verificación posterior: los `*.run.app` responden 403/404 desde Internet; 6 logins fallidos con un `X-Forwarded-For` falsificado dan `429` por la IP real (`CLIENT_IP_HEADER=x-forwarded-for`, `TRUSTED_PROXY_HOPS=2`, `TRUSTED_PROXY_CIDRS` válido solo con el ingreso restringido).
- [ ] Commit: `feat(deploy): preflight placeholders and secrets before -Execute`.

### Tarea 8: Checkpoint del Día 9

**Files:** Create `docs/superpowers/plans/dia9-contexto.md`. Modify `README.md` (estado: Día 9).

- [ ] Correr ambas suites + `check_mysql8_migrations.ps1`; anotar los conteos reales.
- [ ] Checkpoint: commits, contratos nuevos (`KDS_STREAM_REVALIDATE_TIMEOUT_SECONDS`, clave pendiente en `localStorage` con 24 h, `logout(token)`), y la deuda que queda (POS sin clave persistente, MySQL 8.0 sin soporte → 8.4, `X-Forwarded-For` en varias líneas, la carrera de la re-sincronización del KDS, la deuda del Día 7, las pruebas de flujo completo del frontend).
- [ ] Commit: `docs: day 9 checkpoint`. Push solo con aprobación.

## Verificación final

- `cd frontend; npx vitest run; npx tsc --noEmit` → todo verde (88 + ~15 nuevos).
- `docker compose --profile test run --rm tests pytest -q -p no:cacheprovider tests` → 336 + ~11 nuevos.
- `docker compose --profile test run --rm --build frontend-tests`.
- `.\scripts\check_mysql8_migrations.ps1` con la imagen fijada.
- Humo manual: login A → abrir el KDS → login B en la misma pestaña → B sigue dentro; checkout con un producto inválido (422) → sin «Reintentar envío»; cortar la red en mitad del envío, cerrar la pestaña y abrir `/checkout` → aparece «Reintentar envío» y no se duplica el pedido.
- `deploy.ps1 -Execute` con placeholders → se niega sin ejecutar nada.
