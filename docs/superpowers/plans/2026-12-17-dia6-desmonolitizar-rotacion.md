# Día 6 — Desarmar `order_service`, capas en identity/catalog y rotación obligatoria

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eliminar los últimos monolitos (`_common/order_service.py`, `main.py` de identity y catalog), hacer que `must_change_password` bloquee de verdad y dejar `seed_demo` con credenciales usables, todo protegido por guardas de arquitectura.

**Architecture:** Reglas puras en `_common/domain/` (sin SQLAlchemy ni FastAPI), SQL en `_common/repositories/` o en el `repositories/` de cada servicio, orquestación en `_common/use_cases/`, HTTP solo en `routers/` y `dependencies/`. Los errores de negocio son `DomainError` que `register_domain_error_handlers` traduce a `{"detail","code"}`.

**Tech Stack:** Python 3.12, FastAPI 0.115.6, SQLAlchemy 2.0.36, argon2-cffi 23.1, PyJWT, pytest 8.3.4 en Docker (`docker compose --profile test run --rm tests`).

**Spec:** Mensaje de arranque del Día 6 y reglas vigentes de los planes del Día 4 y del Día 5.

## Global Constraints

- Todo secreto vive en `.env`; nada hardcodeado en código, pruebas ni commits.
- Webhooks de Telegram: bloqueos de negocio → `200 {"ok": false}`; `401/403/503` solo para fallos del secret.
- Compose limpio: nada de servicios de prueba fuera de `profiles: ["test"]`.
- Entrada a cocina: web público → PENDING + alerta outbox; TRANSFER (web o POS) → PENDING hasta confirmación ADMIN; POS con CASH/LOCAL_CARD → ACCEPTED + Redis.
- KDS: `PENDING -> ACCEPTED -> PREPARING -> READY -> DELIVERED`.
- `main.py` ≤ 40 líneas; ningún `.py` de `services/**` (sin alembic) > 300 líneas; cero SQL en routers; cero FastAPI en `services/`, `_common/domain`, `_common/use_cases`, `_common/repositories`; cero `except` sin `logger.`/`raise`.
- Cero regresiones: los textos `detail` y los códigos HTTP actuales se conservan (las respuestas solo ganan el campo `code`).
- 1 commit por tarea, mensaje por `git commit -F`.

## Review Focus

1. Token emitido **antes** de la rotación usado contra orders/admin/kitchen → debe dar 403 `password_change_required` en todos, no solo en identity.
2. `get_optional_user` (pedidos web con token opcional) con usuario pendiente de rotación → 403, nunca degradar a anónimo.
3. Pedido con modificador duplicado entre `modifier_ids` y `modifiers[]`, producto inexistente o no disponible → mismos 404/422 y mismos textos que hoy.
4. `seed_demo` re-ejecutado → no regenera ni imprime credenciales de cuentas existentes salvo `--reset-dev-passwords`; bloqueado con `ENVIRONMENT=production`.
5. Cambio de contraseña con la actual incorrecta, igual a la actual, < 12 caracteres o que contenga el usuario del correo → rechazado sin modificar el hash.

---

### Task 1: Desarmar `_common/order_service.py`

**Files:**
- Create: `services/_common/domain/order_entry.py`, `services/_common/domain/order_pricing.py`, `services/_common/repositories/product_repository.py`, `services/_common/use_cases/create_order.py`, `services/catalog/app/repositories/menu_repository.py`, `services/catalog/app/services/menu_service.py`
- Delete: `services/_common/order_service.py`
- Modify: `services/orders/app/routers/public_orders.py`, `services/orders/app/routers/staff_orders.py`, `services/catalog/app/main.py` (solo el import, el resto en Task 2)
- Test: `tests/day6/test_order_entry_policy.py`, `tests/day6/test_order_pricing.py`, `tests/day6/test_order_errors_characterization.py`, `tests/architecture/test_service_layout.py`

**Interfaces:**
- Produces:
  - `decide_entry(*, direct_pos: bool, payment_method: str) -> EntryDecision` con `EntryDecision(order_status, payment_status, alert_admin: bool, publish_to_kitchen: bool)` (dataclass frozen).
  - `price_items(items_in, products: dict[UUID, Product]) -> PricedOrder` con `PricedOrder(total: Decimal, items: list[PricedItem])`; lanza `NotFoundError("Producto no encontrado: <id>")` e `InvalidCommandError` con los textos actuales (duplicados, no disponible, modificador inválido, rango del grupo).
  - `load_products_for_order(db, product_ids) -> dict[UUID, Product]`.
  - `create_order(db, payload, *, actor_user_id=None, direct_pos=False) -> tuple[Order, bool]` (mismo contrato que `create_order_tx`).
  - Catalog: `build_menu(db) -> list[CatalogCategoryOut]`.

- [ ] **Step 1: Caracterización en verde sobre el código actual.** `test_order_errors_characterization.py`: producto inexistente → 404 `"Producto no encontrado: <id>"`; no disponible → 422 `"El producto 'X' no está disponible"`; duplicado → 422 `"No se permiten modificadores duplicados en un mismo item"`; modificador ajeno → 422; grupo fuera de rango → 422 con el texto actual. Correr: PASS.
- [ ] **Step 2: Pruebas de dominio en rojo.** `test_order_entry_policy.py` parametrizado con la tabla completa:

  | direct_pos | método | order | payment | alert | kitchen |
  |---|---|---|---|---|---|
  | False | CASH / LOCAL_CARD / TRANSFER | PENDING | PENDING | True | False |
  | True | CASH / LOCAL_CARD | ACCEPTED | CONFIRMED | False | True |
  | True | TRANSFER | PENDING | PENDING | True | False |

  `test_order_pricing.py`: total con extras y cantidad, y cada error con su texto, sin BD (objetos `Product`/`Modifier` en memoria). Guardas: `_common/order_service.py` no existe y `_common/domain/*.py` no importa `sqlalchemy` ni `fastapi`. Correr: FAIL por `ModuleNotFoundError` y la guarda.
- [ ] **Step 3: Implementar** los módulos de Interfaces; `create_order` solo orquesta (idempotencia → repo → `price_items` → `decide_entry` → persistencia → outbox si `alert_admin` → publicar si `publish_to_kitchen`). `list_public_catalog` se muda a catalog (único consumidor).
- [ ] **Step 4: Suite completa en verde** (caracterización del Step 1 incluida, sin tocarla).
- [ ] **Step 5: Commit** `refactor(orders): split order_service into domain, repositories and use cases` (incluye este plan).

### Task 2: identity y catalog en capas

**Files:**
- Create: `services/identity/app/{__init__,main}.py` + `routers/auth.py`, `services/auth_service.py`, `schemas/auth.py` (`LoginIn`, `TokenOut` se mudan desde `_common/schemas.py`); `services/catalog/app/routers/menu.py`, `schemas/menu.py` (`Catalog*Out` se mudan desde `_common/schemas.py`)
- Create: `services/_common/repositories/user_repository.py` (`get_active_user_by_email`, `get_active_user_by_id`), usado por `_common/auth.py` y por identity
- Test: `tests/day6/test_identity_catalog_characterization.py`, `tests/architecture/test_service_layout.py`

**Interfaces:**
- Produces: `login(db, correo, password) -> TokenOut` (lanza `AuthenticationError`, 401, code `invalid_credentials`, detail `"Credenciales inválidas"`); `AuthenticationError` en `_common/domain/errors.py` y en `http_errors.py`.

- [ ] **Step 1: Caracterización en verde:** `/login` OK/401, `/me` con y sin token, `/menu` (solo categorías activas y productos disponibles, orden por `orden,nombre`, grupos ordenados), `/categories`, `/products`.
- [ ] **Step 2: Rojo:** agregar `identity` y `catalog` a `LAYERED_SERVICES`. FAIL: "main.py define rutas".
- [ ] **Step 3: Implementar** las capas; `main.py` de ambos solo cablea.
- [ ] **Step 4: Suite completa en verde.**
- [ ] **Step 5: Commit** `refactor(identity,catalog): move routes out of main.py into layers`.

### Task 3: Rotación obligatoria + `seed_demo` usable + admin inicial

**Files:**
- Create: `services/_common/security/passwords.py` (`hash_password`, `verify_password`, `validate_new_password(new, *, current, correo)`), `services/identity/app/routers/password.py`, `services/identity/app/services/password_service.py`, `backend/scripts/bootstrap_admin.py`
- Modify: `services/_common/auth.py` (dependencias), `services/_common/domain/errors.py` + `http_errors.py` (`PasswordChangeRequired` 403 `password_change_required`), `backend/scripts/seed_demo.py`, `tests/support/factories.py`, `tests/test_day3_core.py` (helper local)
- Test: `tests/day6/test_password_rotation.py`, `tests/day6/test_seed_credentials.py`

**Interfaces:**
- Produces:
  - `get_current_user` lanza `PasswordChangeRequired` si `user.must_change_password` (leído de BD en cada request, así que el bloqueo aplica a orders, admin, kitchen y a `get_optional_user`).
  - `get_current_user_pending_ok`: solo para `GET /me` y `POST /password/change`.
  - `POST /password/change {current_password, new_password}` → `TokenOut` nuevo con `must_change_password=false`. Contraseña actual incorrecta → 401 `invalid_credentials`; política fallida → 422 `invalid_command`.
  - Política: 12–128 caracteres, distinta de la actual, sin la parte local del correo.
  - `seed_demo`: cuentas dev nuevas → contraseña `secrets.token_urlsafe(18)` impresa **una sola vez** por `stdout` (nunca `logging`, nunca a archivo), `must_change_password=True`. `--reset-dev-passwords` regenera e imprime las existentes. Sin flag, una re-ejecución no imprime nada.
  - `bootstrap_admin.py --email X --nombre Y`: crea el primer ADMIN con contraseña generada e impresa una vez, `must_change_password=True`; se niega si ya existe un ADMIN activo. Permitido en producción (es el único camino del primer admin).

- [ ] **Step 1: Rojo** `test_password_rotation.py`: usuario pendiente → login 200 con `must_change_password=true`; ese token en `/me` → 200; en `orders /pos`, `admin /orders`, `kitchen /tickets` → 403 `password_change_required`; pedido web con ese token → 403; cambio con actual incorrecta → 401 y el hash no cambia; cada regla de la política → 422; cambio válido → nuevo token funciona en todos los servicios, el viejo también (mismo usuario, ya rotado) y la contraseña vieja ya no autentica.
- [ ] **Step 2: Rojo** `test_seed_credentials.py` (con `capsys` y `caplog`): primera corrida imprime 3 credenciales que sirven para `/login`; segunda corrida no imprime nada; `--reset-dev-passwords` imprime nuevas y las viejas dejan de servir; ninguna contraseña aparece en `caplog`; `ENVIRONMENT=production` → `RuntimeError`. `bootstrap_admin`: imprime y sirve; segunda vez se niega.
- [ ] **Step 3: Ajustar factories:** `create_user_and_login(..., must_change_password=False)`. Las pruebas de personal ya operativo usan cuentas rotadas; solo las de rotación usan `True`. Igual en el helper de `test_day3_core.py`.
- [ ] **Step 4: Implementar** y correr suite completa en verde.
- [ ] **Step 5: Commit** `feat(identity): enforce password rotation and print seed credentials once`.

### Task 4: Endurecer guardas de arquitectura

**Files:**
- Modify: `tests/support/architecture_rules.py`, `tests/architecture/test_service_layout.py`

- [ ] **Step 1: Rojo con violaciones fabricadas en `tmp_path`** para cada regla nueva:
  - `check_layer_purity(root)`: `_common/domain` sin `sqlalchemy`/`fastapi`/`starlette`; `_common/use_cases` y `_common/repositories` sin `fastapi`/`HTTPException`.
  - `check_http_adapters_allowlist(common_dir)`: en `_common/`, solo `auth.py`, `http_errors.py` y `health.py` pueden importar FastAPI.
  - `check_forbidden_modules(root)`: `_common/order_service.py` no puede volver a existir.
  - `check_routers_skip_repositories(app_dir)`: un router no importa `repositories` directamente cuando el servicio tiene `services/`. Se audita primero: si admin o kitchen lo hacen hoy, se corrige en este mismo commit.
  - `LAYERED_SERVICES` cubre los 6 servicios; tamaño ≤ 300 y `except` también sobre `backend/scripts`.
- [ ] **Step 2: Correr sobre el código real**, corregir lo que aparezca y dejar todo en verde.
- [ ] **Step 3: Commit** `test(architecture): cover identity, catalog and _common layer purity`.

### Task 5: Verificación de cierre (sin commit salvo hallazgos)

- [ ] Suite completa 3 veces en Docker con el perfil test.
- [ ] `docker compose up -d --build`; `/health` de los 6 servicios vía nginx (`127.0.0.1:8080`).
- [ ] Recorrido real: `seed_demo --reset-dev-passwords` → login con la cuenta de cocina → `/api/kitchen/tickets` da 403 → `/api/identity/password/change` → `/api/kitchen/tickets` da 200.
- [ ] Búsqueda de secretos en `origin/feat/sprint01-fullstack-gcp..HEAD`, `.env` sin trackear y `git status` limpio; luego ofrecer el push.
