"""Día 3: RBAC de Admin API, catálogo, pagos y reportes."""

from decimal import Decimal
import secrets
import uuid

from backend.scripts.seed_demo import seed_demo_data
from tests.support.day3_helpers import create_user_with_email_and_login, get_seeded_product_and_modifiers

def test_admin_api_rbac_catalog_payments_and_reports(db_session, apps):
    seed_demo_data(db_session)
    refs = get_seeded_product_and_modifiers(db_session)

    admin_user, admin_token = create_user_with_email_and_login(
        db_session, apps["identity"], "ADMIN", f"admin.{uuid.uuid4().hex[:6]}@ryva-burgers.com"
    )
    _, cashier_token = create_user_with_email_and_login(
        db_session, apps["identity"], "CASHIER", f"cashier.{uuid.uuid4().hex[:6]}@ryva-burgers.com"
    )
    _, kitchen_token = create_user_with_email_and_login(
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
