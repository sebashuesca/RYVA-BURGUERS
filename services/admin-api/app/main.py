from decimal import Decimal
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from _common.auth import hash_password, require_roles
from _common.db import get_db
from _common.health import create_service_app
from _common.models import (
    Category,
    Modifier,
    ModifierGroup,
    Order,
    OrderItem,
    OrderStatusHistory,
    Payment,
    Product,
    ProductModifierGroup,
    Role,
    User,
    utcnow,
)
from _common.domain.order_states import validate_order_transition
from _common.messaging.kitchen_publisher import safe_publish_kitchen_order
from _common.schemas import (
    CategoryCreateIn,
    CategoryOut,
    CategoryUpdateIn,
    ModifierCreateIn,
    ModifierGroupCreateIn,
    ModifierGroupOut,
    ModifierGroupUpdateIn,
    ModifierOut,
    ModifierUpdateIn,
    OrderOut,
    PaymentDecisionIn,
    PaymentOut,
    ProductCreateIn,
    ProductModifierGroupsAttachIn,
    ProductOut,
    ProductUpdateIn,
    ReportPaymentMethodSummary,
    ReportSummaryOut,
    RoleOut,
    UserCreateIn,
    UserOut,
    UserUpdateIn,
)

app = create_service_app(
    service_name="admin-api",
    description="API administrativa protegida por RBAC (ADMIN) para catalogo, usuarios, pagos y reportes.",
    root_path="/api/admin",
)

admin_router = APIRouter(dependencies=[Depends(require_roles("ADMIN"))])


def _get_or_404(db: Session, model, entity_id: uuid.UUID, label: str):
    obj = db.get(model, entity_id)
    if not obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{label} no encontrado")
    return obj


def _to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        role_id=user.role_id,
        role_nombre=user.role.nombre if user.role else None,
        nombre=user.nombre,
        correo=user.correo,
        activo=user.activo,
        must_change_password=user.must_change_password,
    )


# ---------------------------------------------------------------------------
# 1. Gestión de Catálogo
# ---------------------------------------------------------------------------
@admin_router.get("/categories", response_model=list[CategoryOut])
def list_categories(db: Session = Depends(get_db)) -> list[CategoryOut]:
    rows = db.scalars(select(Category).order_by(Category.orden.asc(), Category.nombre.asc())).all()
    return [CategoryOut.model_validate(c) for c in rows]


@admin_router.post("/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(payload: CategoryCreateIn, db: Session = Depends(get_db)) -> CategoryOut:
    category = Category(nombre=payload.nombre.strip(), orden=payload.orden, activo=payload.activo)
    db.add(category)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Categoría duplicada")
    db.refresh(category)
    return CategoryOut.model_validate(category)


@admin_router.patch("/categories/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: uuid.UUID, payload: CategoryUpdateIn, db: Session = Depends(get_db)
) -> CategoryOut:
    category = _get_or_404(db, Category, category_id, "Categoría")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(category, field, val.strip() if isinstance(val, str) else val)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Nombre de categoría duplicado")
    db.refresh(category)
    return CategoryOut.model_validate(category)


@admin_router.delete("/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    category = _get_or_404(db, Category, category_id, "Categoría")
    db.delete(category)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede eliminar la categoría porque tiene productos asociados",
        )


@admin_router.get("/products", response_model=list[ProductOut])
def list_products(db: Session = Depends(get_db)) -> list[ProductOut]:
    rows = db.scalars(select(Product).order_by(Product.nombre.asc())).all()
    return [ProductOut.model_validate(p) for p in rows]


@admin_router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(payload: ProductCreateIn, db: Session = Depends(get_db)) -> ProductOut:
    _get_or_404(db, Category, payload.category_id, "Categoría")
    product = Product(
        category_id=payload.category_id,
        nombre=payload.nombre.strip(),
        precio=payload.precio,
        disponible=payload.disponible,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return ProductOut.model_validate(product)


@admin_router.patch("/products/{product_id}", response_model=ProductOut)
def update_product(
    product_id: uuid.UUID, payload: ProductUpdateIn, db: Session = Depends(get_db)
) -> ProductOut:
    product = _get_or_404(db, Product, product_id, "Producto")
    updates = payload.model_dump(exclude_unset=True)
    if "category_id" in updates:
        _get_or_404(db, Category, updates["category_id"], "Categoría")
    for field, val in updates.items():
        setattr(product, field, val.strip() if isinstance(val, str) else val)
    db.commit()
    db.refresh(product)
    return ProductOut.model_validate(product)


@admin_router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(product_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    product = _get_or_404(db, Product, product_id, "Producto")
    db.delete(product)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede eliminar el producto porque tiene pedidos asociados",
        )


@admin_router.get("/modifier-groups", response_model=list[ModifierGroupOut])
def list_modifier_groups(db: Session = Depends(get_db)) -> list[ModifierGroupOut]:
    rows = db.scalars(select(ModifierGroup).order_by(ModifierGroup.nombre.asc())).all()
    return [ModifierGroupOut.model_validate(g) for g in rows]


@admin_router.post("/modifier-groups", response_model=ModifierGroupOut, status_code=status.HTTP_201_CREATED)
def create_modifier_group(
    payload: ModifierGroupCreateIn, db: Session = Depends(get_db)
) -> ModifierGroupOut:
    if payload.maximo < payload.minimo:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="maximo debe ser mayor o igual que minimo",
        )
    group = ModifierGroup(nombre=payload.nombre.strip(), minimo=payload.minimo, maximo=payload.maximo)
    db.add(group)
    db.commit()
    db.refresh(group)
    return ModifierGroupOut.model_validate(group)


@admin_router.patch("/modifier-groups/{group_id}", response_model=ModifierGroupOut)
def update_modifier_group(
    group_id: uuid.UUID, payload: ModifierGroupUpdateIn, db: Session = Depends(get_db)
) -> ModifierGroupOut:
    group = _get_or_404(db, ModifierGroup, group_id, "Grupo de modificadores")
    updates = payload.model_dump(exclude_unset=True)
    new_min = updates.get("minimo", group.minimo)
    new_max = updates.get("maximo", group.maximo)
    if new_max < new_min:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="maximo debe ser mayor o igual que minimo",
        )
    for field, val in updates.items():
        setattr(group, field, val.strip() if isinstance(val, str) else val)
    db.commit()
    db.refresh(group)
    return ModifierGroupOut.model_validate(group)


@admin_router.delete("/modifier-groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_modifier_group(group_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    group = _get_or_404(db, ModifierGroup, group_id, "Grupo de modificadores")
    db.delete(group)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede eliminar el grupo porque está referenciado en pedidos",
        )


@admin_router.get("/modifiers", response_model=list[ModifierOut])
def list_modifiers(db: Session = Depends(get_db)) -> list[ModifierOut]:
    rows = db.scalars(select(Modifier).order_by(Modifier.nombre.asc())).all()
    return [ModifierOut.model_validate(m) for m in rows]


@admin_router.post("/modifiers", response_model=ModifierOut, status_code=status.HTTP_201_CREATED)
def create_modifier(payload: ModifierCreateIn, db: Session = Depends(get_db)) -> ModifierOut:
    _get_or_404(db, ModifierGroup, payload.group_id, "Grupo de modificadores")
    mod = Modifier(
        group_id=payload.group_id,
        nombre=payload.nombre.strip(),
        precio_extra=payload.precio_extra,
    )
    db.add(mod)
    db.commit()
    db.refresh(mod)
    return ModifierOut.model_validate(mod)


@admin_router.patch("/modifiers/{modifier_id}", response_model=ModifierOut)
def update_modifier(
    modifier_id: uuid.UUID, payload: ModifierUpdateIn, db: Session = Depends(get_db)
) -> ModifierOut:
    mod = _get_or_404(db, Modifier, modifier_id, "Modificador")
    updates = payload.model_dump(exclude_unset=True)
    if "group_id" in updates:
        _get_or_404(db, ModifierGroup, updates["group_id"], "Grupo de modificadores")
    for field, val in updates.items():
        setattr(mod, field, val.strip() if isinstance(val, str) else val)
    db.commit()
    db.refresh(mod)
    return ModifierOut.model_validate(mod)


@admin_router.delete("/modifiers/{modifier_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_modifier(modifier_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    mod = _get_or_404(db, Modifier, modifier_id, "Modificador")
    db.delete(mod)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede eliminar el modificador porque está referenciado en pedidos",
        )


@admin_router.post("/products/{product_id}/modifier-groups", status_code=status.HTTP_200_OK)
def sync_product_modifier_groups(
    product_id: uuid.UUID,
    payload: ProductModifierGroupsAttachIn,
    db: Session = Depends(get_db),
) -> dict[str, list[uuid.UUID]]:
    _get_or_404(db, Product, product_id, "Producto")
    unique_group_ids = list(dict.fromkeys(payload.group_ids))
    for gid in unique_group_ids:
        _get_or_404(db, ModifierGroup, gid, "Grupo de modificadores")

    existing_links = db.scalars(
        select(ProductModifierGroup).where(ProductModifierGroup.product_id == product_id)
    ).all()
    for link in existing_links:
        db.delete(link)
    db.flush()

    for gid in unique_group_ids:
        db.add(ProductModifierGroup(product_id=product_id, group_id=gid))
    db.commit()
    return {"group_ids": unique_group_ids}


@admin_router.delete(
    "/products/{product_id}/modifier-groups/{group_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def detach_product_modifier_group(
    product_id: uuid.UUID, group_id: uuid.UUID, db: Session = Depends(get_db)
) -> None:
    link = db.scalar(
        select(ProductModifierGroup).where(
            ProductModifierGroup.product_id == product_id,
            ProductModifierGroup.group_id == group_id,
        )
    )
    if not link:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asociación no encontrada")
    db.delete(link)
    db.commit()


# ---------------------------------------------------------------------------
# 2. Gestión de Usuarios y Roles
# ---------------------------------------------------------------------------
@admin_router.get("/roles", response_model=list[RoleOut])
def list_roles(db: Session = Depends(get_db)) -> list[RoleOut]:
    rows = db.scalars(select(Role).order_by(Role.nombre.asc())).all()
    return [RoleOut.model_validate(r) for r in rows]


@admin_router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db)) -> list[UserOut]:
    rows = db.scalars(
        select(User).options(joinedload(User.role)).order_by(User.nombre.asc())
    ).all()
    return [_to_user_out(u) for u in rows]


@admin_router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(payload: UserCreateIn, db: Session = Depends(get_db)) -> UserOut:
    role = _get_or_404(db, Role, payload.role_id, "Rol")
    user = User(
        role_id=role.id,
        nombre=payload.nombre.strip(),
        correo=str(payload.correo).strip().lower(),
        password_hash=hash_password(payload.password),
        activo=payload.activo,
        must_change_password=payload.must_change_password,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Correo ya registrado")
    db.refresh(user)
    user.role = role
    return _to_user_out(user)


@admin_router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID, payload: UserUpdateIn, db: Session = Depends(get_db)
) -> UserOut:
    user = db.scalar(select(User).options(joinedload(User.role)).where(User.id == user_id))
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    updates = payload.model_dump(exclude_unset=True)
    if "role_id" in updates:
        _get_or_404(db, Role, updates["role_id"], "Rol")
    for field, val in updates.items():
        setattr(user, field, val.strip() if isinstance(val, str) else val)

    db.commit()
    db.refresh(user)
    loaded = db.scalar(select(User).options(joinedload(User.role)).where(User.id == user.id))
    assert loaded is not None
    return _to_user_out(loaded)


# ---------------------------------------------------------------------------
# 3. Bandeja Operativa de Pagos y Pedidos
# ---------------------------------------------------------------------------
@admin_router.get("/orders", response_model=list[OrderOut])
def list_orders(
    estado: str | None = Query(default=None),
    origen: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[OrderOut]:
    stmt = select(Order).options(
        selectinload(Order.items).selectinload(OrderItem.modifiers),
        selectinload(Order.payments),
        selectinload(Order.status_history),
    )
    if estado:
        stmt = stmt.where(Order.estado == estado)
    if origen:
        stmt = stmt.where(Order.origen == origen)
    rows = db.scalars(stmt.limit(200)).all()
    return [OrderOut.model_validate(o) for o in rows]


@admin_router.post("/payments/{payment_id}/confirm", response_model=PaymentOut)
def confirm_payment(
    payment_id: uuid.UUID,
    payload: PaymentDecisionIn | None = None,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("ADMIN")),
) -> PaymentOut:
    payment = db.scalar(
        select(Payment).where(Payment.id == payment_id).with_for_update()
    )
    if not payment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pago no encontrado")
    if payment.estado not in ("PENDING", "DECLARED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"El pago en estado '{payment.estado}' no puede confirmarse",
        )

    order = db.scalar(
        select(Order).options(selectinload(Order.items)).where(Order.id == payment.order_id).with_for_update()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pedido no encontrado")

    target_status = payload.target_order_status if payload and payload.target_order_status else "ACCEPTED"
    if order.estado == "PENDING":
        validate_order_transition(order.estado, target_status)

    now = utcnow()
    payment.estado = "CONFIRMED"
    payment.confirmado_por = admin_user.id
    payment.confirmado_en = now

    if order.estado in ("PENDING", "ACCEPTED") and order.estado != target_status:
        prev_status = order.estado
        order.estado = target_status
        db.add(
            OrderStatusHistory(
                order_id=order.id,
                estado_anterior=prev_status,
                estado_nuevo=target_status,
                actor_id=admin_user.id,
                fecha=now,
            )
        )

    db.commit()
    db.refresh(payment)
    if order.estado == "ACCEPTED":
        safe_publish_kitchen_order(order)
    return PaymentOut.model_validate(payment)


@admin_router.post("/payments/{payment_id}/reject", response_model=PaymentOut)
def reject_payment(
    payment_id: uuid.UUID,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("ADMIN")),
) -> PaymentOut:
    payment = db.scalar(
        select(Payment).where(Payment.id == payment_id).with_for_update()
    )
    if not payment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pago no encontrado")
    if payment.estado not in ("PENDING", "DECLARED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"El pago en estado '{payment.estado}' no puede rechazarse",
        )

    order = db.scalar(
        select(Order).where(Order.id == payment.order_id).with_for_update()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pedido no encontrado")

    now = utcnow()
    payment.estado = "REJECTED"
    payment.confirmado_por = admin_user.id
    payment.confirmado_en = now

    if order.estado in ("PENDING", "ACCEPTED"):
        validate_order_transition(order.estado, "REJECTED")
        prev_status = order.estado
        order.estado = "REJECTED"
        db.add(
            OrderStatusHistory(
                order_id=order.id,
                estado_anterior=prev_status,
                estado_nuevo="REJECTED",
                actor_id=admin_user.id,
                fecha=now,
            )
        )

    db.commit()
    db.refresh(payment)
    return PaymentOut.model_validate(payment)


# ---------------------------------------------------------------------------
# 4. Reportes Operativos
# ---------------------------------------------------------------------------
@admin_router.get("/reports/summary", response_model=ReportSummaryOut)
def operational_report(db: Session = Depends(get_db)) -> ReportSummaryOut:
    by_status_rows = db.execute(
        select(Order.estado, func.count(Order.id)).group_by(Order.estado)
    ).all()
    by_origin_rows = db.execute(
        select(Order.origen, func.count(Order.id)).group_by(Order.origen)
    ).all()
    confirmed_payment_rows = db.execute(
        select(
            Payment.metodo,
            func.coalesce(func.sum(Payment.monto), 0),
            func.count(Payment.id),
        )
        .where(Payment.estado == "CONFIRMED")
        .group_by(Payment.metodo)
    ).all()

    method_summaries: list[ReportPaymentMethodSummary] = []
    overall = Decimal("0.00")
    for metodo, total_val, count_val in confirmed_payment_rows:
        amount = Decimal(str(total_val)).quantize(Decimal("0.01"))
        overall += amount
        method_summaries.append(
            ReportPaymentMethodSummary(
                metodo=metodo,
                total_confirmado=amount,
                cantidad=int(count_val),
            )
        )

    return ReportSummaryOut(
        pedidos_por_estado={str(k): int(v) for k, v in by_status_rows},
        pedidos_por_origen={str(k): int(v) for k, v in by_origin_rows},
        totales_confirmados_por_metodo=method_summaries,
        total_confirmado_general=overall.quantize(Decimal("0.01")),
    )


app.include_router(admin_router)
