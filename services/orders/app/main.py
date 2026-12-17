import uuid
from fastapi import Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from _common.auth import get_optional_user, require_roles
from _common.db import get_db
from _common.health import create_service_app
from _common.models import User
from _common.order_service import create_order_tx, load_order_by_idempotency, load_order_full
from _common.schemas import OrderCreateIn, OrderOut, PaymentOut
from _common.use_cases.order_transitions import accept_order as accept_order_uc
from _common.use_cases.order_transitions import declare_transfer_payment as declare_transfer_payment_uc

app = create_service_app(
    service_name="orders",
    description="Servicio de pedidos web/POS, validacion de modificadores, precios e idempotencia.",
    root_path="/api/orders",
)


@app.post("/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreateIn,
    response: Response,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> OrderOut:
    if payload.origen == "POS":
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Autenticación requerida para pedidos POS",
            )
        role_name = user.role.nombre if user.role else None
        if role_name not in ("ADMIN", "CASHIER"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Rol insuficiente para registrar pedidos POS",
            )

    order, created = create_order_tx(db, payload, actor_user_id=user.id if user else None)
    if not created:
        response.status_code = status.HTTP_200_OK
    return OrderOut.model_validate(order)


@app.post("/pos", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
@app.post("/orders/pos", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_pos_order(
    payload: OrderCreateIn,
    response: Response,
    db: Session = Depends(get_db),
    staff_user: User = Depends(require_roles("ADMIN", "CASHIER")),
) -> OrderOut:
    """Flujo B (/posprivate): crea pedido POS directo en estado ACCEPTED hacia cocina."""
    pos_payload = payload.model_copy(update={"origen": "POS"})
    order, created = create_order_tx(
        db, pos_payload, actor_user_id=staff_user.id, direct_pos=True
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return OrderOut.model_validate(order)


@app.post("/orders/{order_id}/payment/declare", response_model=PaymentOut)
def declare_transfer_payment(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> PaymentOut:
    """Marca un pago TRANSFER como DECLARED sin cambiar el pedido a ACCEPTED (Regla P0)."""
    payment = declare_transfer_payment_uc(db, order_id)
    return PaymentOut.model_validate(payment)


@app.post("/orders/{order_id}/accept", response_model=OrderOut)
def accept_order(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    staff_user: User = Depends(require_roles("ADMIN", "CASHIER")),
) -> OrderOut:
    """Acepta pedidos CASH/LOCAL_CARD manualmente; bloquea TRANSFER no confirmado (Regla P0)."""
    order = accept_order_uc(db, order_id, actor_user_id=staff_user.id)
    return OrderOut.model_validate(order)


@app.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: uuid.UUID, db: Session = Depends(get_db)) -> OrderOut:
    order = load_order_full(db, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pedido no encontrado")
    return OrderOut.model_validate(order)


@app.get("/orders/by-idempotency/{idempotency_key}", response_model=OrderOut)
def get_order_by_idempotency(idempotency_key: str, db: Session = Depends(get_db)) -> OrderOut:
    order = load_order_by_idempotency(db, idempotency_key)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pedido no encontrado")
    return OrderOut.model_validate(order)
