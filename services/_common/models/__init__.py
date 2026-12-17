"""Modelos ORM por dominio; este paquete reexporta todo para `from _common.models import X`."""

from .types import PreciseDateTime, UUIDType, utcnow
from .identity import Role, User
from .catalog import Category, Product, ModifierGroup, ProductModifierGroup, Modifier
from .orders import Order, OrderItem, OrderItemModifier, Payment, OrderStatusHistory
from .messaging import OutboxEvent, NotificationAttempt

__all__ = [
    "Category",
    "Modifier",
    "ModifierGroup",
    "NotificationAttempt",
    "Order",
    "OrderItem",
    "OrderItemModifier",
    "OrderStatusHistory",
    "OutboxEvent",
    "Payment",
    "PreciseDateTime",
    "Product",
    "ProductModifierGroup",
    "Role",
    "UUIDType",
    "User",
    "utcnow",
]
