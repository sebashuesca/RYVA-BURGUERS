# Día 7: sesiones revocables, alta de personal segura y superficie pública cerrada

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cerrar los huecos de seguridad que dejó abiertos el Día 6. Al rotar o editar a un usuario, sus tokens viejos dejan de servir. El alta de personal desde admin-api ya no puede saltarse la rotación. Los endpoints públicos de pedidos dejan de exponer datos a quien solo conozca un UUID o una clave de idempotencia. El login queda limitado contra fuerza bruta.

**Architecture:** Se mantienen las capas del Día 6. Las reglas puras van en `_common/domain/`, el SQL en `repositories/`, la orquestación en `services/` o `_common/use_cases/` y el HTTP solo en `routers/` y `dependencies/`. Los nuevos errores de negocio son subclases de `DomainError` que `http_errors.py` traduce a `{"detail","code"}`. El servicio `orders` gana sus propias carpetas `services/` y `schemas/`, como los demás.

**Tech Stack:** Python 3.12, FastAPI 0.115.6, SQLAlchemy 2.0.36, Alembic, PyJWT, Redis 7 y pytest 8.3.4 en Docker (`docker compose --profile test run --rm tests pytest -q -p no:cacheprovider tests`).

**Spec:** Diagnóstico del Día 7 (sección de abajo) y las reglas vigentes de `docs/superpowers/plans/dia6-contexto.md` §3.

## Diagnóstico (estado real al 2026-12-17, HEAD `8c79451`, 0 commits por delante de origin)

| # | Hallazgo | Dónde | Riesgo |
|---|---|---|---|
| D1 | El JWT no lleva versión. Tras rotar la contraseña, el token viejo sigue valiendo hasta 480 min. Lo mismo pasa al cambiar el rol o volver a exigir la rotación. | `_common/security/tokens.py`, `identity/app/services/password_service.py` | Alto |
| D2 | `POST /api/admin/users` acepta contraseñas de 8 caracteres (la política pide 12) y permite `must_change_password=false`. `PATCH` también permite apagarlo. El alta de personal se salta la rotación del Día 6. | `admin-api/app/schemas/users.py:17,19,26`, `services/user_service.py:31-33` | Alto |
| D3 | `GET /orders/{id}`, `GET /orders/by-idempotency/{key}` y `POST /orders/{id}/payment/declare` son anónimos. `idempotency_key` admite 4 caracteres, así que es adivinable. Además, un `POST /orders` repetido con la clave de otro cliente devuelve el pedido ajeno. | `orders/app/routers/public_orders.py`, `_common/schemas.py:64` | Alto |
| D4 | La respuesta pública `OrderOut` expone `user_id`, `idempotency_key`, `confirmado_por` y `actor_id` del historial. | `_common/schemas.py:110-122` | Medio |
| D5 | El login no tiene límite de intentos (ni en nginx ni en la app). | `identity/app/routers/auth.py`, `gateway/nginx.conf` | Medio |
| D6 | Hay una regla de negocio en el router (`_ensure_pos_origin_is_staff` lanza `HTTPException`). `orders` no tiene `services/` ni `schemas/` y depende de `_common/schemas.py`. | `orders/app/routers/public_orders.py:21-27` | Arquitectura |
| D7 | `tests/test_day3_core.py` tiene 415 líneas; la guarda de 300 líneas no cubre `tests/`. El README sigue en el "Día 1". | `tests/`, `README.md` | Mantenimiento |

Fuera de alcance del Día 7 (se proponen para el Día 8+): el frontend (la rama se llama `fullstack-gcp` y no hay cliente), el despliegue en GCP (no hay Cloud Run, Cloud SQL ni Cloud Build) y el acoplamiento por `_common/models` con BD única entre servicios.

## Global Constraints

- Todo secreto vive en `.env`; nada hardcodeado en código, pruebas ni commits.
- `main.py` ≤ 40 líneas; ningún `.py` > 300 líneas (desde la Task 5 también en `tests/`). Cero SQL en routers; los routers no importan `repositories`. Cero FastAPI en `services/`, `_common/domain`, `_common/use_cases` y `_common/repositories`. Todo `except` loggea o re-lanza.
- Entrada a cocina sin cambios: web y TRANSFER → PENDING hasta confirmación ADMIN; POS con CASH/LOCAL_CARD → ACCEPTED + Redis. KDS: `PENDING → ACCEPTED → PREPARING → READY → DELIVERED`.
- Webhook de Telegram: un bloqueo de negocio responde `200 {"ok": false}`; `401/403/503` solo para fallos del secret.
- Política de contraseña única para todos los caminos (`_common/domain/password_policy.validate_new_password`): de 12 a 128 caracteres, distinta de la actual y sin la parte local del correo.
- Las credenciales nunca van a logging, a archivos ni en texto plano a la BD. Los tokens de seguimiento se guardan solo como hash SHA-256.
- Se conservan los `detail` y los códigos HTTP existentes, salvo los cambios de contrato listados en cada tarea.
- Una migración Alembic por tarea que toque el esquema, encadenada desde `8d3f1a6c2e57`.
- 1 commit por tarea, con el mensaje por `git commit -F <archivo>`.

## Review Focus

1. Un token emitido **antes** de rotar, usado justo después contra identity, orders, admin y kitchen, debe dar 401 en los cuatro, no solo en identity. → Task 1, `test_old_token_rejected_everywhere_after_rotation`.
2. Un pedido creado con token de un CUSTOMER: el dueño lo ve con su JWT y sin `X-Order-Token`; otro CUSTOMER no lo ve aunque conozca el UUID (404, no 403, para no revelar que existe). → Task 3, `test_other_customer_gets_404`.
3. Un reintento idempotente de `POST /orders` con la misma clave devuelve 200 con el pedido **sin** `tracking_token`, y con una clave de otro cliente no filtra datos públicos extra. → Task 3, `test_idempotent_replay_omits_tracking_token`.
4. Si Redis está caído durante el login, este sigue funcionando (fail-open con `logger.warning`) y nunca responde 500. → Task 4, `test_login_works_when_throttle_store_fails`.
5. Un admin que hace `PATCH` a un usuario a `activo=false` o le cambia el rol: el token vigente de ese usuario deja de servir al instante. → Task 1, `test_admin_patch_bumps_token_version`.

---

### Task 1: Tokens revocables por versión

**Files:**
- Create: `services/alembic/versions/<rev>_users_token_version.py` (down_revision `8d3f1a6c2e57`)
- Modify: `services/_common/models/identity.py` (`token_version: Mapped[int]`, `Integer`, `nullable=False`, `default=0`, `server_default=text("0")`), `services/_common/security/tokens.py`, `services/_common/auth.py`, `services/identity/app/services/password_service.py`, `services/admin-api/app/services/user_service.py`
- Modify (cambio de contrato deliberado): `tests/day6/test_password_rotation.py`; la aserción "el token viejo también sirve" pasa a esperar 401.
- Test: `tests/day7/test_token_revocation.py`

**Interfaces:**
- Produces:
  - `create_access_token(user: User) -> str`, que ahora incluye el claim `"ver": user.token_version`.
  - `read_token_claims(token: str) -> TokenClaims | None` con `TokenClaims(user_id: uuid.UUID, version: int)` (dataclass frozen). Un token sin `ver` se trata como versión 0. Reemplaza a `read_user_id`: borrarla y actualizar sus usos.
  - `_resolve_user_from_token` devuelve `None` si `claims.version != user.token_version`, lo que produce el 401 existente `"Token inválido o usuario inactivo"`.
  - `bump_token_version(user: User) -> None` en `_common/domain/session_policy.py` (puro: `user.token_version += 1`).
  - `change_password` llama a `bump_token_version` dentro de la misma transacción y emite el token nuevo **después** del commit.
  - En admin-api, `update_user` hace bump si cambian `activo`, `role_id` o `must_change_password`.

- [ ] **Step 1: Rojo.** En `test_token_revocation.py`:
  - `test_token_carries_version_claim`: decodificar el JWT da `ver == 0`.
  - `test_old_token_rejected_everywhere_after_rotation`: rotar con el token A y luego usar A en `/me`, `orders /pos`, `admin /orders` y `kitchen /tickets` da 401 en todos; el token B que devuelve el cambio da 200.
  - `test_admin_patch_bumps_token_version`: parametrizado sobre `{"activo": False}`, cambio de rol y `{"must_change_password": True}`; el token previo del usuario da 401.
  - `test_admin_patch_without_sensitive_change_keeps_token`: cambiar solo `nombre` no revoca el token.
  - `test_legacy_token_without_ver_accepted_while_version_zero`.
- [ ] **Step 2: Correr** `pytest tests/day7/test_token_revocation.py -q`. Esperado: FAIL (falta el claim `ver` y el token viejo da 200).
- [ ] **Step 3: Implementar** las Interfaces y la migración (`op.add_column("USERS", sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))`), y ajustar la aserción del Día 6.
- [ ] **Step 4: Suite completa en verde.**
- [ ] **Step 5: Commit** `feat(auth): revoke sessions via token version on rotation and admin edits` (incluye este plan).

### Task 2: Alta de personal sin saltarse la rotación

**Files:**
- Modify: `services/admin-api/app/schemas/users.py`, `services/admin-api/app/services/user_service.py`
- Test: `tests/day7/test_admin_user_password_policy.py`

**Interfaces:**
- Consumes: `validate_new_password(new_password: str, *, current_password: str | None, correo: str)` de `_common/domain/password_policy.py`. Hoy `current_password` es `str`; se amplía a `str | None` (`None` = sin contraseña previa, se salta la regla "distinta de la actual") con una prueba de unidad para ese caso.
- Produces (cambio de contrato):
  - `UserCreateIn.password` pasa a `Field(min_length=12, max_length=128)`; un 422 de Pydantic.
  - `UserCreateIn` pierde `must_change_password`; un alta siempre queda en `True`. Por `extra="ignore"`, un `false` enviado se descarta sin error.
  - `UserUpdateIn.must_change_password` solo admite `True | None`; un `False` da 422 `invalid_command` con detail `"Solo el propio usuario puede completar la rotación de contraseña"`.
  - El alta aplica `validate_new_password`; si la contraseña contiene la parte local del correo, da 422 `invalid_command` con el mismo texto que identity.

- [ ] **Step 1: Rojo.** Pruebas: `test_create_user_forces_rotation_even_if_false_sent` (la respuesta trae `must_change_password=true` y el login del nuevo usuario seguido de `/orders` da 403 `password_change_required`), `test_create_user_rejects_11_chars`, `test_create_user_rejects_email_local_part`, `test_patch_cannot_clear_must_change_password`, `test_patch_can_require_rotation`.
- [ ] **Step 2: Correr** el archivo. Esperado: FAIL.
- [ ] **Step 3: Implementar.** Revisar `tests/day5/test_admin_characterization.py` y las factories: si crean usuarios por la API con contraseñas cortas, subirlas a ≥ 12 sin cambiar lo que esas pruebas afirman.
- [ ] **Step 4: Suite completa en verde.**
- [ ] **Step 5: Commit** `fix(admin): staff accounts always require rotation and follow password policy`.

### Task 3: Acceso a pedidos públicos por token de seguimiento

**Files:**
- Create: `services/alembic/versions/<rev>_orders_tracking_token.py` (down_revision = la de la Task 1), `services/_common/domain/order_access.py`, `services/orders/app/services/__init__.py`, `services/orders/app/services/order_access_service.py`, `services/orders/app/schemas/__init__.py`, `services/orders/app/schemas/orders.py`
- Modify: `services/_common/models/orders.py` (`tracking_token_hash: Mapped[str | None]`, `String(64)`), `services/_common/use_cases/create_order.py`, `services/_common/schemas.py` (`OrderCreateIn.idempotency_key` con `min_length=16`), `services/_common/domain/errors.py` y `services/_common/http_errors.py` (los dos errores nuevos), `services/orders/app/routers/public_orders.py`, `tests/support/factories.py` y las pruebas que usen claves < 16
- Test: `tests/day7/test_public_order_access.py`, `tests/day7/test_order_access_policy.py`

**Interfaces:**
- Produces:
  - En `_common/domain/errors.py`: `AuthenticationRequired(DomainError)` (`code="authentication_required"`, 401) y `AccessDenied(DomainError)` (`code="forbidden"`, 403).
  - `_common/domain/order_access.py` (puro, sin BD):
    - `hash_tracking_token(token: str) -> str` (sha256 hexdigest).
    - `can_view_order(*, order_user_id: UUID | None, tracking_token_hash: str | None, viewer_id: UUID | None, viewer_role: str | None, presented_token: str | None) -> bool`. Da `True` si el rol está en `{"ADMIN","CASHIER","KITCHEN"}`, si el viewer es el dueño o si `hmac.compare_digest(hash(presented), tracking_token_hash)`.
    - `ensure_pos_origin_is_staff(origen: str, viewer_role: str | None) -> None`. Lanza `AuthenticationRequired("Autenticación requerida para pedidos POS")` si no hay viewer y `AccessDenied("Rol insuficiente para registrar pedidos POS")` si el rol no es staff. Son los mismos textos de hoy.
  - `create_order(...) -> tuple[Order, bool, str | None]`: el tercer valor es el token en claro (`secrets.token_urlsafe(24)`), solo cuando `created=True`; se guarda únicamente su hash. Se actualizan sus dos llamadores (`public_orders`, `staff_orders`).
  - `order_access_service.get_visible_order(db, order_id, *, viewer: User | None, presented_token: str | None) -> Order`. Lanza `NotFoundError` con el texto actual de "no encontrado" tanto si no existe como si no es visible.
  - `order_access_service.declare_transfer(db, order_id, *, viewer, presented_token) -> Payment`: la misma visibilidad y después `declare_transfer_payment`.
  - `schemas/orders.py`:
    - `PublicOrderOut`: `id`, `origen`, `estado`, `total`, `tiempo_estimado`, `items` y `payments` reducidos a `metodo`, `estado`, `monto`. Excluye `user_id`, `idempotency_key`, `confirmado_por` e historial.
    - `OrderCreatedOut(PublicOrderOut)` con `tracking_token: str | None`.
  - Router (cambio de contrato):
    - `POST /orders` → `OrderCreatedOut` (201 con token; un reintento da 200 con `tracking_token=None`).
    - `GET /orders/{id}` y `POST /orders/{id}/payment/declare` leen la cabecera `X-Order-Token` más `get_optional_user`.
    - `GET /orders/by-idempotency/{key}` pasa a exigir staff (`require_roles("ADMIN","CASHIER")`) y conserva `OrderOut` completo.
  - Las rutas de staff (`staff_orders`) siguen respondiendo `OrderOut` completo.

- [ ] **Step 1: Rojo, dominio** (`test_order_access_policy.py`, sin BD): la tabla de `can_view_order` (staff, dueño, token correcto, token incorrecto, sin nada y pedido sin hash con token presentado → False) y `ensure_pos_origin_is_staff` con sus dos errores y textos.
- [ ] **Step 2: Rojo, HTTP** (`test_public_order_access.py`):
  - `test_create_returns_tracking_token_once`.
  - `test_get_with_token_returns_public_view_without_internal_fields`: no aparecen `user_id`, `idempotency_key` ni `confirmado_por`.
  - `test_get_without_token_is_404`.
  - `test_get_with_wrong_token_is_404`.
  - `test_owner_sees_order_without_token`.
  - `test_other_customer_gets_404`.
  - `test_staff_sees_order_without_token`.
  - `test_declare_requires_token`: sin token da 404; con token da 200 `DECLARED` y el pedido sigue PENDING.
  - `test_by_idempotency_requires_staff`: anónimo da 401, CUSTOMER da 403, CASHIER da 200.
  - `test_idempotent_replay_omits_tracking_token`.
  - `test_idempotency_key_shorter_than_16_is_422`.
  - `test_pos_origin_errors_keep_texts_and_codes`: 401 y 403 con el `detail` actual y el `code` nuevo.
  - `test_tracking_token_not_stored_in_plaintext`: la columna ≠ token y tiene longitud 64.
- [ ] **Step 3: Correr** los dos archivos. Esperado: FAIL (`ModuleNotFoundError` y respuestas 200 donde se espera 404).
- [ ] **Step 4: Implementar** las Interfaces y la migración. `orders` debe figurar ya en `LAYERED_SERVICES` con su `services/`; verificar que `check_routers_skip_repositories` y `check_services_are_http_free` lo cubren.
- [ ] **Step 5: Suite completa en verde** (actualizar las claves de idempotencia < 16 en las pruebas existentes, sin cambiar sus aserciones).
- [ ] **Step 6: Commit** `feat(orders): gate public order reads behind tracking token and trim public view`.

### Task 4: Límite de intentos de login

**Files:**
- Create: `services/identity/app/services/login_throttle.py`, `services/identity/app/repositories/__init__.py`, `services/identity/app/repositories/redis_attempt_store.py`, `services/identity/app/dependencies/__init__.py`, `services/identity/app/dependencies/throttle.py`
- Modify: `services/identity/app/services/auth_service.py`, `services/identity/app/services/password_service.py`, `services/identity/app/routers/auth.py`, `services/_common/domain/errors.py` y `http_errors.py` (`TooManyAttempts`, 429, `code="too_many_attempts"`, detail `"Demasiados intentos. Intenta más tarde"`, cabecera `Retry-After` con los segundos de la ventana), `gateway/nginx.conf` (solo si falta `proxy_set_header X-Real-IP $remote_addr` en `/api/identity/`)
- Test: `tests/day7/test_login_throttle.py`

**Interfaces:**
- Produces:
  - `AttemptStore` (Protocol): `failures(key: str) -> int`, `record_failure(key: str, window_seconds: int) -> None` y `reset(key: str) -> None`.
  - `RedisAttemptStore(redis_client)`: `INCR` y luego `EXPIRE` solo si la clave es nueva, con el prefijo `ryva:login:fail:`.
  - `LoginThrottle(store, *, max_failures=5, window_seconds=900)` con estos métodos:
    - `check(key)`: lanza `TooManyAttempts` si `failures >= max_failures`.
    - `on_failure(key)`.
    - `on_success(key)`.
    - Cualquier excepción del store se captura con `logger.warning("login throttle store unavailable")` y la operación sigue (fail-open).
  - `throttle_key(correo: str, client_ip: str) -> str`: sha256 de `correo.strip().lower() + "|" + ip`. El correo nunca va en claro en Redis.
  - `login(db, correo, password, *, throttle: LoginThrottle, client_ip: str) -> TokenOut`.
  - `change_password(...)` también recibe `throttle` y usa la clave `"pwd|" + user_id`.
  - La IP sale de `X-Real-IP` si existe, si no de `request.client.host`, y se resuelve en `dependencies/throttle.py`.

- [ ] **Step 1: Rojo, unidad** con `FakeAttemptStore` en memoria:
  - `test_fifth_failure_then_blocks`: 5 fallos dan 401 y el 6.º intento da 429 aunque la contraseña sea correcta.
  - `test_success_resets_counter`.
  - `test_keys_are_hashed_and_lowercased`.
  - `test_login_works_when_throttle_store_fails`: el store lanza `ConnectionError`, el login da 200 y queda el warning en `caplog`.
- [ ] **Step 2: Rojo, integración** contra Redis de pruebas (`tests/support/redis_helpers.py`): `test_http_429_has_retry_after_and_code`, `test_password_change_wrong_current_is_throttled`, `test_different_ip_not_blocked`.
- [ ] **Step 3: Correr.** Esperado: FAIL.
- [ ] **Step 4: Implementar.** `auth_service` no importa Redis; solo recibe el `LoginThrottle`.
- [ ] **Step 5: Suite completa en verde.**
- [ ] **Step 6: Commit** `feat(identity): throttle failed logins and password changes per account and IP`.

### Task 5: Guardas sobre pruebas y partir `test_day3_core.py`

**Files:**
- Create: `tests/day3/__init__.py` (solo si el resto de `tests/dayN` lo tiene) y `tests/day3/test_*.py`, partidos por tema (auth, catalog, pedidos, transiciones; cada uno ≤ 300 líneas)
- Delete: `tests/test_day3_core.py`
- Modify: `tests/support/architecture_rules.py`, `tests/architecture/test_service_layout.py`

**Interfaces:**
- Produces: `check_file_sizes` aplicado también a `tests/` (límite 300), y `check_no_http_exception_in_orders_routers` cubierto por la regla existente de routers sin lógica: un router no define funciones privadas que lancen `HTTPException`. Prueba negativa en `tmp_path`.

- [ ] **Step 1: Contar** las pruebas actuales: `pytest --collect-only -q tests | Select-Object -Last 1` y anotar N.
- [ ] **Step 2: Rojo:** agregar `tests/` a la guarda de tamaño. Esperado: FAIL nombrando `tests/test_day3_core.py`.
- [ ] **Step 3: Partir** el archivo moviendo las pruebas sin cambiarlas; los helpers locales van a `tests/support/`.
- [ ] **Step 4: Verde y mismo conteo:** `--collect-only` vuelve a dar N y la suite completa pasa.
- [ ] **Step 5: Commit** `test: split day3 core suite and guard test file sizes`.

### Task 6: Verificación de cierre, README y checkpoint

**Files:**
- Modify: `README.md` (arranque, `seed_demo`/`bootstrap_admin`, rotación, `X-Order-Token`, límite de login y comando de pruebas)
- Create: `docs/superpowers/plans/dia7-contexto.md` (mismo formato que `dia6-contexto.md`)

- [ ] Suite completa 3 veces seguidas en Docker: todo en verde, con un conteo ≥ 192 + las pruebas nuevas.
- [ ] `docker compose up -d --build`, luego `docker compose exec identity alembic upgrade head` (o el comando que use el repo) contra `ryva_burgers`: el head nuevo es la revisión de la Task 3 y aplica sin errores. Los 6 `/health` dan 200 vía `127.0.0.1:8080`.
- [ ] Recorrido real:
  - Login → rotación → el token viejo da 401 en `/api/kitchen/tickets`.
  - Pedido web anónimo → `GET` sin cabecera da 404 → con `X-Order-Token` da 200.
  - 6 logins fallidos → el 6.º da 429.
  - Borrar los datos de prueba sin dejar huérfanos.
- [ ] Búsqueda de secretos en `origin/feat/sprint01-fullstack-gcp..HEAD`, `.env` sin trackear y `git status` limpio.
- [ ] Commit `docs: update README and add day 7 checkpoint`, y **preguntar** antes del push.
