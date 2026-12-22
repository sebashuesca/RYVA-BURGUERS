# Día 10 · Idempotencia del POS, límites de BD y MySQL 8.4: plan de implementación

> **Para agentes:** SUB-SKILL REQUERIDA: superpowers:executing-plans o superpowers:subagent-driven-development. Pasos con checkbox (`- [ ]`).

**Goal:** Que ningún reintento (web o POS) duplique un pedido, que una BD colgada no agote los hilos de los servicios y que el kit de GCP quede listo para un primer despliegue sobre MySQL 8.4 LTS.

**Architecture:** El almacén de claves pendientes pasa de una ranura única a una entrada de `localStorage` por clave, y lo comparten checkout y POS con prefijos distintos. El engine de `_common/db.py` recibe timeouts de conexión, lectura y escritura. `deploy.ps1` valida parámetros y estado de los secretos, y se prueba de verdad con dobles de `gcloud`/`docker`.

**Tech Stack:** React 18 + TS + Vitest; FastAPI + SQLAlchemy + PyMySQL + pytest; PowerShell 5.1; Docker Compose.

**Spec:** `docs/superpowers/plans/dia9-contexto.md` §2 y §4 + petición del Día 10.

## Estado verificado (2026-12-22, tras `git fetch`)

- `feat/sprint01-fullstack-gcp` limpia, HEAD `acbf120`, `0 0` frente a `origin`: los 10 commits del Día 9 **ya están en `origin`**. `dia9-contexto.md` §1 aún dice «sin push» (se corrige en la Tarea 0).
- 355 / 107 son los conteos del checkpoint; no se han vuelto a correr hoy (Tarea 0).
- `docker-compose.yml` usa `mysql:8.0.46`. `gcloud` no está instalado en esta máquina.

## Diagnóstico

1. **POS, duplicado real (lo más grave).** `createPosOrder` (`frontend/src/api/pos.ts:18`) genera una clave por llamada. Si se pierde la respuesta, `PosPage` muestra «No se pudo enviar. Reintenta.» con el carrito intacto, y el segundo clic usa **otra clave**: en efectivo o tarjeta, dos comandas en cocina. No hace falta recargar la página.
2. **Checkout, dos pestañas.** Solo hay una ranura (`ryva.pendingOrder`). Comprobar la clave al borrar no basta: `savePending` de la pestaña B **sobrescribe** la clave de A, y A la pierde igualmente. Por eso se guarda una entrada por clave.
3. **«Reintentar envío» obsoleto.** `CheckoutPage` lee el pendiente solo al montar.
4. **`changePassword`** (`AuthProvider.tsx:66`) hace `store(null)` ante un `401` aunque la sesión ya sea otra. Además, un éxito tardío hace `store(next)` y pisa la sesión nueva.
5. **BD colgada.** `create_db_engine` (`services/_common/db.py:31`) no fija timeouts. El timeout de 5 s del KDS libera el stream, no el hilo; tampoco están limitados los hilos de las demás peticiones.
6. **Preflight.** `Assert-DeployInputs` acepta `''` y `'  '`; `Test-SecretsExist` solo mira el código de salida, no `state`. Las pruebas actuales leen el texto del script, no lo ejecutan.
7. **Cloud SQL** (documentación oficial consultada hoy):
   - La página de versiones lista 8.0.46 como parche por defecto, pero el enum `SqlDatabaseVersion` llega a `MYSQL_8_0_45`: `MYSQL_8_0_46` **puede ser rechazado**.
   - 8.0 entra en **soporte extendido, con cargo automático, el 1 de enero de 2027**.
   - 8.4 tiene soporte regular; parche actual 8.4.13; valor del enum `MYSQL_8_4` (sin variantes de parche). `mysql:8.4.13` existe en Docker Hub.
   - 8.4 se crea por defecto en edición **Enterprise Plus**: hay que pasar `--edition=enterprise` si no se quiere.
   - 8.4 usa `caching_sha2_password` por defecto: `cryptography` ya está en la base.

## Decisiones propuestas

- **Bloque 2 = POS + MySQL 8.4.** No necesitan acceso externo. No hay instancia creada ni datos que migrar, así que cambiar ahora es lo más barato. Si se rechaza 8.4, la Tarea 7 se reduce a usar `MYSQL_8_0` en el runbook y conservar `mysql:8.0.46` en compose.
- **Fuera:** despliegue real (necesita proyecto, facturación, dominio y aprobación) y pruebas E2E del frontend (candidatas al Día 11, sobre un POS y un checkout ya estables).
- **Pendiente del POS: 2 h** en `localStorage`, no 24 h: reintentar al día siguiente mandaría comida a cocina para alguien que ya se fue.

## Global Constraints

- 1 commit por tarea; TDD (rojo → verde → commit). Sin push sin aprobación. Ningún comando `gcloud` real.
- Ningún `.ts`/`.tsx`/`.py` > 300 líneas. Prohibido `EventSource`. Comandos simples, sin `;` ni tuberías complejas.
- Contratos cerrados que no se tocan:
  - Tokens revocables (`ver` + `token_version`), `403 password_change_required`, `429` con `Retry-After` real.
  - `X-Order-Token` (máx. 128, reemisión en el reintento idempotente), vista pública recortada, `404` ante pedido ajeno o sin token.
  - Ningún pedido web público ni `TRANSFER` (incluido POS) entra a cocina sin el `ADMIN`; `CASHIER` solo opera `/posprivate` en efectivo/tarjeta.
  - KDS con `fetch` + `ReadableStream`, revalidación de 5 s, cierre sin `revoked` tras 3 fallos seguidos.
  - `CLIENT_IP_HEADER` / `TRUSTED_PROXY_CIDRS` / `TRUSTED_PROXY_HOPS` fallan cerrado en el arranque.
  - Scripts y Alembic siempre desde `admin-api`.
- Frontend (desde `frontend/`): `npx vitest run` y `npx tsc --noEmit`. Backend: `docker compose --profile test run --rm tests pytest -q -p no:cacheprovider tests`.

## Review Focus

1. Un `401`/`403` en el POS llega **después** de un intento cuya respuesta se perdió → la clave se conserva, porque el pedido pudo crearse (Tarea 3).
2. Dos pestañas envían carritos distintos a la vez y ambas pierden la respuesta → cada una reintenta con su propia clave (Tarea 1).
3. Un pendiente del Día 9 guardado en el navegador al actualizar → se migra conservando su `createdAt` (Tarea 1).
4. La migración Alembic tarda más que el timeout de lectura → no se corta: `alembic/env.py` crea su propio engine (Tarea 5).
5. Un secreto con `latest` deshabilitado → el script se detiene antes de construir y nombra todos los secretos afectados (Tarea 6).

---

### Tarea 0: Plan y estado real

**Files:** Create este archivo. Modify `docs/superpowers/plans/dia9-contexto.md` (§1: commits en `origin`, HEAD `acbf120`; §5 paso 2).

- [ ] Correr ambas suites. Esperado: 355 y 107 en verde; anotar el conteo real.
- [ ] Commit: `docs: day 10 plan`.

### Tarea 1: Una entrada de pendiente por clave

**Files:** Modify `frontend/src/orders/pendingStore.ts`, `submitOrder.ts`, `frontend/src/pages/CheckoutPage.tsx`. Test `pendingStore.test.ts`, `submitOrder.test.ts`, `CheckoutPage.test.tsx`.

**Interfaces (Produces):**
```ts
type PendingStore = {
  save(p: PendingOrder, now?: number): void;
  load(now?: number): PendingOrder | null;              // el más antiguo vigente
  get(key: string, now?: number): PendingOrder | null;
  findSame(items: OrderItemCreateIn[], method: PaymentMethod, now?: number): PendingOrder | null;
  clear(key: string): void;
};
createPendingStore(opts: { prefix: string; ttlMs: number; legacyKey?: string }): PendingStore
webPending = createPendingStore({ prefix: "ryva.pendingOrder.", ttlMs: PENDING_TTL_MS, legacyKey: "ryva.pendingOrder" })
clearPendingOrder(key: string): void
resumePendingOrder(key: string, deps?: SubmitDeps): Promise<SubmittedOrder>
```
- Cada entrada es `localStorage[prefix + key]`. Así no hay lectura-modificación-escritura entre pestañas.
- `legacyKey`: la entrada de `localStorage` (Día 9) conserva `createdAt`; la de `sessionStorage` (Día 8) toma la hora actual. Se borran tras migrar. Siguen la caducidad y el margen de reloj de 60 s.
- `submitOrder` busca con `findSame`; `resumePendingOrder` usa la clave mostrada y rechaza con `PendingGoneError` si ya no existe.

- [ ] **Tests (rojo):**
  - `two tabs with different carts keep both keys`: guardar A y B; `clear(B)` → `get(A)` sigue.
  - `clear(key) leaves other pendings untouched`.
  - `load returns the oldest and drops only expired entries`.
  - `day 9 single-slot value is migrated keeping createdAt`.
  - `submitOrder with cart A reuses A's key even if B was stored later`.
  - Adaptar los tests existentes a las firmas nuevas sin quitar aserciones.
- [ ] Verlos fallar → implementar → suite y `tsc` en verde.
- [ ] Commit: `fix(frontend): store one pending order per idempotency key`.

### Tarea 2: Ocultar «Reintentar envío» si otra pestaña lo resolvió

**Files:** Modify `pendingStore.ts`, `CheckoutPage.tsx`. Test `pendingStore.test.ts`, `CheckoutPage.test.tsx`.

**Interfaces (Produces):** `PendingStore.onRemoved(key: string, cb: () => void): () => void`. Escucha `storage` y llama a `cb` si `event.key === prefix + key && event.newValue === null`, o si `event.key === null` (`localStorage.clear()`).

- `CheckoutPage` se suscribe a la clave mostrada y hace `setPending(load())`. No reacciona a pendientes **nuevos** de otras pestañas: bloquearían un carrito distinto.
- `PendingGoneError` → alerta «Ese envío ya se resolvió en otra pestaña.» y se oculta la sección.

- [ ] **Tests (rojo):** `pending resolved in another tab hides "Reintentar envío" and enables submit`; `removal of another key does nothing`; `retry of a vanished pending explains it and sends nothing` (0 llamadas a `fetch`); `listener is removed on unmount`.
- [ ] Rojo → verde → commit: `fix(frontend): hide stale pending order resolved in another tab`.

### Tarea 3: Clave de idempotencia persistente en el POS

**Files:** Create `frontend/src/orders/submitPosOrder.ts` (+ test). Modify `frontend/src/api/pos.ts`, `frontend/src/pages/PosPage.tsx`. Test `api/pos.test.ts`, `pages/PosPage.test.tsx` (nuevo).

**Interfaces:**
- Consumes: `createPendingStore` (Tarea 1), `onRemoved` (Tarea 2).
- Produces:
```ts
createPosOrder(fetcher: Fetcher, items, method, key: string, deps?: { sleep?: Sleep }): Promise<StaffOrder>
posPending = createPendingStore({ prefix: "ryva.pendingPos.", ttlMs: 2 * 60 * 60 * 1000 })
submitPosOrder(fetcher, items, method, deps?): Promise<StaffOrder>
resumePosOrder(fetcher, key, deps?): Promise<StaffOrder>
```
- La clave se borra al tener éxito o con un `4xx` definitivo, **excepto `401` y `403`**: el servidor los responde antes de mirar la idempotencia, así que no prueban que el pedido no exista. `408`, `429`, red, `5xx` y errores que no son `ApiError` también la conservan.
- `PosPage` muestra «Pedido sin confirmar» con «Reintentar envío» y «Descartar», y desactiva «Enviar pedido» mientras haya pendiente. Al reintentar con éxito vacía el carrito solo si coincide con lo pendiente. Los mensajes de cocina/`TRANSFER` siguen saliendo de `order.estado`.

- [ ] **Tests (rojo):**
  - `a second attempt after a lost response reuses the same key` (dos POST, misma `idempotency_key`).
  - `pending POS order is offered after a reload`.
  - `401 and 403 keep the key`; `422 clears the key`.
  - `POS pending expires after 2 h`; `web and POS pendings do not mix`.
  - `resumed TRANSFER still shows waiting for admin`.
- [ ] Rojo → verde. Actualizar la fila `/staff/pos` del README.
- [ ] Commit: `fix(frontend): persist POS idempotency key across retries and reloads`.

### Tarea 4: `changePassword` solo toca la sesión que lo pidió

**Files:** Modify `frontend/src/auth/AuthProvider.tsx`. Test `AuthProvider.test.tsx`.

- `401` distinto de `invalid_credentials` → `logout(active.token)`.
- Éxito → `store(next)` solo si `sessionRef.current?.token === active.token`; si no, devuelve `next` sin guardarlo.

- [ ] **Tests (rojo):** `late 401 from changePassword keeps the new session`; `late success of changePassword does not replace another session`. De control, ya en verde: `401 from the current token still logs out`, `invalid_credentials keeps the session`.
- [ ] Rojo → verde → commit: `fix(frontend): scope changePassword result to the session that asked`.

### Tarea 5: Timeouts de conexión y lectura en la BD

**Files:** Create `services/_common/env.py`. Modify `services/_common/db.py`, `services/kitchen/app/routers/stream.py`, `.env.example`, `deploy/gcp/cloudrun.env`, `README.md`. Test `tests/day10/test_db_timeouts.py`.

**Interfaces (Produces):**
- `positive_float_env(name: str, default: float) -> float`: se mueve desde `stream.py`, con el mismo comportamiento (valor inválido → defecto + warning).
- `db_connect_args(url) -> dict`: MySQL → `connect_timeout` (`DB_CONNECT_TIMEOUT_SECONDS`, 5) y `read_timeout`/`write_timeout` (`DB_READ_TIMEOUT_SECONDS`, 10). SQLite → `{"check_same_thread": False}`.
- El límite es por lectura de socket, no por transacción. Un `COMMIT` cuya respuesta se pierde da `5xx`; el reintento con la misma clave devuelve el mismo pedido.
- Una espera de bloqueo InnoDB (50 s por defecto) pasa a cortarse a los 10 s.

- [ ] **Tests (rojo):**
  - `test_hung_server_fails_within_timeout`: socket local que acepta y nunca responde, timeouts de 0.3 s → `OperationalError` en < 3 s. Se ejecuta en un hilo `daemon` con `join(5)` para que el rojo no cuelgue la suite.
  - `test_slow_query_is_cut`: `SELECT SLEEP(3)` contra MariaDB con lectura de 0.5 s → `OperationalError`, y la siguiente consulta del mismo engine funciona.
  - `test_defaults_and_invalid_values`: 5/10; `abc`, `0`, `-1`, `inf` → defecto.
  - `test_sqlite_url_gets_no_mysql_args`.
  - `test_alembic_engine_has_no_read_timeout`: `alembic/env.py` no usa `create_db_engine` ni `db_connect_args`.
- [ ] Rojo → verde (suite completa). Commit: `fix(db): bound connect and read time of the shared engine`.

### Tarea 6: Preflight de `deploy.ps1` probado con dobles

**Files:** Modify `deploy/gcp/deploy.ps1`, `deploy/gcp/README.md`. Create `scripts/check_deploy_preflight.ps1`. Test `tests/day10/test_deploy_preflight_strict.py`.

- `Assert-DeployInputs` rechaza `[string]::IsNullOrWhiteSpace($v)` o `^<.+>$` en todos los parámetros de texto: `ProjectId`, `Tag`, `Region`, `Repository`, `Network`, `Subnet`, `ServiceAccountName`, `SqlPrivateIp`, `RedisHost`, `TelegramAdminChatId`, `AdminEmail`, `AdminName` y, sin `-SkipLoadBalancer`, `Domain`.
- `Test-SecretsExist` añade `--format value(state)` y exige `ENABLED`. Revisa los 6 y lanza **un** error con `nombre (estado)` de cada fallo; si `gcloud` falla, el estado es `NO ENCONTRADO`. Sin `-Execute` solo imprime.
- `check_deploy_preflight.ps1` crea `gcloud.cmd` y `docker.cmd` falsos en una carpeta temporal y reduce `PATH` a esa carpeta y `System32`. **Aborta si `Get-Command gcloud` o `docker` no resuelve dentro de la carpeta temporal.** Restaura `PATH` y borra la carpeta en `finally`.

- [ ] **Casos del script (rojo):** parámetro vacío → falla con 0 llamadas; parámetro en blanco → ídem; un secreto `DISABLED` y otro `DESTROYED` → falla nombrando ambos, 0 llamadas a `docker`; secreto inexistente → falla; los 6 `ENABLED` con `-SkipBuild -SkipLoadBalancer` → llega a `ryva-migrate`.
- [ ] **Test estático (rojo):** la lista de parámetros revisados coincide con los `[string]` del bloque `param`; el preflight compara con `ENABLED`; ambos `.ps1` con tildes tienen BOM.
- [ ] Rojo → verde, con las pruebas de los días 8 y 9 en verde. Commit: `feat(deploy): reject blank inputs and disabled secrets in preflight`.

### Tarea 7: MySQL 8.4 LTS como objetivo (requiere tu decisión)

**Files:** Modify `docker-compose.yml`, `scripts/check_mysql8_migrations.ps1` (comentario), `deploy/gcp/README.md`, `deploy/gcp/cloudrun.env` (comentario), `README.md`, `tests/day9/test_image_pins.py`.

- [ ] **Test (rojo):** la imagen cumple `^mysql:8\.4\.\d+$`; el runbook contiene `--database-version=MYSQL_8_4`, `--edition=enterprise` y el parche verificado, y no contiene `MYSQL_8_0`.
- [ ] Fijar `mysql:8.4.13`. Correr `.\scripts\check_mysql8_migrations.ps1`. Esperado: `upgrade → downgrade → upgrade → check` y «OK». Si `alembic check` detecta diferencias, corregirlas con su propia prueba sin cambiar el esquema en MariaDB.
- [ ] Runbook: Cloud SQL elige el parche con `MYSQL_8_4`; tras crear la instancia, comparar `databaseInstalledVersion` con el parche de compose. Explicar el coste de Enterprise Plus y retirar la deuda de 8.0.
- [ ] Commit: `chore(db): target MySQL 8.4 LTS`.

### Tarea 8: Revisión final y checkpoint

**Files:** Create `docs/superpowers/plans/dia10-contexto.md`. Modify `README.md` (estado: Día 10).

- [ ] Correr todo: backend, `npx vitest run`, `npx tsc --noEmit`, `docker compose --profile test run --rm --build frontend-tests`, `check_mysql8_migrations.ps1` y `check_deploy_preflight.ps1`.
- [ ] Revisión de `acbf120..HEAD` con un revisor nuevo, incluyendo Review Focus. Corregir lo crítico e importante con prueba en rojo.
- [ ] Humo en navegador con el stack local: POS con la red cortada → reintento → un solo ticket en cocina; checkout en dos pestañas.
- [ ] Checkpoint con conteos reales, contratos y deuda. Commit: `docs: day 10 checkpoint`. Mostrar el resumen y esperar aprobación para el push.

## Deuda que sigue abierta

- Despliegue real en GCP. `deploy.ps1` usa `create` en el balanceador: si falla a medias, repetirlo choca con lo ya creado (hoy se resuelve a mano).
- Pruebas de flujo completo del frontend (propuesta para el Día 11).
- `localStorage` inaccesible (modo privado) rompe el checkout; `X-Forwarded-For` en varias líneas; carrera de re-sincronización del KDS; deuda del Día 7.
