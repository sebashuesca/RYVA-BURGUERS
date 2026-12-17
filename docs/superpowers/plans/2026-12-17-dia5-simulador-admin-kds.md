# Día 5 — Simulador de notificaciones, Admin API por capas, KDS `/kitchen` y guardas de arquitectura — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cerrar el backlog del Día 5 en el orden obligatorio: emisor de notificaciones inyectable con modo simulador, `admin-api` sin monolito, KDS de cocina por capas y guardas de arquitectura que impidan regresar al monolito.

**Architecture:** Puerto `NotificationSender` con dos adaptadores (Telegram Bot API / simulado) elegidos por una fábrica en la capa `clients/`; el outbox solo conoce el puerto. `admin-api` y `kitchen` siguen el patrón de `orders`: `routers/` (HTTP) → `services/` (casos de uso, sin FastAPI) → `repositories/` (SQL), con errores de dominio traducidos por `_common/http_errors.py`. El KDS lee la cola desde MariaDB (fuente de verdad) y usa Redis solo para empujar cambios en vivo.

**Tech Stack:** Python 3.12, FastAPI 0.115.6, SQLAlchemy 2.0.36, Alembic 1.14.0, httpx 0.28.1, redis 5.2.1, pytest 8.3.4, MariaDB 11.4, Redis 7.

**Spec:** prompt del Día 5 + `docs/superpowers/plans/dia5-backlog.md`.

## Global Constraints

- 1 commit por tarea; prueba en rojo antes de implementar; suite completa en verde antes de cada commit (`docker compose --profile test run --rm tests`).
- La máquina de estados vive en `_common/domain/order_states.py` (el antiguo `_common/state_machine.py` se eliminó en el Día 4).
- Cocina solo ve pedidos en `ACCEPTED`, `PREPARING`, `READY`. Nunca un `PENDING` web ni un pedido con pago `TRANSFER` distinto de `CONFIRMED`.
- Webhook Telegram: rechazos de negocio = `200 {"ok": false, "reason": ...}`; solo el secret produce 401/403/503.
- Ningún `except` sin log; ningún secreto fuera de `.env`; servicio `tests` solo bajo `profiles: ["test"]`.
- `main.py` de cada servicio ≤ 40 líneas, sin rutas ni SQL. Ningún `.py` de `services/` > 300 líneas (excluye `alembic/`).

## Review Focus

1. Redis caído durante una transición de cocina → la API responde 200, el pedido cambia y queda un warning en log. (Task 3)
2. Un pedido `TRANSFER` aceptado con pago sin confirmar (dato inconsistente) → no aparece en la cola de cocina. (Task 3)
3. `NOTIFICATION_MODE` con valor desconocido o en modo `telegram` sin token → el outbox se pausa (no marca FAILED). (Task 1)
4. Errores de Admin API (404/409/422) conservan el mismo `status` y `detail` que antes del split. (Task 2)
5. El suscriptor Redis de cocina pierde la conexión → reintenta con backoff y no tumba el servicio. (Task 3)

---

## Decisiones aprobadas (2026-12-17)

1. `/posprivate` con `TRANSFER` se crea `PENDING` (pago `PENDING`, sin cocina) hasta que un ADMIN confirme el pago; CASH y LOCAL_CARD siguen entrando directo en `ACCEPTED`. Se implementa en Task 3.
2. `NOTIFICATION_MODE` ausente = `telegram`; valor desconocido = outbox en pausa con warning.
3. Rotación obligatoria de contraseña + `seed_demo` que no entrega credenciales → primera tarea del Día 6.
4. El suscriptor Redis de cocina reconecta con backoff exponencial con tope y logs sin trazas repetidas (una línea por intento fallido, traceback completo solo ante errores inesperados).

## Diagnóstico (2026-12-17, `c77b8ae`, árbol limpio)

| Área | Estado |
|---|---|
| `notification-worker` | Ya por capas. `NOTIFICATION_MODE` no lo lee nadie; el procesador interpreta `httpx.Response` directamente (acoplado al transporte). |
| `admin-api/app/main.py` | 407 líneas: 23 rutas con SQL, reglas (min/max de grupos, duplicados) y HTTP mezclados. Pagos ya delegan en `_common/use_cases/payment_decisions.py`. Las pruebas del Día 3 cubren login/RBAC, roles, alta de usuario, `GET /categories` y reportes; el CRUD de catálogo, `PATCH /users` y `GET /orders` no tienen pruebas. |
| `kitchen` | Esqueleto de 8 líneas (solo `/` y `/health`). |
| `ORDERS` | No tiene columna de fecha; `ORDER_STATUS_HISTORY.fecha` es `DATETIME` de segundos → no sirve para ordenar la cola FIFO. |
| Guarda de arquitectura | `tests/day4/test_service_layout.py` cubre `orders` y `notification-worker`. |
| Fuera de alcance, detectado | La rotación obligatoria de contraseña no se aplica: no existe endpoint para cambiarla y un usuario con `must_change_password=True` usa la API normalmente. `seed_demo` genera contraseñas efímeras que no se muestran a nadie. |

---

### Task 1: Puerto `NotificationSender` + modo simulador

**Files:**
- Create: `services/notification-worker/app/clients/notification_sender.py` (puerto + `SendResult`)
- Create: `services/notification-worker/app/clients/simulated_sender.py`
- Create: `services/notification-worker/app/clients/sender_factory.py`
- Modify: `services/notification-worker/app/clients/telegram_client.py` → `TelegramBotSender` (adaptador; mapea HTTP → `SendResult`)
- Modify: `services/notification-worker/app/workers/outbox_processor.py` (recibe `sender`, sin conocer httpx)
- Modify: `services/notification-worker/app/services/retry_policy.py` (`backoff_delay(attempt, base_backoff, retry_after: float)`)
- Modify: `.env.example` (documentar `NOTIFICATION_MODE=simulator|telegram`)
- Test: `tests/day5/test_notification_sender.py`; `tests/day4/test_outbox_worker.py` fija `NOTIFICATION_MODE=telegram`

**Interfaces:**
- Produces:
  - `SendResult(sent: bool, retryable: bool, detail: str, retry_after: float = 0.0)`
  - `class NotificationSender(Protocol)`: `channel: str`; `send(text: str, reply_markup: dict | None) -> SendResult`; `redact(text: str) -> str`; `close() -> None`
  - `TelegramBotSender(config: TelegramConfig, http: HttpPoster | None = None)` — `channel = "TELEGRAM"`
  - `SimulatedSender()` — `channel = "TELEGRAM_SIMULATED"`, devuelve `SendResult(True, False, "SIMULATED: entregado sin HTTP")` y loguea `INFO` con el texto
  - `build_sender_from_env() -> NotificationSender | None`: `simulator` → `SimulatedSender`; `telegram` (o variable ausente) → `TelegramBotSender` si hay token y chat, si no `None`; otro valor → `None` + warning
  - `process_outbox_batch(db, *, batch_size=10, max_retries=3, base_backoff=0.25, sleep_fn=time.sleep, sender: NotificationSender | None = None) -> int` (`None` → fábrica; `None` de la fábrica → pausa, retorna 0)

- [ ] **Step 1: Pruebas en rojo** (`tests/day5/test_notification_sender.py`)
  - `test_factory_selects_adapter_by_mode` (parametrizado: `simulator` sin token → `SimulatedSender`; `telegram` + token → `TelegramBotSender`; `telegram` sin token → `None`; `foo` → `None` y warning; sin variable + token → `TelegramBotSender`).
  - `test_simulator_drains_outbox_fifo_without_http`: 3 pedidos web CASH; `monkeypatch` de `httpx.Client.__init__` y `httpx.Client.send` para lanzar `AssertionError`; `process_outbox_batch(session)` == 3; cada evento tiene `procesado_en`; los intentos son `["SENT"]` con `canal == "TELEGRAM_SIMULATED"` y `"SIMULATED"` en `detalle`; el orden de procesado sigue `creado_en`; ningún `FAILED`.
  - `test_simulator_logs_traceable_delivery` (`caplog` contiene el prefijo `#<order_id[:8]>`).
  - `test_real_mode_still_uses_telegram_api`: `NOTIFICATION_MODE=telegram` + `TelegramBotSimulator` → 1 request recibido, intento `SENT` con `canal == "TELEGRAM"`.
- [ ] **Step 2:** Correr → FAIL (módulos inexistentes).
- [ ] **Step 3:** Implementar; el procesador solo usa `sender.send/redact/close` y `sender.channel`.
- [ ] **Step 4:** Suite completa → PASS (incluye las 10 pruebas del outbox del Día 4 con modo `telegram`).
- [ ] **Step 5:** Commit `feat(notifications): NotificationSender port with telegram/simulator adapters`.

### Task 2: `admin-api` por capas (sin regresiones)

**Files:**
- Create: `services/admin-api/app/__init__.py`, `dependencies/__init__.py`, `dependencies/auth.py` (`require_admin = require_roles("ADMIN")`)
- Create: `app/schemas/{catalog,users,payments,reports}.py` — se mueven desde `_common/schemas.py` los esquemas que solo usa admin: `Category{Create,Update}In`, `Product{Create,Update,Out}`, `ModifierGroup{Create,Update,Out}`, `Modifier{Create,Update,Out}`, `ProductModifierGroupsAttachIn`, `User{Create,Update}In`, `PaymentDecisionIn`, `ReportPaymentMethodSummary`, `ReportSummaryOut`. Se quedan en `_common`: `CategoryOut`, `UserOut`, `RoleOut`, `OrderOut`, `PaymentOut` (los usan otros servicios).
- Create: `app/repositories/{catalog,users,orders,reports}_repository.py` (todo el SQL)
- Create: `app/services/{catalog,users,reports}_service.py` (reglas: min ≤ max, duplicados → errores de dominio; sin `fastapi`)
- Create: `app/routers/{catalog,users,orders_payments,reports}.py`
- Modify: `services/_common/domain/errors.py` (+ `ConflictError`, code `conflict`, 409) y `services/_common/http_errors.py`
- Modify: `app/main.py` → solo cableado
- Test: `tests/day5/test_admin_characterization.py` (antes del refactor)

**Interfaces:**
- Produces: `get_or_raise(db, model, entity_id, label) -> T` (lanza `NotFoundError(f"{label} no encontrado")`, mismo texto que hoy); servicios con firma `(db: Session, ...) -> ORM` que lanzan `NotFoundError` / `ConflictError` / `InvalidCommandError`.

- [ ] **Step 1: Pruebas de caracterización (verdes sobre el código actual):** para cada recurso de catálogo (categorías, productos, grupos, modificadores, vínculo producto-grupo) crear → listar → actualizar → borrar, más los errores con `status` y `detail` exactos: categoría duplicada 409, grupo con `maximo < minimo` 422 (alta y edición), producto con categoría inexistente 404 `"Categoría no encontrado"`, borrar categoría con productos 409, desvincular inexistente 404, `PATCH /users` (cambio de rol, desactivar), correo duplicado 409, `GET /orders?estado=&origen=`, CASHIER → 403 en todas las rutas.
- [ ] **Step 2:** Correr contra el `main.py` actual → PASS (la red de seguridad está tomada).
- [ ] **Step 3:** Agregar `admin-api` a `test_service_layout.py` → FAIL.
- [ ] **Step 4:** Dividir por capas; mover los esquemas; `main.py` cablea.
- [ ] **Step 5:** Suite completa → PASS sin tocar ninguna prueba del Día 3, del Día 4 ni de caracterización.
- [ ] **Step 6:** Commit `refactor(admin): split admin-api into routers/services/repositories/schemas`.

### Task 3: KDS `/kitchen`

**Files:**
- Create: `services/alembic/versions/<rev>_precise_status_history.py` — `ORDER_STATUS_HISTORY.fecha` → `DATETIME(6)` + índice `(order_id, estado_nuevo)`; el modelo usa `PreciseDateTime`
- Modify: `services/_common/use_cases/order_transitions.py` (+ `advance_order`)
- Create: `services/kitchen/app/{__init__,main}.py`, `dependencies/auth.py`, `schemas/tickets.py`, `repositories/kitchen_repository.py`, `services/kitchen_service.py`, `services/ticket_broadcaster.py`, `workers/kitchen_subscriber.py`, `routers/{tickets,stream}.py`
- Test: `tests/day5/test_kitchen_queue.py`, `tests/day5/test_kitchen_transitions.py`, `tests/day5/test_kitchen_realtime.py`

**Interfaces:**
- Produces:
  - `_common.use_cases.order_transitions.advance_order(db, order_id, target: str, *, actor_user_id) -> Order` — valida la transición, aplica `ensure_transfer_p0_guard` y registra el historial; publica con `safe_publish_kitchen_order`.
  - `kitchen_repository.list_queue(db) -> list[Order]` — estados `ACCEPTED|PREPARING|READY`, excluye pedidos con pago `TRANSFER` ≠ `CONFIRMED`, ordenados por la primera entrada a `ACCEPTED` en el historial (FIFO).
  - `kitchen_service.KITCHEN_ACTIONS = {"start": "PREPARING", "ready": "READY", "deliver": "DELIVERED"}`
  - Rutas: `GET /tickets` (KITCHEN, CASHIER, ADMIN); `POST /tickets/{order_id}/start` y `/ready` (KITCHEN, ADMIN); `POST /tickets/{order_id}/deliver` (KITCHEN, CASHIER, ADMIN); `GET /stream` (SSE con los mismos roles que `/tickets`; el `Authorization` viaja en la cabecera).
  - `KitchenTicketOut(order_id, origen, estado, total, tiempo_estimado, aceptado_en, items: [nombre, cantidad, notas, modificadores: list[str]])`
  - `TicketBroadcaster.publish(event: dict) -> None` / `subscribe() -> AsyncIterator[dict]`; `run_kitchen_subscriber(stop_event, broadcaster, client_factory=get_redis_client, max_backoff=10.0)`.
  - Cocina no acepta pedidos: `PENDING -> ACCEPTED` sigue en Telegram (CASH/LOCAL_CARD), en Admin API (TRANSFER) y en `/posprivate`.

- [ ] **Step 1: Pruebas en rojo**
  - Cola: solo `ACCEPTED/PREPARING/READY`; excluye web `PENDING` (CASH, TRANSFER pendiente y declarado), `REJECTED`, `DELIVERED` y un TRANSFER forzado a `ACCEPTED` con pago `PENDING`; incluye POS CASH y TRANSFER confirmado por ADMIN; orden FIFO por aceptación; 401 sin token y 403 para un rol sin permiso.
  - Transiciones: `start → ready → deliver` paso a paso (estado, historial con actor, un mensaje Redis por paso); 409 `invalid_transition` para `ACCEPTED→ready`, `deliver` desde `PREPARING`, cualquier acción sobre `DELIVERED` o sobre un web `PENDING`; 404 si el pedido no existe; CASHIER → 403 en `start`/`ready` y 200 en `deliver`.
  - Fallas de Redis: con `get_redis_client` fallando, `start` responde 200 y queda un warning; `run_kitchen_subscriber` con una fábrica que falla 2 veces y luego entrega 1 mensaje → el broadcaster recibe ese mensaje y el error queda en log; un mensaje JSON inválido se loguea y se descarta.
  - SSE: un mensaje publicado en el broadcaster llega como `data: {...}` a `/stream`.
- [ ] **Step 2:** Correr → FAIL.
- [ ] **Step 3:** Migración + implementación por capas; el suscriptor arranca en el `lifespan` del servicio (`ENABLE_KITCHEN_SUBSCRIBER`, por defecto `true`; el runner de pruebas usa `false`).
- [ ] **Step 4:** Suite completa → PASS; migración upgrade/downgrade/upgrade en una base temporal.
- [ ] **Step 5:** Commit `feat(kitchen): KDS queue, guarded transitions and Redis live feed`.

### Task 4: Guardas de arquitectura

**Files:**
- Modify: `tests/day4/test_service_layout.py` → mover a `tests/architecture/test_service_layout.py`

- [ ] **Step 1: Pruebas** (parametrizadas sobre `orders`, `notification-worker`, `admin-api`, `kitchen`):
  - `main.py` ≤ 40 líneas, sin decoradores de ruta ni SQL.
  - `routers/*.py` sin SQL y sin `from sqlalchemy import` (solo se permite `Session`).
  - `services/*.py` sin `fastapi` y sin `HTTPException`.
  - Ningún `.py` en `services/**` (excepto `alembic/`) supera 300 líneas.
  - Ningún `except ...: pass` ni `except Exception:` sin `logger.` en sus 3 líneas siguientes, en todo `services/`.
- [ ] **Step 2:** Verificar que cada guarda falla con un fixture temporal que la viola (`tmp_path`).
- [ ] **Step 3:** Correr sobre el repo → PASS (si algo falla, se corrige el código, no la guarda).
- [ ] **Step 4:** Commit `test(arch): layout guards for all layered services`.

### Task 5: Verificación de cierre del Día 5

- [ ] Suite completa en Docker con 0 fallos, en 3 corridas seguidas.
- [ ] `alembic upgrade head` sobre `ryva_burgers`; `docker compose up -d --build`; `/api/{notifications,orders,admin,kitchen}/health` = 200 vía nginx.
- [ ] Con `NOTIFICATION_MODE=simulator`: un pedido web real recorre outbox → intento `SENT` `TELEGRAM_SIMULATED`, visible en logs y BD.
- [ ] Búsqueda de secretos en archivos versionados; `.env` no trackeado; `git status` limpio. Ofrecer push.
