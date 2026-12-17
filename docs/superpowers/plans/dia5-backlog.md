# Día 5 — Backlog heredado del cierre del Día 4

Origen: cierre del Día 4 (`docs/superpowers/plans/2026-12-17-dia4-cierre-p0-outbox-telegram.md`).

## P1 — Modo simulador de Telegram (`NOTIFICATION_MODE`)

**Problema:** `.env.example` declara `NOTIFICATION_MODE=simulator`, pero ningún código lo lee.
Con un `TELEGRAM_BOT_TOKEN` de placeholder, el outbox worker llama a `https://api.telegram.org`,
recibe 401/404 (no reintentable) y marca cada aviso como `FAILED`: en local los avisos se "pierden".

**Hacer una de dos (preferida la A):**

- **A. Conectar el modo.** En `services/notification-worker/app/clients/telegram_client.py`,
  `TelegramConfig.from_env()` lee `NOTIFICATION_MODE`:
  - `telegram` → comportamiento actual (Bot API real).
  - `simulator` → no hace llamadas externas: un `SimulatedTelegramClient` registra el mensaje
    (log + intento `SENT` con `detalle="SIMULATED"`) para que el flujo web → outbox → webhook
    se pueda probar sin token.
  - valor desconocido → warning y pausa del outbox (igual que hoy sin config).
  - Pruebas: `simulator` no hace HTTP y deja intentos `SENT`; `telegram` sin token pausa;
    un valor inválido pausa con warning.
- **B. Documentar** en `README.md` cómo probar sin token real:
  1. Levantar `tests/support/telegram_simulator.py` (servidor HTTP local) y apuntar
     `TELEGRAM_API_BASE_URL` a él, con un `TELEGRAM_BOT_TOKEN` cualquiera.
  2. Simular el botón del operador con
     `POST /api/notifications/webhook/telegram`, la cabecera
     `X-Telegram-Bot-Api-Secret-Token: $TELEGRAM_WEBHOOK_SECRET` y el cuerpo
     `TelegramBotSimulator.build_callback_update("approve:<order_id>", chat_id=..., from_id=...)`.

Si se elige B, eliminar `NOTIFICATION_MODE` de `.env.example` para no sugerir un modo inexistente.

## P1 — Resto del Día 5

- Dividir `services/admin-api/app/main.py` (~400 líneas) en `routers/` + casos de uso, como `orders`.
- KDS `/kitchen`: transiciones `ACCEPTED → PREPARING → READY → DELIVERED`, suscripción al canal
  Redis `ryva:kitchen:orders` (hoy `services/kitchen/app/main.py` es un esqueleto).
- Extender `tests/day4/test_service_layout.py` a `admin-api` y `kitchen`.
