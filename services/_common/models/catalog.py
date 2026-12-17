"""Modelos de catálogo: categorías, productos y modificadores."""

from decimal import Decimal
import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import Base
from .types import UUIDType


class Category(Base):
    __tablename__ = "CATEGORIES"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    orden: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("1"))

    products: Mapped[list["Product"]] = relationship(back_populates="category")


class Product(Base):
    __tablename__ = "PRODUCTS"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("CATEGORIES.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    nombre: Mapped[str] = mapped_column(String(150), nullable=False)
    precio: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    disponible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("1"))

    category: Mapped["Category"] = relationship(back_populates="products")
    modifier_groups: Mapped[list["ProductModifierGroup"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("precio >= 0", name="ck_products_precio_nonneg"),
    )


class ModifierGroup(Base):
    __tablename__ = "MODIFIER_GROUPS"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String(100), nullable=False)
    minimo: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    maximo: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))

    products: Mapped[list["ProductModifierGroup"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )
    modifiers: Mapped[list["Modifier"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("minimo >= 0", name="ck_modifier_groups_minimo_nonneg"),
        CheckConstraint("maximo >= minimo", name="ck_modifier_groups_maximo_ge_minimo"),
    )


class ProductModifierGroup(Base):
    __tablename__ = "PRODUCT_MODIFIER_GROUPS"

    product_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("PRODUCTS.id", ondelete="CASCADE"), primary_key=True
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("MODIFIER_GROUPS.id", ondelete="CASCADE"), primary_key=True
    )

    product: Mapped["Product"] = relationship(back_populates="modifier_groups")
    group: Mapped["ModifierGroup"] = relationship(back_populates="products")


class Modifier(Base):
    __tablename__ = "MODIFIERS"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("MODIFIER_GROUPS.id", ondelete="CASCADE"), nullable=False, index=True
    )
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    precio_extra: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00"), server_default=text("0.00")
    )

    group: Mapped["ModifierGroup"] = relationship(back_populates="modifiers")

    __table_args__ = (
        CheckConstraint("precio_extra >= 0", name="ck_modifiers_precio_extra_nonneg"),
    )
