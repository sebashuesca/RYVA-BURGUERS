# Día 4 — Cierre P0 TRANSFER, Outbox worker y simulador Telegram — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cerrar el Día 4 dejando la regla P0 de TRANSFER, el Outbox worker y el simulador de Telegram probados, desacoplados por capas y listos para un commit limpio.

**Architecture:** La lógica de dominio (máquina de estados, guard P0) pasa a módulos puros sin FastAPI que lanzan `DomainError`; un handler común los traduce a HTTP. Cada servicio deja `main.py` solo como cableado y separa `routers/`, `services/`, `clients/` y `workers/`. Redis y Telegram quedan detrás de funciones "seguras" que registran el fallo y nunca tumban la petición.

**Tech Stack:** Python 3.12, FastAPI 0.115.6, SQLAlchemy 2.0.36, httpx 0.28.1, redis 5.2.1, pytest 8.3.4, MariaDB 11.4, Redis 7 (Docker Compose).

**Spec:** prompt del Día 4 (sprint 14 días) + reglas de arquitectura "NO MONOLITO" del usuario.

## Global Constraints

- Ningún secreto en código ni tests: todo sale de `.env` / `monkeypatch.setenv` con valores efímeros (`secrets.token_urlsafe`).
- Las pruebas solo operan sobre una base cuyo nombre termina en `_test` (guard existente en `tests/conftest.py`).
- Estados de pedido: `PENDING -> ACCEPTED -> PREPARING -> READY -> DELIVERED`; `REJECTED`/`CANCELLED` terminales.
- P0: un pedido con pago `TRANSFER` en `PENDING` o `DECLARED` solo pasa a `ACCEPTED` vía `POST /payments/{id}/confirm` de Admin API con rol ADMIN.
- Fallos de Redis o Telegram nunca cambian el código HTTP de orders/admin-api/kitchen.
- Ningún `except Exception: pass` silencioso: siempre `logger.warning/exception`.
- Ningún archivo de servicio > ~150 líneas mezclando HTTP + SQL + negocio.

## Review Focus

1. Worker cae a mitad de lote (excepción no-HTTP en el evento N) → los eventos < N ya enviados quedan `procesado_en` y no se reenvían a Telegram. (Task 4)
2. Redis caído al aceptar un pedido → la API responde 200 y el pedido queda `ACCEPTED`. (Task 2)
3. `TRANSFER` en `PENDING` (sin declarar) aprobado desde Telegram → bloqueado igual que `DECLARED`. (Task 2)
4. Confirmar dos veces el mismo pago en Admin API → no se publica dos veces la comanda en cocina. (Task 5)
5. Telegram 4xx no reintentable (400) → un solo intento, `FAILED`, sin token en `detalle`. (Task 4)

---

## Ajustes aprobados por el usuario (2026-12-17)

1. Pedidos web públicos nunca entran directo a cocina (ni `TRANSFER` ni ningún otro sin validar); `TRANSFER` exige alerta Telegram + confirmación ADMIN en Admin API. Pedidos de `/posprivate` con personal autenticado sí entran directo.
2. Webhook Telegram: un bloqueo P0 responde `200 {"ok": false, "reason": "transfer_requires_admin"}` (Telegram reintenta no-2xx). Por la misma razón, cualquier rechazo de negocio tras autenticar al operador responde 200 con `ok: false` y un `reason`; los fallos de autenticación (secret/operador) mantienen 401/403.
3. El servicio `tests` va bajo `profiles: ["test"]`.

## Línea base (Task 0)

`docker compose --profile test run --rm tests` → 11 passed, 3 failed:
- 2 fallos por bug de la prueba: el primer `pubsub.get_message()` consume la confirmación de suscripción y devuelve `None` → helper `wait_for_message` en `tests/support/`.
- 1 fallo real: `NOTIFICATION_ATTEMPTS.fecha` es `DATETIME` sin fracciones y `OUTBOX_EVENTS` se ordena por UUID (no FIFO) → migración a `DATETIME(6)` + `OUTBOX_EVENTS.creado_en` en Task 4.

## Resultado del cierre (2026-12-17)

- `docker compose --profile test run --rm tests` → 59 passed, 0 failed (estable en 4 corridas consecutivas).
- Migración `5b2e7c1d9a40` verificada (upgrade → downgrade → upgrade en base temporal) y aplicada a `ryva_burgers`.
- `docker compose up -d --build`: 9 contenedores healthy; `/api/{notifications,orders,admin}/health` = 200 vía nginx; webhook sin secret = 401.
- Desviaciones frente al plan:
  - Operador no autorizado con secret válido → `200 {"ok": false, "reason": "operator_not_authorized"}` (no 403), por la misma razón de reintentos de Telegram.
  - Sin config de Telegram el outbox queda en pausa (eventos pendientes) en vez de marcarlos FAILED.
  - `.dockerignore` raíz es lista negra (`.git`, `.env*`, caches): `admin-api` también construye desde la raíz.

## Diagnóstico (estado real a 2026-12-17)

| Pieza | Archivos | Estado |
|---|---|---|
| P0 guard | `services/_common/state_machine.py` (nuevo), cambios en `orders/app/main.py`, `admin-api/app/main.py`, `_common/order_service.py` | Funcional pero acoplado: dominio lanza `HTTPException`; `except Exception: pass` en publicaciones Redis; confirm re-publica a cocina en cada llamada. |
| Outbox worker | `notification-worker/app/worker.py` (nuevo), poll loop en `main.py` | Funcional. Bug: un solo `commit` al final del lote → si falla el evento N se pierden los `SENT` previos y se reenvían. Excepciones no-httpx no se capturan. Mucho código duplicado. |
| Webhook Telegram | `notification-worker/app/main.py` (+134 líneas) | HTTP + auth + parsing + negocio en un archivo. |
| Simulador | `backend/tests/mocks/telegram_simulator.py` | Completo, pero vive fuera de `tests/`. |
| Pruebas | `tests/test_day4_p0_outbox_telegram.py` (6 tests), `conftest.py` | Escritas; **no se pudieron ejecutar**: Docker Desktop apagado y no hay pytest en el Python local. No existe servicio de pruebas en compose. |
| Fuera de Día 4 | `admin-api/app/main.py` 481 líneas, `kitchen/app/main.py` stub de 6 líneas, sin frontend | Se agenda para Día 5+. |

---

### Task 0: Runner de pruebas reproducible en Docker + línea base

**Files:**
- Create: `tests/Dockerfile` (python:3.12-slim, instala `services/requirements.base.txt`, `WORKDIR /repo`, `CMD ["pytest","-q"]`)
- Modify: `docker-compose.yml` — servicio `tests` con `profiles: ["test"]`, `env_file: .env`, red `ryva_internal`, `depends_on` mariadb/redis healthy, volumen `./:/repo:ro`, `PYTHONDONTWRITEBYTECODE=1`.
- Create: `scripts/ensure_test_db.sql` (`CREATE DATABASE IF NOT EXISTS ryva_burgers_test` + `GRANT ALL` al usuario de app; se aplica con `docker compose exec mariadb`, la contraseña root se lee del entorno del contenedor, nunca se escribe).

- [ ] **Step 1:** Levantar `docker compose up -d mariadb redis`; aplicar `scripts/ensure_test_db.sql`.
- [ ] **Step 2:** `docker compose --profile test run --rm tests` → registrar línea base (esperado: Día 3 verde; Día 4 verde o con fallos concretos que se anotan).
- [ ] **Step 3:** Commit `chore(test): dockerized pytest runner`.

### Task 1: Capa de dominio pura + mapeo de errores HTTP

**Files:**
- Create: `services/_common/domain/__init__.py`, `domain/errors.py`, `domain/order_states.py`, `domain/transfer_guard.py`
- Create: `services/_common/http_errors.py`
- Modify: `services/_common/health.py` (`create_service_app` llama `register_domain_error_handlers(app)`)
- Delete: `services/_common/state_machine.py` (contenido migra a Tasks 1–2)
- Test: `tests/day4/test_order_states.py`

**Interfaces:**
- Produces:
  - `class DomainError(Exception)`; subclases `NotFoundError`, `TransferP0Violation`, `InvalidTransitionError`, `PaymentStateConflict`, `InvalidCommandError` (cada una con `.message: str`).
  - `ALLOWED_ORDER_TRANSITIONS: dict[str, frozenset[str]]`; `validate_order_transition(current: str, target: str) -> None` (lanza `InvalidTransitionError`).
  - `ensure_transfer_p0_guard(payments: Iterable[Payment]) -> None` (lanza `TransferP0Violation`).
  - `register_domain_error_handlers(app: FastAPI) -> None`: NotFound→404, TransferP0Violation→403, InvalidTransition/PaymentStateConflict→409, InvalidCommand→422, cuerpo `{"detail": message}`.

- [ ] **Step 1: Tests que fallan**
```python
def test_invalid_transitions_raise_domain_error():
    with pytest.raises(InvalidTransitionError): validate_order_transition("PENDING", "DELIVERED")
    with pytest.raises(InvalidTransitionError): validate_order_transition("REJECTED", "ACCEPTED")

def test_full_kds_path_is_valid():
    for a, b in [("PENDING","ACCEPTED"),("ACCEPTED","PREPARING"),("PREPARING","READY"),("READY","DELIVERED")]:
        validate_order_transition(a, b)

@pytest.mark.parametrize("estado", ["PENDING", "DECLARED"])
def test_p0_guard_blocks_unconfirmed_transfer(estado):
    with pytest.raises(TransferP0Violation):
        ensure_transfer_p0_guard([Payment(metodo="TRANSFER", estado=estado)])

def test_p0_guard_allows_cash_and_confirmed_transfer():
    ensure_transfer_p0_guard([Payment(metodo="CASH", estado="PENDING"), Payment(metodo="TRANSFER", estado="CONFIRMED")])

def test_domain_errors_map_to_http(): # mini FastAPI app con rutas que lanzan cada error
    assert statuses == {"nf": 404, "p0": 403, "tr": 409, "pc": 409, "cmd": 422}
```
- [ ] **Step 2:** Correr `tests/day4/test_order_states.py` → FAIL (módulos no existen).
- [ ] **Step 3:** Implementar los módulos (sin importar `fastapi` en `domain/`).
- [ ] **Step 4:** Correr → PASS. Quitar `test_state_machine_blocks_invalid_transitions` del archivo viejo.
- [ ] **Step 5:** Commit `refactor(domain): pure order state machine and P0 guard`.

### Task 2: Casos de uso de transición + publicador de cocina tolerante a fallos

**Files:**
- Create: `services/_common/repositories/order_repository.py`, `services/_common/use_cases/order_transitions.py`, `services/_common/messaging/kitchen_publisher.py`
- Delete: `services/_common/redis_bus.py`
- Modify: `services/_common/order_service.py` (usa `safe_publish_kitchen_order`)
- Test: `tests/day4/test_transfer_p0.py` (migra `test_p0_transfer_declared_...` + nuevos)

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `get_order_for_update(db, order_id) -> Order` (lanza `NotFoundError`; carga `items`, `payments`); `load_order_full(db, order_id) -> Order | None` (se mueve aquí, `order_service` lo re-importa).
  - `declare_transfer_payment(db, order_id) -> Payment`, `accept_order(db, order_id, *, actor_user_id) -> Order`, `reject_order(db, order_id, *, actor_user_id) -> Order` — mismas reglas que hoy, errores de dominio.
  - `KITCHEN_CHANNEL = "ryva:kitchen:orders"`, `get_redis_client() -> redis.Redis`, `build_kitchen_payload(order) -> dict`, `safe_publish_kitchen_order(order) -> bool` (False + `logger.warning` si Redis falla).

- [ ] **Step 1: Tests que fallan**
  - `test_p0_transfer_declared_cannot_be_accepted_by_telegram_only_admin_api` (existente, imports actualizados).
  - `test_p0_transfer_pending_undeclared_blocked_on_telegram`: pedido WEB TRANSFER sin declarar → webhook `approve:` → 403; pedido sigue `PENDING`.
  - `test_accept_survives_redis_outage`: `monkeypatch` `get_redis_client` para lanzar `redis.ConnectionError`; aprobar pedido CASH vía `/orders/{id}/accept` como CASHIER → 200 y `estado == "ACCEPTED"`.
  - `test_declare_twice_is_idempotent_and_cash_declare_is_422`.
- [ ] **Step 2:** Correr → FAIL (imports).
- [ ] **Step 3:** Implementar; `orders`, `admin-api`, `notification-worker` importan desde los nuevos módulos.
- [ ] **Step 4:** Correr → PASS.
- [ ] **Step 5:** Commit `feat(orders): TRANSFER P0 guard use-cases with fault-tolerant kitchen publish`.

### Task 3: Orders service por routers (Flujo A web / Flujo B POS)

**Files:**
- Create: `services/orders/app/routers/__init__.py`, `routers/public_orders.py` (`POST /orders`, `GET /orders/{id}`, `POST /orders/{id}/payment/declare`), `routers/staff_orders.py` (`POST /pos`, `POST /orders/pos`, `POST /orders/{id}/accept`)
- Modify: `services/orders/app/main.py` → solo `create_service_app` + `include_router`.
- Test: `tests/day4/test_pos_flow.py` (migra `test_flow_b_...`)

- [ ] **Step 1: Tests que fallan:** test existente de Flujo B + `test_pos_idempotent_replay_returns_200_without_second_kitchen_publish` (misma `idempotency_key` dos veces → 201 luego 200; un solo mensaje en `KITCHEN_CHANNEL`; un solo `OrderStatusHistory`).
- [ ] **Step 2:** Correr → el nuevo falla si hoy se republica (hoy no publica en replay: puede pasar en verde; se deja como test de regresión).
- [ ] **Step 3:** Dividir routers; sin cambios de contrato.
- [ ] **Step 4:** Correr `tests/` completo → PASS (Día 3 incluido).
- [ ] **Step 5:** Commit `refactor(orders): split public and staff routers`.

### Task 4: Notification-worker por capas + Outbox robusto + simulador en `tests/`

**Files:**
- Create: `services/notification-worker/app/__init__.py`
- Create: `app/clients/telegram_client.py`, `app/services/outbox_message.py`, `app/services/telegram_update.py`, `app/services/webhook_auth.py`, `app/routers/telegram_webhook.py`, `app/workers/outbox_processor.py`, `app/workers/outbox_poller.py`
- Modify: `app/main.py` → solo app + lifespan del poller + router (≤ 30 líneas)
- Delete: `app/worker.py`, `backend/tests/` (completo)
- Create: `tests/support/__init__.py`, `tests/support/telegram_simulator.py` (movido sin cambios de API)
- Modify: `tests/conftest.py` (sin cambios de carga; solo verificar que subpaquetes resuelven)
- Test: `tests/day4/test_telegram_webhook.py`, `tests/day4/test_outbox_worker.py` (migran los 4 tests restantes); borrar `tests/test_day4_p0_outbox_telegram.py` al final

**Interfaces:**
- Produces:
  - `TelegramClient(base_url: str, bot_token: str, http: httpx.Client)`; `.send_message(chat_id: str, text: str, reply_markup: dict | None) -> httpx.Response`; `redact(text: str) -> str`; `TelegramClient.from_env(http) -> TelegramClient | None` (None si falta token/chat).
  - `format_outbox_message(event: OutboxEvent) -> tuple[str, dict | None]` (sin botones para TRANSFER).
  - `TelegramCommand(action: Literal["approve","reject"], order_id: UUID, from_id: str, chat_id: str)`; `parse_update(body: dict) -> TelegramCommand` (lanza `InvalidCommandError`).
  - `verify_webhook_secret(header: str | None) -> None` (503 si no configurado, 401 sin header, 403 inválido — `hmac.compare_digest`); `verify_operator(cmd) -> None` (403).
  - `process_outbox_batch(db, *, batch_size=10, max_retries=3, base_backoff=0.25, sleep_fn=time.sleep, http_client=None) -> int` — misma firma que hoy; **commit por evento**; cualquier excepción inesperada en un evento → intento `FAILED` con detalle redactado y continúa.
  - `run_outbox_poller(stop_event: asyncio.Event, interval: float) -> Awaitable[None]` (log de excepciones, nunca muere).

- [ ] **Step 1: Tests que fallan** (además de los 4 migrados con imports `tests.support.telegram_simulator` y `ryva_test_notification_worker_app.workers.outbox_processor`):
```python
def test_outbox_commits_per_event_so_crash_does_not_resend(...):
    # 2 eventos; http_client fake: 1ª llamada -> Response(200), 2ª -> raise RuntimeError("boom")
    processed = process_outbox_batch(db_session, http_client=fake)
    # evento1: procesado_en != None, intentos == ["SENT"]
    # evento2: procesado_en != None, intentos == ["FAILED"], "boom" in detalle
    # 2ª corrida de process_outbox_batch -> 0 y fake no recibe llamadas nuevas

def test_outbox_400_is_non_retryable_and_redacts_token(...):
    # simulador: 400 -> len(sim.requests) == 1, estados == ["FAILED"], token no aparece en detalle

def test_outbox_transfer_message_has_no_approve_buttons(...):
    # sim.requests[0].body no tiene "reply_markup" y el texto contiene "Admin API"

def test_webhook_malformed_payloads_return_422(...):
    # body {} -> 422; data "approve:no-uuid" -> 422; data "ship:<uuid>" -> 422
```
- [ ] **Step 2:** Correr `tests/day4/test_outbox_worker.py tests/day4/test_telegram_webhook.py` → FAIL.
- [ ] **Step 3:** Implementar capas; el router solo orquesta `verify_webhook_secret → parse_update → verify_operator → accept_order/reject_order`.
- [ ] **Step 4:** Correr → PASS; `git grep -n "except Exception:\s*$" -- services` no muestra `pass` debajo.
- [ ] **Step 5:** Commit `feat(notifications): layered outbox worker and Telegram webhook with simulator`.

### Task 5: Admin API — confirmación de pago sin doble publicación

**Files:**
- Modify: `services/admin-api/app/main.py` (solo `confirm_payment` / `reject_payment`: usar `validate_order_transition`, `safe_publish_kitchen_order` solo si el pedido transicionó en esta llamada)
- Test: `tests/day4/test_admin_payments.py`

- [ ] **Step 1: Tests que fallan:** `test_confirm_twice_publishes_kitchen_once` (2º confirm → respuesta de hoy para pago ya confirmado; un solo mensaje Redis); `test_reject_after_accept_is_409` (fija el comportamiento nuevo de la máquina de estados).
- [ ] **Step 2:** Correr → FAIL en doble publicación.
- [ ] **Step 3:** Implementar con bandera `transitioned: bool`.
- [ ] **Step 4:** Correr → PASS.
- [ ] **Step 5:** Commit `fix(admin): publish kitchen order only on real transition`.

### Task 6: Verificación de cierre del Día 4

- [ ] `docker compose --profile test run --rm tests` → 0 failed (Día 3 + Día 4).
- [ ] `docker compose up -d --build` y `curl http://localhost:${NGINX_PORT}/api/notifications/health` → 200; logs del worker sin tracebacks en 30 s.
- [ ] `git grep -nE "(bot[0-9]{6,}:|TELEGRAM_BOT_TOKEN=[^c$])"` → sin coincidencias; `.env` no está trackeado.
- [ ] `git status` solo con los archivos de este plan; sin `__pycache__`.

## Fuera de alcance (Día 5+)

- Dividir `admin-api/app/main.py` (481 líneas) en routers/services.
- Kitchen KDS real (`/kitchen`, transiciones `ACCEPTED→PREPARING→READY→DELIVERED`, suscriptor Redis).
- Frontend React/TS/Vite modular.
- Mover el envío a cocina del POS a outbox (hoy Redis Pub/Sub directo: si Redis está caído se pierde la notificación en tiempo real, el pedido sí queda en BD).
