# Día 7: checkpoint de contexto

Sirve para arrancar el Día 8 (frontend + GCP) en una sesión nueva. Ante cualquier duda manda el código. Plan del Día 7: `docs/superpowers/plans/2026-12-17-dia7-sesiones-y-superficie-publica.md`. Reglas vigentes del Día 6 (siguen aplicando): `docs/superpowers/plans/dia6-contexto.md` §3.

## 1. Estado del repo (al 2026-12-17)

- Rama `feat/sprint01-fullstack-gcp`, remoto `https://github.com/sebashuesca/RYVA-BURGUERS`.
- En `origin` hasta `8c79451` (checkpoint del Día 6). Commits del Día 7, **sin push** hasta que el usuario lo apruebe:

  | Commit | Contenido |
  |---|---|
  | `b7d8e13` | Tokens revocables: claim `ver` + `USERS.token_version` (migración `a41c9e7b3d62`) |
  | `53dfd55` | Alta de personal: política 12–128 y rotación siempre obligatoria |
  | `7c7bd8b` | Pedidos públicos con `X-Order-Token` (hash), vista recortada, idempotencia ≥ 16 (migración `c7e2f49a1b85`) |
  | `15c42bf` | Límite de login y cambio de contraseña en Redis |
  | `724d12b` | `test_day3_core.py` partido en `tests/day3/`; guarda de 300 líneas sobre `tests/` |
  | `7bee3b3` | Revisión final: reserva atómica, `TRUSTED_PROXY_CIDRS`, `PATCH` con `null`, `REDIS_DB=1` en pruebas, reset dev revoca sesiones |
  | `2c1a3b7` | Fallos de política no bloquean la rotación; la guarda de routers cubre `async def` |
  | `28116d6` | Reintento idempotente de `POST /orders` reemite el token de seguimiento |
  | (cierre) | README y este checkpoint (`docs: ...`, el último commit de la rama) |

- Pruebas: 275 en verde en Docker.
- BD de desarrollo `ryva_burgers` en el head de Alembic `c7e2f49a1b85`. Las migraciones se probaron con upgrade → downgrade → upgrade y `alembic check` sin deriva, en una base temporal ya borrada.
- Stack reconstruido: los 6 `/health` dan 200 vía nginx y el límite de login responde 429 de punta a punta.

## 2. Contratos que el frontend debe respetar

- **Login:** `POST /api/identity/login` devuelve `access_token` y `must_change_password`. Si es `true`, el único camino es `POST /api/identity/password/change {current_password, new_password}`, que devuelve un token nuevo; el anterior queda revocado (401).
- **Errores:** siempre `{"detail", "code"}`. Códigos que la UI debe manejar: `invalid_credentials` (401), `password_change_required` (403), `too_many_attempts` (429, cabecera `Retry-After`), `invalid_command` (422), `not_found` (404).
- **Pedido web:**
  - `POST /api/orders/orders` con `idempotency_key` de al menos 16 caracteres (usar un UUID). Devuelve `201` con `tracking_token`.
  - Guardar el `tracking_token` en el cliente y mandarlo en `X-Order-Token` para `GET /orders/{id}` y `POST /orders/{id}/payment/declare`.
  - Si se pierde la respuesta, reintentar con la misma clave: `200` con un token **nuevo**; el anterior deja de valer.
  - Sin token válido la respuesta es `404`.
- **Personal:** el KDS usa `GET /api/kitchen/stream` (SSE con Bearer, vía `fetch` + `ReadableStream`).

## 3. Operación

```powershell
docker compose up -d --build
docker compose exec admin-api alembic upgrade head
docker compose exec admin-api python -m backend.scripts.bootstrap_admin --email <correo> --nombre "<nombre>"
docker compose exec admin-api python -m backend.scripts.seed_demo --dev-users
docker compose --profile test run --rm tests pytest -q -p no:cacheprovider tests
```

Los scripts y Alembic solo existen en la imagen de `admin-api`. El comando `exec identity ...` del checkpoint del Día 6 era incorrecto.

En PowerShell 5.1 los commits se escriben con `git commit -F <archivo>`, con el archivo sin BOM. Para SQL con root, el SQL va por stdin: `Get-Content x.sql | docker exec -i ryva-mariadb sh -c 'mariadb -uroot -p"$MARIADB_ROOT_PASSWORD"'`.

## 4. Pendientes para el Día 8 (GCP)

- **Proxy de confianza:** en Cloud Run cada servicio tiene URL pública propia. Hay que restringir el ingreso (solo el balanceador o gateway) y fijar `TRUSTED_PROXY_CIDRS` a las redes reales del proxy; si no, el límite de login quedaría por IP del proxy o por cabecera falsificable. Detrás de un balanceador de Google, la IP real del cliente viene en `X-Forwarded-For`, que hoy no se lee.
- **SSE de cocina:** un stream ya abierto sobrevive a la revocación del token, porque solo se valida al abrir. Conviene revalidar periódicamente.
- **Secretos:** en GCP pasan de `.env` a Secret Manager. Redis va a Memorystore (fijar `REDIS_DB`) y MariaDB a Cloud SQL (MySQL), con `alembic upgrade head` como paso del despliegue.
- **Deuda menor aparcada:**
  - `_role_of` está duplicado (`orders` router y service).
  - `X-Order-Token` no tiene límite de longitud.
  - `Retry-After` siempre vale 900 en vez del TTL restante.
  - `get_user_for_update` de admin-api también bloquea la fila del rol (por el `joinedload`).
  - Se abre una conexión Redis por login.
  - El warning de deprecación de Starlette/anyio aparece en cada corrida y ya existía.
- **Fuera de alcance hasta ahora:** el acoplamiento por `_common/models` con una BD única para todos los servicios.

## 5. Siguiente paso exacto al abrir una sesión nueva

1. Leer este archivo y `README.md`.
2. `git status --short --branch`: árbol limpio. Si el usuario aún no aprobó el push, la rama va por delante de `origin` con los commits de la tabla.
3. Correr la suite una vez para confirmar 275 en verde.
4. Planificar el Día 8 (frontend + GCP) con brainstorming y writing-plans antes de tocar código, manteniendo capas, TDD y sin monolitos.
