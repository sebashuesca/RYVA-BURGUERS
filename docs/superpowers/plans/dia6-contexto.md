# Día 6: checkpoint de contexto

Sirve para retomar el Día 6 en una sesión nueva leyendo este archivo y el código real. Ante cualquier duda manda el código; el plan detallado está en
`docs/superpowers/plans/2026-12-17-dia6-desmonolitizar-rotacion.md`.

## 1. Estado del repo (al 2026-12-17)

- Rama: `feat/sprint01-fullstack-gcp`. Remoto: `https://github.com/sebashuesca/RYVA-BURGUERS`.
- **Commits que ya están en `origin`** (cierre del Día 5, push `c77b8ae..8bf2b04`):
  - `c77b8ae`: backlog de NOTIFICATION_MODE (base previa).
  - `bae02ce`: NotificationSender.
  - `ba4e58a`: admin-api separada en capas.
  - `1aed04d`: KDS.
  - `8bf2b04`: guardas de arquitectura.
- **Commits locales SIN push** (Día 6, uno por tarea, la rama va 4 por delante):

  | Commit | Tarea | Mensaje |
  |---|---|---|
  | `c2c5354` | 1 | refactor(orders): split order_service into domain, repositories and use cases |
  | `2cf37e0` | 2 | refactor(identity,catalog): move routes out of main.py into layers |
  | `305a3f7` | 3 | feat(identity): enforce password rotation and print seed credentials once |
  | `ca27ae1` | 4 | test(architecture): cover identity, catalog and _common layer purity |

- El push a `origin` está **pendiente de la aprobación explícita del usuario**. No hagas push sin preguntar.
- **BD de desarrollo `ryva_burgers`:**
  - El pedido de prueba `0d520b07` y sus 7 filas hijas ya se borraron, sin dejar huérfanos.
  - Tras la Tarea 5 la base quedó con 0 usuarios, 0 pedidos y 0 eventos de outbox.
  - El esquema está en el head de Alembic `8d3f1a6c2e57`.

## 2. Tareas del Día 6 (TDD, 1 commit por tarea, en orden)

| # | Tarea | Estado |
|---|---|---|
| 1 | Desarmar `_common/order_service.py`: `decide_entry` y `price_items` puros en `_common/domain/`, SQL en `_common/repositories/`, el caso de uso `_common/use_cases/create_order.py` y el menú movido a catalog | ✅ `c2c5354` |
| 2 | identity y catalog en `routers/`, `services/`, `repositories/` y `schemas/`; SQL de usuarios en `_common/repositories/user_repository.py`; contratos y códigos de error sin cambios | ✅ `2cf37e0` |
| 3 | Rotación obligatoria de contraseña, `seed_demo --dev-users/--reset-dev-passwords`, `backend/scripts/bootstrap_admin.py` | ✅ `305a3f7` |
| 4 | Guardas en `tests/support/architecture_rules.py` para los 6 servicios y `backend/scripts`, cada regla con su prueba negativa en `tmp_path` | ✅ `ca27ae1` |
| 5 | Verificación final (detalle abajo) | ✅ verificada; falta el push |

**Evidencia de la Tarea 5:**
- 192 pruebas pasan en 3 corridas seguidas.
- Los 6 `/health` responden 200 vía nginx (`127.0.0.1:8080`).
- Recorrido real: login → 403 → `/password/change` → 200, y luego la contraseña vieja da 401. El usuario temporal se borró.
- Búsqueda de secretos limpia; solo `.env.example` está trackeado.

## 3. Reglas obligatorias

### Arquitectura (sin monolitos, vigiladas por `tests/architecture/test_service_layout.py`)
- `main.py` ≤ 40 líneas y solo cablea. Ningún archivo `.py` pasa de 300 líneas.
- Los routers no tienen SQL ni lógica de negocio y **no importan repositorios**.
- Services, use cases y repositorios no importan FastAPI ni Starlette ni usan `HTTPException`.
- `_common/domain` no usa SQLAlchemy ni FastAPI. En `_common/`, solo `auth.py`, `http_errors.py` y `health.py` pueden importar FastAPI.
- Todo `except` loggea o re-lanza; nunca `except: pass`.
- `_common/order_service.py` está prohibido, ni siquiera como wrapper.
- Cada servicio con `app/main.py` debe figurar en `LAYERED_SERVICES`.
- Los errores de negocio son `DomainError`, que `http_errors.py` traduce a `{"detail", "code"}`.

### Entrada a cocina y TRANSFER (no negociable)
- Ningún pedido web público ni ningún `TRANSFER` llega a cocina sin confirmación administrativa. Esto incluye un POS con TRANSFER, que queda `PENDING` hasta que el ADMIN lo confirme.
- `/posprivate` con efectivo (`CASH`) o tarjeta (`LOCAL_CARD`) entra directo como `ACCEPTED`/`CONFIRMED` y se publica a cocina.
- La política vive en `_common/domain/order_entry.decide_entry`.
- El flujo del KDS es `PENDING → ACCEPTED → PREPARING → READY → DELIVERED`.
- Webhook de Telegram: un bloqueo de negocio responde `200` con `ok:false`; `401/403/503` quedan solo para fallos del secret.

### Rotación de contraseñas y secretos
- Con `must_change_password=True`, `get_current_user` (y `get_optional_user`) responden **403 `password_change_required`** en los 6 servicios.
- Solo `GET /me` y `POST /password/change` aceptan un usuario pendiente (`get_current_user_pending_ok`). `/me` devuelve únicamente `id`, `role` y `must_change_password`.
- `POST /password/change`:
  - Verifica la contraseña actual (401 `invalid_credentials`).
  - Aplica la política (12 a 128 caracteres, distinta de la actual, sin el usuario del correo; si no se cumple, 422).
  - Guarda el hash nuevo y `must_change_password=False` en **una sola transacción**, con la fila bloqueada y rollback ante fallo.
- Las credenciales se muestran **una sola vez por stdout**. Nunca van a logging, a archivos ni en texto plano a la BD, y nunca se escriben en el código ni en las pruebas.
- `seed_demo` aborta con `ENVIRONMENT=production`. `bootstrap_admin.py` sí funciona en producción y se niega si ya existe un ADMIN activo.
- Todo secreto vive en `.env` (sin trackear).
- Las fábricas de prueba crean usuarios ya rotados (`must_change_password=False`); las pruebas de rotación usan cuentas en `True`.

## 4. Mapa rápido de código (Día 6)

- `services/_common/`:
  - `domain/`: `order_entry`, `order_pricing`, `password_policy`, `errors`.
  - `repositories/`: `order_repository`, `product_repository`, `user_repository`.
  - `use_cases/`: `create_order`, `order_queries`, `order_transitions`.
  - `security/`: `passwords` y `tokens`.
  - `auth.py`.
- `services/identity/app/`: `routers/auth.py`, `services/{auth_service,password_service}.py` y `schemas/auth.py`.
- `services/catalog/app/`: `routers/menu.py`, `services/menu_service.py` y `repositories/menu_repository.py`.
- `backend/scripts/`: `seed_demo.py`, `dev_accounts.py`, `credentials_output.py` y `bootstrap_admin.py`.
- Pruebas: `tests/day6/` y `tests/architecture/`, con las reglas en `tests/support/architecture_rules.py`.

## 5. Comandos

```powershell
docker compose --profile test run --rm tests pytest -q -p no:cacheprovider tests
docker compose up -d --build
docker compose exec identity python backend/scripts/bootstrap_admin.py --email <correo> --nombre "<nombre>"
```

Para editar archivos desde PowerShell 5.1, usa `[IO.File]::ReadAllText/WriteAllText`. Los mensajes de commit se escriben en un archivo y se pasan con `git commit -F <archivo>`.

## 6. Siguiente paso exacto al abrir una sesión nueva

1. Leer este archivo y `docs/superpowers/plans/2026-12-17-dia6-desmonolitizar-rotacion.md`.
2. `git status --short --branch`: la rama debe ir `ahead 4` con `c2c5354..ca27ae1`, y el único cambio sin commit debe ser este archivo.
3. **Las tareas 1 a 5 ya están hechas: no las rehagas.** Corre una vez la suite para confirmar 192 en verde.
4. Pregunta al usuario si hace push de los 4 commits (más este checkpoint, si decide commitearlo) a `origin/feat/sprint01-fullstack-gcp`. No hagas push sin un "sí" explícito.
5. Después: planificar el Día 7 con writing-plans antes de tocar código.

**Pendientes y observaciones abiertas:**
- Los tokens emitidos antes de rotar siguen siendo válidos; revocarlos requiere versionar el token.
- `GET /orders/{id}` es público, así que con un token pendiente responde igual que a un anónimo.
