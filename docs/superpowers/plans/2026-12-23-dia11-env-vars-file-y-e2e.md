# Día 11 · `--env-vars-file` y pruebas E2E en navegador real: plan de implementación

> **Para agentes:** SUB-SKILL REQUERIDA: superpowers:executing-plans o superpowers:subagent-driven-development. Pasos con checkbox (`- [ ]`).

**Goal:** Que `deploy.ps1` entregue las variables intactas aunque `gcloud` sea `gcloud.cmd`, y que los flujos críticos del frontend queden probados en un navegador real contra el gateway nginx.

**Architecture:** `deploy.ps1` escribe un YAML temporal por servicio y lo borra en `finally`; se prueba con dobles `.cmd` y `.ps1`. Las E2E viven en `e2e/` (paquete npm propio, Playwright) y corren contra un stack Compose aparte (`ryva-e2e`, puerto 8090), con volúmenes y secretos propios.

**Tech Stack:** PowerShell 5.1; pytest + PyYAML; Docker Compose 5.7; `@playwright/test` 1.66.1 con Microsoft Edge instalado.

**Spec:** petición del Día 11 + `docs/superpowers/plans/dia10-contexto.md` §2–§4.

## Estado verificado (2026-12-23, tras `git fetch`)

- Rama limpia; HEAD y `origin` en `e2dd168`.
- Frontend: **156** en verde y `tsc` limpio, corridos hoy en local.
- Backend: **376 sin volver a comprobar**. Docker Desktop está apagado; se corre en la Tarea 0.
- `gcloud` no está instalado. Edge y Chrome sí.

## Diagnóstico

1. **`^@^`** (`deploy.ps1:119`) lo usan 6 servicios (`:134`) y los 2 jobs (`:184`). `cmd.exe` interpreta `^`; los valores deben ir en un archivo.
2. **`--env-vars-file`:** la referencia de `run jobs deploy` acepta YAML, dice que reemplaza todas las variables (igual que ahora) y la excluye solo con `--set-env-vars`/`--clear-env-vars`; `--set-secrets` está en otro grupo. Para `run deploy` la sinopsis coincide, pero no hay texto literal comprobado. Ninguna página afirma que se combine con `--set-secrets`: queda como comprobación con la CLI real en el runbook.
3. **No hay salto de MySQL en el volumen local.** El stack usa `mariadb:11.4` con `mariadb_data`. `mysql:8.0.46 → 8.4.13` solo cambió el servicio `mysql8` (perfil `mysqlcheck`), que usa `tmpfs`. **No hace falta recrear ni resembrar nada** en desarrollo.
4. **Stack para E2E: aparte.** `docker compose up -d --build` sobre desarrollo mezclaría pedidos de prueba, obligaría a resetear contraseñas dev y leería el `.env` real (con riesgo de avisos a Telegram). Los `container_name` fijos impiden levantar dos copias: se anulan en un override.
5. **`/posprivate` no es una ruta.** Es el nombre del flujo: la pantalla es `/staff/pos` y la API `POST /api/orders/pos`.
6. **`CANCELLED` no lo produce ningún endpoint.** `REJECTED` se prueba de extremo a extremo; en `CANCELLED` se altera solo el campo `estado` de una respuesta real.
7. **Evento perdido del KDS:** no se puede provocar de forma fiable desde fuera sin que el stream reconecte (y al reconectar ya resincroniza). Se retienen los eventos `ticket` dentro del navegador, con el stream real abierto.
8. **`429`:** la clave es `sha256(correo|ip)`. Un correo exclusivo por prueba no bloquea al resto.

## Decisiones propuestas

- **`e2e/` fuera de `frontend/`:** Vitest recogería los `*.spec.ts` y Playwright entraría en la imagen `web`.
- **Playwright en el host, no en Docker:** `crypto.randomUUID()` exige contexto seguro; `http://127.0.0.1` lo es, `http://nginx` no.
- **Edge instalado (`channel: "msedge"`):** no se descarga ningún navegador. `E2E_CHANNEL` permite cambiarlo.
- **Rojo en E2E:** los flujos ya funcionan, así que la prueba nacería en verde. Cada tarea demuestra que detecta el fallo con una **mutación temporal** del frontend: aplicar → reconstruir `web` → rojo → `git restore frontend/src` → reconstruir → verde.
- **Si una E2E descubre un fallo real:** se detiene la tarea y se informa. La corrección va en un commit propio con su prueba.

## Global Constraints

- 1 commit por tarea; TDD. Sin push sin aprobación. Ningún `gcloud` real; despliegue en GCP fuera de este plan.
- Volúmenes: solo pueden borrarse los del proyecto Compose `ryva-e2e`. Los de desarrollo no se tocan.
- Comandos simples, sin `;` ni tuberías. Ningún `.ts`/`.tsx`/`.py` > 300 líneas. Prohibido `EventSource`.
- Dry-run por defecto y preflight (`Assert-DeployInputs`, `Test-SecretsExist`) sin cambios.
- `deploy.ps1` conserva el BOM UTF-8. `check_deploy_preflight.ps1` sigue en ASCII.
- Contratos cerrados: `X-Order-Token` (reemisión, `404`), `CLIENT_IP_HEADER`/`TRUSTED_PROXY_CIDRS`/`TRUSTED_PROXY_HOPS` fail-closed, sesiones revocables, `429` con `Retry-After`, regla P0 de cocina, claves pendientes (24 h web, 2 h POS), scripts y Alembic desde `admin-api`.
- Las contraseñas E2E no se imprimen ni se guardan en archivos versionados.

## Review Focus

1. Un valor con `'`, `: `, `#`, `^`, `&` o `ñ` → llega idéntico y como texto (Tarea 1).
2. `gcloud` falla a mitad del despliegue → no queda ningún YAML y el error visible es el de `gcloud` (Tarea 1).
3. La carpeta temporal tiene espacios → el comando recibe la ruta entera (Tarea 1).
4. Alguien añade un secreto a `cloudrun.env` → el script se niega antes de escribirlo a disco (Tarea 1).
5. Un evento atrasado del KDS llega tras avanzar el ticket → la pantalla vuelve al estado real en ≤ 35 s (Tarea 6).

---

### Tarea 0: Plan y línea base

**Files:** Create este archivo.

- [ ] Arrancar Docker Desktop. Los contenedores de desarrollo con `restart: unless-stopped` pueden volver a levantarse; no se reconstruyen.
- [ ] `docker compose --profile test run --rm --build tests pytest -q -p no:cacheprovider tests` → 376 en verde; anotar el conteo real.
- [ ] `powershell -File scripts/check_deploy_preflight.ps1` → `OK: preflight verificado`.
- [ ] Commit: `docs: day 11 plan`.

### Tarea 1: `--env-vars-file` en `deploy.ps1`

**Files:** Modify `deploy/gcp/deploy.ps1`, `scripts/check_deploy_preflight.ps1`, `deploy/gcp/README.md`. Create `tests/day11/test_deploy_env_file.py`, `tests/support/deploy_env/identity.yaml`, `tests/support/deploy_env/notification-worker.yaml`.

**Interfaces (Produces), en `deploy.ps1`:**
```powershell
function Get-EnvVars([string]$Service)          # [ordered] común + servicio; throw si una clave es un secreto
function ConvertTo-EnvYaml($Vars)               # string: una línea `CLAVE: 'valor'` por variable, fin de línea LF
function Invoke-GcloudWithEnv { param([string]$Service, [string[]]$Arguments) }
```

Reglas fijadas:
- Comillas simples YAML; `'` se duplica. Un carácter de control en un valor → `throw`.
- Archivo `ryva-env-<servicio>-<guid>.yaml` en `[IO.Path]::GetTempPath()`, UTF-8 **sin** BOM. La extensión importa: `gcloud` también admite formato ENV.
- `Invoke-GcloudWithEnv` añade `--env-vars-file <ruta>`, llama a `Invoke-Step` y borra en `finally`. Un fallo al borrar da `Write-Warning`, nunca tapa el error original.
- Dry-run: no crea archivo; imprime `--env-vars-file <temporal>` y debajo el YAML con sangría, para poder revisar los valores.
- La lista de claves prohibidas sale de `$CommonSecrets + $TelegramSecrets`. `web` sigue sin variables.
- `$JobCommon` pierde `--set-env-vars`; los dos `jobs deploy` pasan por `Invoke-GcloudWithEnv 'admin-api'`. Los `jobs execute` siguen en `Invoke-Step`.

- [ ] **Rojo, dobles.** En `check_deploy_preflight.ps1`:
  - `TEMP` y `TMP` apuntan a `<stubs>\con espacio` durante la prueba y se restauran en `finally`.
  - El doble `gcloud.cmd` copia el archivo de `--env-vars-file` a `<stubs>\<ryva-servicio o job>.yaml`, y sale con 1 si existe `<stubs>\fail-<nombre>`.
  - Un segundo doble, `gcloud.ps1`, hace lo mismo. Los casos nuevos corren con cada uno.

  | Caso | Esperado |
  |---|---|
  | `TelegramAdminChatId` = `-100: 'x' #1 ^&@ ` + `[char]0xF1` | `ryva-notification-worker.yaml` igual byte a byte al archivo de referencia (LF) |
  | despliegue correcto | `ryva-identity.yaml` igual a su referencia; 8 YAML capturados (6 servicios + 2 jobs); ninguna llamada contiene `--set-env-vars` ni `^@^`; ningún YAML contiene los nombres de los 6 secretos |
  | `fail-ryva-orders` | error `Falló (1)`; `kitchen` no se despliega; cero `ryva-env-*` en `TEMP` |
  | `fail-ryva-migrate` | ningún servicio desplegado; cero `ryva-env-*` |
  | sin `-Execute` | cero llamadas; cero `ryva-env-*`; la salida contiene `TRUSTED_PROXY_CIDRS: '0.0.0.0/0,::/0'` |
  | despliegue correcto | cero `ryva-env-*` al terminar |

- [ ] **Rojo, pytest** (`test_deploy_env_file.py`):
```python
def test_reference_yaml_matches_cloudrun_env(service): # identity, notification-worker
    parsed = yaml.safe_load(reference(service))
    assert parsed == expected_env(service)              # común + sección, con los parámetros del script de prueba
    assert all(type(value) is str for value in parsed.values())   # "3306" y "true" siguen siendo texto

def test_deploy_never_uses_inline_env_vars():
    assert "--set-env-vars" not in ps1() and "^@^" not in ps1()

def test_env_file_is_always_removed():
    body = function_body("Invoke-GcloudWithEnv")
    assert "finally" in body and "Remove-Item" in body

def test_env_vars_reject_secret_keys():
    body = function_body("Get-EnvVars")
    assert "$CommonSecrets" in body and "$TelegramSecrets" in body and "throw" in body
```
- [ ] Correr ambos. Esperado: fallan por `--set-env-vars` y por los YAML inexistentes.
- [ ] Implementar. El rechazo de secretos se comprueba además a mano, con una copia de `deploy/gcp` en el scratchpad y `JWT_SECRET_KEY=x` en `[common]`, en dry-run → error antes de escribir nada.
- [ ] Verde: el script, y `pytest tests/day8 tests/day9 tests/day10 tests/day11` en el contenedor.
- [ ] Runbook: quitar el «Bloqueante» y añadir la comprobación previa a `-Execute` con la CLI real: `gcloud run deploy --help` y `gcloud run jobs deploy --help` listan `--env-vars-file`; tras el primer job, `gcloud run jobs describe ryva-migrate` muestra variables **y** secretos.
- [ ] Commit: `feat(deploy): pass env vars through a temporary yaml file`.

### Tarea 2: Stack E2E aislado

**Files:** Create `docker-compose.e2e.yml`, `scripts/e2e_stack.ps1`, `tests/day11/test_e2e_stack.py`. Modify `.gitignore` (`e2e/node_modules/`, `e2e/test-results/`, `e2e/playwright-report/`), `.dockerignore` (`e2e`).

**Interfaces (Produces):** `scripts/e2e_stack.ps1 -Action up|down|web`
- `up`: crea `.env.e2e` si falta, `up -d --build --wait`, `alembic upgrade head` desde `admin-api`.
- `web`: reconstruye solo `web` (para las mutaciones).
- `down`: `down -v` del proyecto fijo `ryva-e2e` y borra `.env.e2e`.
- Todos los comandos usan `docker compose -p ryva-e2e --env-file .env.e2e -f docker-compose.yml -f docker-compose.e2e.yml`.

Override: en todos los servicios que arrancan, `container_name: !reset null` y `env_file: !override [.env.e2e]` donde hoy usan `.env`. No publica puertos nuevos: `NGINX_PORT=8090`.

`.env.e2e` parte de `.env.example` (ya ignorado por `.env.*`): secretos aleatorios, `NGINX_PORT=8090`, `NOTIFICATION_MODE=simulator`, `KDS_STREAM_REVALIDATE_SECONDS=5`. El valor por defecto de 60 s no cambia.

- [ ] **Rojo** (cargador YAML que entienda `!reset` y `!override`):
```python
def test_e2e_never_reads_the_real_env(): ...        # cada servicio base con env_file queda en [".env.e2e"]
def test_e2e_has_no_fixed_container_names(): ...    # cada servicio sin perfil con container_name queda anulado
def test_e2e_keeps_identity_proxy_settings(): ...   # el override no toca TRUSTED_PROXY_* ni CLIENT_IP_HEADER
def test_stack_script_only_touches_its_project(): ... # toda llamada compose lleva "-p", "ryva-e2e"; nunca "prune"
```
- [ ] Implementar y correr `powershell -File scripts/e2e_stack.ps1 -Action up`. Verificar: `http://127.0.0.1:8090/health` → `healthy`; `docker volume ls` muestra los volúmenes de desarrollo intactos y los nuevos con prefijo `ryva-e2e_`.
- [ ] `down` y `up` otra vez: funciona desde cero.
- [ ] Commit: `test(e2e): isolated compose stack`.

### Tarea 3: Arnés de Playwright

**Files:** Create `e2e/package.json`, `e2e/package-lock.json`, `e2e/tsconfig.json`, `e2e/playwright.config.ts`, `e2e/global-setup.ts`, `e2e/support/api.ts`, `e2e/support/pages.ts`, `e2e/support/network.ts`, `e2e/tests/smoke.spec.ts`.

**Interfaces (Produces):**
```ts
// support/api.ts — llamadas directas al gateway
type Role = "ADMIN" | "CASHIER" | "KITCHEN";
type Staff = { id: string; correo: string; password: string; token: string };
adminToken(): string;                                                 // lo deja global-setup en process.env
createStaff(role: Role, opts?: { rotated?: boolean }): Promise<Staff>; // rotated = true por defecto
kitchenOrderIds(token: string): Promise<string[]>;
trackingStatus(orderId: string, token: string): Promise<number>;
// support/pages.ts
loginAs(page: Page, staff: Staff): Promise<void>;                     // por la pantalla de login
addProduct(page: Page, nombre: string, modificadores: string[]): Promise<void>;
// support/network.ts — el servidor procesa la petición y el navegador nunca ve la respuesta
type Lost = { key: string; status: number; body: any };
loseResponses(page: Page, path: string): Promise<{ lost: Lost[]; restore(): Promise<void> }>;
```

- `loseResponses`: `route.fetch()`, anotar, `route.abort("connectionreset")`. Cada envío hace 4 intentos (~7 s).
- `global-setup`: comprueba `/health`; corre `seed_demo --reset-dev-passwords` en `admin-api` del proyecto `ryva-e2e`; rota la cuenta ADMIN por API. Si falla, no vuelca la salida del seeder.
- Los usuarios se crean por `POST /api/admin/users` con correos únicos `e2e-<uuid>@ryva-burgers.com`; ninguna prueba comparte cuenta.
- Config: `baseURL http://127.0.0.1:8090`, `workers: 1`, `retries: 0`, `timeout: 90_000`, `trace: "retain-on-failure"`, `channel: process.env.E2E_CHANNEL ?? "msedge"`. Negarse si `baseURL` no es `127.0.0.1`.

- [ ] **Rojo:** `smoke.spec.ts`: el menú muestra «RYVA Clasica» y la respuesta trae la CSP del gateway; un `CASHIER` creado entra y acaba en `/staff/pos`. Falla porque no existe el arnés.
- [ ] `npm install --save-exact --save-dev @playwright/test@1.66.1 typescript@5.7.2 @types/node@22.10.2` en `e2e/`, con `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1`.
- [ ] Implementar. `npm --prefix e2e run typecheck` y `npm --prefix e2e test` → verde.
- [ ] Commit: `test(e2e): playwright harness against the gateway`.

### Tarea 4: Checkout web (`TRANSFER` y dos pestañas)

**Files:** Create `e2e/tests/checkout-transfer.spec.ts`, `e2e/tests/checkout-tabs.spec.ts`.

- [ ] **`TRANSFER` de principio a fin** (un KDS abierto con `KITCHEN` durante toda la prueba):
  1. Enviar con respuestas perdidas → 4 envíos con la misma clave, estados `201, 200, 200, 200` y el mismo `id`; aparece «Pedido sin confirmar».
  2. Recargar y «Reintentar envío» → `/pedido/<id>`, con el mismo `id`.
  3. `trackingStatus`: los 4 tokens perdidos → `404`; el guardado en `ryva.orders` → `200`. La URL no contiene el token.
  4. «Ya transferí» → «Transferencia en revisión por el administrador».
  5. No está en `kitchenOrderIds` ni en el KDS. `POST /accept` con token `ADMIN` → `403` (transferencia sin confirmar).
  6. El `ADMIN` pulsa «Confirmar pago» en `/staff/admin` → el ticket aparece en el KDS en < 10 s, sin recargar; el seguimiento pasa a «Pedido aceptado».
- [ ] **Completar en una pestaña:** A pierde el envío; B abre `/checkout` con otro carrito y también lo ofrece. A lo completa → en B desaparece sin recargar y conserva su carrito.
- [ ] **Fix #2:** B abre `/checkout` (2 artículos, `TRANSFER`) **antes** de que falle A (1 artículo, `CASH`). Falla A y después B → B ofrece «2 artículos, Transferencia bancaria». Al reintentar, B usa su propia clave; el pendiente de A sigue en A.
- [ ] **Mutaciones** (cada una pone en rojo su prueba): quitar `trackingStore.save` en `submitOrder.ts`; quitar `webPending.onRemoved`; `own() ?? loadPendingOrder()` → `loadPendingOrder()`.
- [ ] `git restore frontend/src`, `-Action web`, verde. Commit: `test(e2e): web checkout recovery and transfer flow`.

### Tarea 5: POS

**Files:** Create `e2e/tests/pos.spec.ts`.

- [ ] **Respuesta perdida:** venta `CASH` con respuestas perdidas → recargar → «Reintentar envío» → «Enviado a cocina»; 5 envíos con una sola clave y un solo `id`; `kitchenOrderIds` crece exactamente en 1.
- [ ] **Fix #3, `REJECTED`:** venta `TRANSFER` perdida → el `ADMIN` rechaza el pago → reintentar → alerta «Este pedido fue rechazado: no se preparará.», sin «Enviado a cocina» y sin ticket.
- [ ] **Fix #3, `CANCELLED`:** igual, cambiando `estado` a `CANCELLED` en la respuesta real → «Este pedido fue cancelado: no se preparará.». El comentario de la prueba explica que ningún endpoint cancela hoy.
- [ ] **`CASHIER`:** `POST /api/orders/orders/<id web CASH>/accept` → `403 web_order_requires_admin`; el pedido sigue `PENDING` y fuera de cocina; `/staff/admin` no muestra la bandeja.
- [ ] **Mutaciones:** `resumePosOrder` con clave nueva; quitar la rama `REFUSED`.
- [ ] Restaurar, reconstruir, verde. Commit: `test(e2e): pos recovery and cashier limits`.

### Tarea 6: KDS

**Files:** Create `e2e/support/holdTickets.ts`, `e2e/tests/kds.spec.ts`.

**Interfaces (Produces):** `holdTickets(page: Page): Promise<{ hold(): Promise<void>; release(): Promise<void> }>`. Con `addInitScript` envuelve `window.fetch` solo para `/api/kitchen/stream`: retiene los bloques SSE `event: ticket` y deja pasar pings y `revoked`; `release` los entrega en orden. Sin `EventSource`.

- [ ] **En vivo:** una venta POS aparece en < 5 s sin recargar.
- [ ] **Fix #1, evento omitido:** retener, vender → el ticket no está a los 3 s y aparece en ≤ 35 s; sigue habiendo **una** sola petición a `/stream` (prueba que fue la resincronización y no una reconexión).
- [ ] **Evento retrasado:** con el ticket ya traído por la resincronización, pulsar «Empezar» y liberar el evento viejo `ACCEPTED` → la pantalla acaba en «En preparación» en ≤ 35 s, con un solo ticket. No se exige que nunca parpadee: hoy los eventos no llevan versión.
- [ ] **Sesión revocada:** el `ADMIN` hace `PATCH activo=false` sobre ese `KITCHEN` → `/staff/login` en ≤ 15 s; `ryva.session` vacío; en los 5 s siguientes no hay peticiones nuevas a `/stream` ni a `/tickets`.
- [ ] **Mutaciones:** quitar el `setInterval` de resincronización; `onRevoked` vacío.
- [ ] Restaurar, reconstruir, verde. Commit: `test(e2e): kds live updates, resync and revocation`.

### Tarea 7: Auth

**Files:** Create `e2e/tests/auth.spec.ts`.

- [ ] **Rotación:** `createStaff("CASHIER", { rotated: false })` → el login lleva a `/staff/password`; ir a `/staff/pos` devuelve allí; `GET /api/kitchen/tickets` con ese token → `403 password_change_required`; tras rotar entra en `/staff/pos` y el token anterior da `401`.
- [ ] **`429`:** correo exclusivo, 5 fallos → «Correo o contraseña incorrectos»; el 6.º → alerta con segundos entre 1 y 900, que bajan; «Entrar» deshabilitado. Desde otra pestaña, otro usuario entra sin problema.
- [ ] **Mutaciones:** ignorar `mustChangePassword` en `RequireRole`; `setWaitSeconds(0)`.
- [ ] Restaurar, reconstruir, verde. Commit: `test(e2e): password rotation and login lockout`.

### Tarea 8: Cierre

**Files:** Create `docs/superpowers/plans/dia11-contexto.md`. Modify `README.md` (estado, sección Pruebas con las E2E, runbook sin bloqueante).

- [ ] `git diff e2dd168 --stat -- frontend/src services backend gateway` → vacío, salvo correcciones aprobadas aparte.
- [ ] Todo en verde: backend (376 + nuevas), frontend (156), `check_deploy_preflight.ps1`, y la suite E2E **dos veces seguidas** sobre el mismo stack (sin dependencia del orden ni de datos previos).
- [ ] Revisión final independiente del diff completo; corregir lo importante.
- [ ] `powershell -File scripts/e2e_stack.ps1 -Action down`; los volúmenes de desarrollo siguen.
- [ ] Commit: `docs: day 11 checkpoint`. Push solo con aprobación.

## Fuera de este plan

- Primer despliegue en GCP y cualquier `gcloud` real.
- Repetir `create` del balanceador tras un fallo a medias.
- `-AdminName` con comas o metacaracteres de `cmd` (`&`, `^`): va en `--args`, no en las variables. Usar un nombre simple hasta corregirlo.
- E2E en CI: el repositorio no tiene CI.
