from decimal import Decimal
import secrets
import uuid
import pytest
from sqlalchemy import func, select

from _common.security.passwords import hash_password
from _common.models import (
    Category,
    Modifier,
    ModifierGroup,
    Order,
    OrderItem,
    OrderItemModifier,
    OrderStatusHistory,
    OutboxEvent,
    Payment,
    Product,
    Role,
    User,
)
from backend.scripts.seed_demo import seed_demo_data


def _get_seeded_product_and_modifiers(db_session):
    """Obtiene producto 'RYVA Clasica' y sus modificadores sembrados."""
    product = db_session.scalar(select(Product).where(Product.nombre == "RYVA Clasica"))
    assert product is not None

    termino_medio = db_session.scalar(
        select(Modifier).where(Modifier.nombre == "Termino medio")
    )
    bien_cocida = db_session.scalar(
        select(Modifier).where(Modifier.nombre == "Bien cocida")
    )
    tocino = db_session.scalar(select(Modifier).where(Modifier.nombre == "Tocino ahumado"))
    queso = db_session.scalar(select(Modifier).where(Modifier.nombre == "Doble queso cheddar"))
    carne_extra = db_session.scalar(select(Modifier).where(Modifier.nombre == "Carne extra"))
    guacamole = db_session.scalar(select(Modifier).where(Modifier.nombre == "Guacamole"))
    assert all([termino_medio, bien_cocida, tocino, queso, carne_extra, guacamole])

    return {
        "product": product,
        "termino_medio": termino_medio,
        "bien_cocida": bien_cocida,
        "tocino": tocino,
        "queso": queso,
        "carne_extra": carne_extra,
        "guacamole": guacamole,
    }


def _create_user_and_login(db_session, identity_client, role_name: str, email: str) -> tuple[User, str]:
    role = db_session.scalar(select(Role).where(Role.nombre == role_name))
    assert role is not None
    ephemeral_secret = secrets.token_urlsafe(20)
    user = User(
        role_id=role.id,
        nombre=f"Test {role_name}",
        correo=email,
        password_hash=hash_password(ephemeral_secret),
        activo=True,
        must_change_password=False,  # personal ya rotado (Día 6: la rotación pendiente bloquea)
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    resp = identity_client.post(
        "/login",
        json={"correo": email, "password": ephemeral_secret},
    )
    assert resp.status_code == 200
    return user, resp.json()["access_token"]


def test_seed_demo_idempotency_and_production_guard(db_session, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(RuntimeError, match="production"):
        seed_demo_data(db_session)

    monkeypatch.setenv("ENVIRONMENT", "development")
    first = seed_demo_data(db_session)
    second = seed_demo_data(db_session)

    assert first == second
    assert first["ROLES"] == 3
    assert first["CATEGORIES"] == 3
    assert first["PRODUCTS"] == 7
    assert first["MODIFIER_GROUPS"] == 4
    assert first["MODIFIERS"] == 10


def test_catalog_public_menu_returns_ordered_categories_and_modifier_rules(db_session, apps):
    seed_demo_data(db_session)
    resp = apps["catalog"].get("/menu")
    assert resp.status_code == 200
    data = resp.json()

    assert [cat["nombre"] for cat in data] == ["Hamburguesas", "Combos", "Bebidas"]
    clasica = next(p for p in data[0]["products"] if p["nombre"] == "RYVA Clasica")
    assert Decimal(clasica["precio"]) == Decimal("125.00")
    groups = {g["nombre"]: g for g in clasica["modifier_groups"]}
    assert groups["Termino de carne"]["minimo"] == 1
    assert groups["Termino de carne"]["maximo"] == 1
    assert groups["Extras de burger"]["minimo"] == 0
    assert groups["Extras de burger"]["maximo"] == 3


def test_order_full_persistence_with_modifiers(db_session, apps):
    seed_demo_data(db_session)
    refs = _get_seeded_product_and_modifiers(db_session)

    idem_key = f"order-persist-{uuid.uuid4()}"
    payload = {
        "origen": "WEB",
        "payment_method": "TRANSFER",
        "tiempo_estimado": 25,
        "idempotency_key": idem_key,
        "items": [
            {
                "product_id": str(refs["product"].id),
                "cantidad": 2,
                "notas": "Sin cebolla",
                "modifier_ids": [
                    str(refs["termino_medio"].id),
                    str(refs["tocino"].id),
                    str(refs["queso"].id),
                ],
            }
        ],
    }

    resp = apps["orders"].post("/orders", json=payload)
    assert resp.status_code == 201
    body = resp.json()
    order_id = uuid.UUID(body["id"])

    # (125.00 + 0.00 + 28.00 + 22.00) * 2 = 350.00
    expected_total = Decimal("350.00")
    assert Decimal(body["total"]) == expected_total

    db_session.expire_all()
    db_session.rollback()
    db_order = db_session.get(Order, order_id)
    assert db_order is not None
    assert db_order.estado == "PENDING"
    assert db_order.origen == "WEB"
    assert db_order.total == expected_total
    assert db_order.idempotency_key == idem_key

    db_items = db_session.scalars(select(OrderItem).where(OrderItem.order_id == order_id)).all()
    assert len(db_items) == 1
    assert db_items[0].nombre_snapshot == "RYVA Clasica"
    assert db_items[0].precio_snapshot == Decimal("125.00")
    assert db_items[0].cantidad == 2

    db_item_mods = db_session.scalars(
        select(OrderItemModifier).where(OrderItemModifier.order_item_id == db_items[0].id)
    ).all()
    assert len(db_item_mods) == 3
    assert sorted(m.precio_snapshot for m in db_item_mods) == [
        Decimal("0.00"),
        Decimal("22.00"),
        Decimal("28.00"),
    ]

    db_payment = db_session.scalar(select(Payment).where(Payment.order_id == order_id))
    assert db_payment is not None
    assert db_payment.metodo == "TRANSFER"
    assert db_payment.estado == "PENDING"
    assert db_payment.monto == expected_total

    db_history = db_session.scalars(
        select(OrderStatusHistory).where(OrderStatusHistory.order_id == order_id)
    ).all()
    assert len(db_history) == 1
    assert db_history[0].estado_anterior is None
    assert db_history[0].estado_nuevo == "PENDING"

    db_outbox = db_session.scalars(
        select(OutboxEvent).where(OutboxEvent.order_id == order_id)
    ).all()
    assert len(db_outbox) == 1
    assert db_outbox[0].evento == "ORDER_CREATED"
    assert db_outbox[0].procesado_en is None
    assert db_outbox[0].payload["total"] == "350.00"


def test_order_server_side_price_integrity_ignores_tampered_client_prices(db_session, apps):
    seed_demo_data(db_session)
    refs = _get_seeded_product_and_modifiers(db_session)

    tampered_payload = {
        "origen": "WEB",
        "payment_method": "CASH",
        "total": "0.01",
        "monto": "0.01",
        "idempotency_key": f"tamper-{uuid.uuid4()}",
        "items": [
            {
                "product_id": str(refs["product"].id),
                "cantidad": 1,
                "precio": "0.01",
                "precio_snapshot": "0.01",
                "modifiers": [
                    {"modifier_id": str(refs["termino_medio"].id), "precio_snapshot": "0.01"},
                    {"modifier_id": str(refs["tocino"].id), "precio_snapshot": "0.01"},
                ],
            }
        ],
    }

    resp = apps["orders"].post("/orders", json=tampered_payload)
    assert resp.status_code == 201
    order_id = uuid.UUID(resp.json()["id"])

    # Real price: 125.00 + 0.00 + 28.00 = 153.00
    expected = Decimal("153.00")
    db_session.expire_all()
    db_session.rollback()
    db_order = db_session.get(Order, order_id)
    db_payment = db_session.scalar(select(Payment).where(Payment.order_id == order_id))
    assert db_order is not None and db_order.total == expected
    assert db_payment is not None and db_payment.monto == expected


def test_order_rejects_modifier_minimo_and_maximo_violations(db_session, apps):
    seed_demo_data(db_session)
    refs = _get_seeded_product_and_modifiers(db_session)

    # 1) Falta grupo obligatorio (Termino de carne minimo=1)
    missing_min = {
        "origen": "WEB",
        "payment_method": "CASH",
        "idempotency_key": f"min-fail-{uuid.uuid4()}",
        "items": [
            {
                "product_id": str(refs["product"].id),
                "cantidad": 1,
                "modifier_ids": [str(refs["tocino"].id)],
            }
        ],
    }
    resp_min = apps["orders"].post("/orders", json=missing_min)
    assert resp_min.status_code == 422

    # 2) Excede maximo=1 en Termino de carne
    exceed_max_1 = {
        "origen": "WEB",
        "payment_method": "CASH",
        "idempotency_key": f"max1-fail-{uuid.uuid4()}",
        "items": [
            {
                "product_id": str(refs["product"].id),
                "cantidad": 1,
                "modifier_ids": [str(refs["termino_medio"].id), str(refs["bien_cocida"].id)],
            }
        ],
    }
    resp_max1 = apps["orders"].post("/orders", json=exceed_max_1)
    assert resp_max1.status_code == 422

    # 3) Excede maximo=3 en Extras de burger (envía 4 extras)
    exceed_max_3 = {
        "origen": "WEB",
        "payment_method": "CASH",
        "idempotency_key": f"max3-fail-{uuid.uuid4()}",
        "items": [
            {
                "product_id": str(refs["product"].id),
                "cantidad": 1,
                "modifier_ids": [
                    str(refs["termino_medio"].id),
                    str(refs["tocino"].id),
                    str(refs["queso"].id),
                    str(refs["carne_extra"].id),
                    str(refs["guacamole"].id),
                ],
            }
        ],
    }
    resp_max3 = apps["orders"].post("/orders", json=exceed_max_3)
    assert resp_max3.status_code == 422

    db_session.expire_all()
    db_session.rollback()
    assert (db_session.scalar(select(func.count(Order.id))) or 0) == 0


def test_order_idempotency_does_not_duplicate_records(db_session, apps):
    seed_demo_data(db_session)
    refs = _get_seeded_product_and_modifiers(db_session)

    idem_key = f"idem-replay-{uuid.uuid4()}"
    payload = {
        "origen": "WEB",
        "payment_method": "LOCAL_CARD",
        "idempotency_key": idem_key,
        "items": [
            {
                "product_id": str(refs["product"].id),
                "cantidad": 1,
                "modifier_ids": [str(refs["termino_medio"].id)],
            }
        ],
    }

    first_resp = apps["orders"].post("/orders", json=payload)
    second_resp = apps["orders"].post("/orders", json=payload)

    assert first_resp.status_code == 201
    assert second_resp.status_code == 200
    assert first_resp.json()["id"] == second_resp.json()["id"]

    db_session.expire_all()
    db_session.rollback()
    assert (db_session.scalar(select(func.count(Order.id))) or 0) == 1
    assert (db_session.scalar(select(func.count(Payment.id))) or 0) == 1
    assert (db_session.scalar(select(func.count(OrderStatusHistory.id))) or 0) == 1
    assert (db_session.scalar(select(func.count(OutboxEvent.id))) or 0) == 1


def test_admin_api_rbac_catalog_payments_and_reports(db_session, apps):
    seed_demo_data(db_session)
    refs = _get_seeded_product_and_modifiers(db_session)

    admin_user, admin_token = _create_user_and_login(
        db_session, apps["identity"], "ADMIN", f"admin.{uuid.uuid4().hex[:6]}@ryva-burgers.com"
    )
    _, cashier_token = _create_user_and_login(
        db_session, apps["identity"], "CASHIER", f"cashier.{uuid.uuid4().hex[:6]}@ryva-burgers.com"
    )
    _, kitchen_token = _create_user_and_login(
        db_session, apps["identity"], "KITCHEN", f"kitchen.{uuid.uuid4().hex[:6]}@ryva-burgers.com"
    )

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    cashier_headers = {"Authorization": f"Bearer {cashier_token}"}
    kitchen_headers = {"Authorization": f"Bearer {kitchen_token}"}

    # 1) Sin token -> 401
    assert apps["admin"].get("/categories").status_code == 401
    assert apps["admin"].get("/reports/summary").status_code == 401

    # 2) CASHIER y KITCHEN -> 403
    assert apps["admin"].get("/reports/summary", headers=cashier_headers).status_code == 403
    assert apps["admin"].get("/reports/summary", headers=kitchen_headers).status_code == 403
    assert (
        apps["admin"]
        .post("/categories", json={"nombre": "Postres", "orden": 9}, headers=cashier_headers)
        .status_code
        == 403
    )

    # 3) ADMIN crea categoría, producto, grupo, modificador, asociación y usuario
    cat_resp = apps["admin"].post(
        "/categories",
        json={"nombre": "Especiales", "orden": 4, "activo": True},
        headers=admin_headers,
    )
    assert cat_resp.status_code == 201
    cat_id = cat_resp.json()["id"]

    prod_resp = apps["admin"].post(
        "/products",
        json={"category_id": cat_id, "nombre": "RYVA Trufa", "precio": "199.00", "disponible": True},
        headers=admin_headers,
    )
    assert prod_resp.status_code == 201
    prod_id = prod_resp.json()["id"]

    grp_resp = apps["admin"].post(
        "/modifier-groups",
        json={"nombre": "Salsas gourmet", "minimo": 0, "maximo": 1},
        headers=admin_headers,
    )
    assert grp_resp.status_code == 201
    grp_id = grp_resp.json()["id"]

    mod_resp = apps["admin"].post(
        "/modifiers",
        json={"group_id": grp_id, "nombre": "Alioli de trufa", "precio_extra": "30.00"},
        headers=admin_headers,
    )
    assert mod_resp.status_code == 201

    attach_resp = apps["admin"].post(
        f"/products/{prod_id}/modifier-groups",
        json={"group_ids": [grp_id]},
        headers=admin_headers,
    )
    assert attach_resp.status_code == 200

    roles_resp = apps["admin"].get("/roles", headers=admin_headers)
    assert roles_resp.status_code == 200
    cashier_role_id = next(r["id"] for r in roles_resp.json() if r["nombre"] == "CASHIER")

    new_user_resp = apps["admin"].post(
        "/users",
        json={
            "role_id": cashier_role_id,
            "nombre": "Nuevo Cajero",
            "correo": f"nuevo.cajero.{uuid.uuid4().hex[:6]}@ryva-burgers.com",
            "password": secrets.token_urlsafe(16),
        },
        headers=admin_headers,
    )
    assert new_user_resp.status_code == 201
    assert new_user_resp.json()["must_change_password"] is True

    # 4) Crear 2 pedidos y confirmar/rechazar pagos desde Admin API
    order_ok = apps["orders"].post(
        "/orders",
        json={
            "origen": "WEB",
            "payment_method": "TRANSFER",
            "idempotency_key": f"adm-ok-{uuid.uuid4()}",
            "items": [
                {
                    "product_id": str(refs["product"].id),
                    "cantidad": 1,
                    "modifier_ids": [str(refs["termino_medio"].id)],
                }
            ],
        },
    )
    assert order_ok.status_code == 201
    payment_ok_id = order_ok.json()["payments"][0]["id"]

    order_rej = apps["orders"].post(
        "/orders",
        json={
            "origen": "POS",
            "payment_method": "CASH",
            "idempotency_key": f"adm-rej-{uuid.uuid4()}",
            "items": [
                {
                    "product_id": str(refs["product"].id),
                    "cantidad": 1,
                    "modifier_ids": [str(refs["termino_medio"].id)],
                }
            ],
        },
        headers=cashier_headers,
    )
    assert order_rej.status_code == 201
    payment_rej_id = order_rej.json()["payments"][0]["id"]

    # CASHIER no puede confirmar pagos en Admin API -> 403
    assert (
        apps["admin"]
        .post(f"/payments/{payment_ok_id}/confirm", headers=cashier_headers)
        .status_code
        == 403
    )

    confirm_resp = apps["admin"].post(f"/payments/{payment_ok_id}/confirm", headers=admin_headers)
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["estado"] == "CONFIRMED"
    assert confirm_resp.json()["confirmado_por"] == str(admin_user.id)
    assert confirm_resp.json()["confirmado_en"] is not None

    reject_resp = apps["admin"].post(f"/payments/{payment_rej_id}/reject", headers=admin_headers)
    assert reject_resp.status_code == 200
    assert reject_resp.json()["estado"] == "REJECTED"

    # 5) Reporte operativo
    report_resp = apps["admin"].get("/reports/summary", headers=admin_headers)
    assert report_resp.status_code == 200
    report = report_resp.json()
    assert report["pedidos_por_estado"]["ACCEPTED"] == 1
    assert report["pedidos_por_estado"]["REJECTED"] == 1
    assert report["pedidos_por_origen"]["WEB"] == 1
    assert report["pedidos_por_origen"]["POS"] == 1
    assert Decimal(report["total_confirmado_general"]) == Decimal("125.00")
    assert report["totales_confirmados_por_metodo"][0]["metodo"] == "TRANSFER"
