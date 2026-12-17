"""
Política pura de acceso a pedidos (sin BD ni HTTP).

Un pedido es visible para el personal, para su dueño autenticado o para quien presente su
token de seguimiento. El token solo se guarda como hash SHA-256 y se compara en tiempo constante.
"""

import hashlib
import hmac
import uuid

from .errors import AccessDenied, AuthenticationRequired

ORDER_VIEWER_STAFF_ROLES = frozenset({"ADMIN", "CASHIER", "KITCHEN"})
POS_STAFF_ROLES = frozenset({"ADMIN", "CASHIER"})


def hash_tracking_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def can_view_order(
    *,
    order_user_id: uuid.UUID | None,
    tracking_token_hash: str | None,
    viewer_id: uuid.UUID | None,
    viewer_role: str | None,
    presented_token: str | None,
) -> bool:
    if viewer_role in ORDER_VIEWER_STAFF_ROLES:
        return True
    if order_user_id is not None and viewer_id is not None and order_user_id == viewer_id:
        return True
    if not tracking_token_hash or presented_token is None:
        return False
    return hmac.compare_digest(hash_tracking_token(presented_token), tracking_token_hash)


def ensure_pos_origin_is_staff(origen: str, viewer_role: str | None) -> None:
    """Solo el personal de caja registra pedidos con origen POS por la ruta pública."""
    if origen != "POS":
        return
    if viewer_role is None:
        raise AuthenticationRequired("Autenticación requerida para pedidos POS")
    if viewer_role not in POS_STAFF_ROLES:
        raise AccessDenied("Rol insuficiente para registrar pedidos POS")
