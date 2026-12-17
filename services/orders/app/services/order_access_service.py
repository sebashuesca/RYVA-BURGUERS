"""
Acceso público a pedidos: visibilidad por personal, dueño o token de seguimiento.

Un pedido que existe pero no es visible responde igual que uno inexistente (404 con el mismo
texto), para no revelar qué UUID corresponde a un pedido real.
"""

import uuid

from sqlalchemy.orm import Session

from _common.domain.errors import NotFoundError
from _common.domain.order_access import can_view_order
from _common.models import Order, Payment, User
from _common.use_cases import order_queries
from _common.use_cases.order_transitions import declare_transfer_payment


def _role_of(viewer: User | None) -> str | None:
    if viewer is None or viewer.role is None:
        return None
    return viewer.role.nombre


def get_visible_order(
    db: Session, order_id: uuid.UUID, *, viewer: User | None, presented_token: str | None
) -> Order:
    order = order_queries.get_order(db, order_id)
    visible = can_view_order(
        order_user_id=order.user_id,
        tracking_token_hash=order.tracking_token_hash,
        viewer_id=viewer.id if viewer else None,
        viewer_role=_role_of(viewer),
        presented_token=presented_token,
    )
    if not visible:
        raise NotFoundError(order_queries.ORDER_NOT_FOUND)
    return order


def declare_transfer(
    db: Session, order_id: uuid.UUID, *, viewer: User | None, presented_token: str | None
) -> Payment:
    """El cliente declara la transferencia de un pedido que puede ver; el pedido sigue PENDING."""
    get_visible_order(db, order_id, viewer=viewer, presented_token=presented_token)
    return declare_transfer_payment(db, order_id)
