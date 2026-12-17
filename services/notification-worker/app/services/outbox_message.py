"""Texto y botones de la alerta de Telegram para un evento ORDER_CREATED."""

from typing import Any

from _common.models import OutboxEvent


def format_outbox_message(event: OutboxEvent) -> tuple[str, dict[str, Any] | None]:
    """
    Pedidos TRANSFER: sin botones; la aprobación exige confirmación bancaria en Admin API (P0).
    Resto de métodos: botones Aceptar / Rechazar que vuelven por el webhook.
    """
    payload = event.payload or {}
    order_id = str(payload.get("order_id", event.order_id))
    payment_method = payload.get("payment_method", "CASH")

    lines = [
        f"Nuevo pedido {payload.get('origen', 'WEB')} #{order_id[:8]}",
        f"Total: ${payload.get('total', '0.00')} MXN",
        f"Metodo de pago: {payment_method}",
    ]
    if payment_method == "TRANSFER":
        lines.append("Regla P0: verificar la transferencia y confirmar el pago exclusivamente en Admin API.")
        return "\n".join(lines), None

    reply_markup = {
        "inline_keyboard": [
            [
                {"text": "Aceptar", "callback_data": f"approve:{order_id}"},
                {"text": "Rechazar", "callback_data": f"reject:{order_id}"},
            ]
        ]
    }
    return "\n".join(lines), reply_markup
