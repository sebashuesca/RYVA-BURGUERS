"""
Tarea 2 (Día 5): caracterización de Admin API ANTES del split por capas.
Fija status y `detail` exactos para que el refactor no cambie el contrato HTTP.
"""

import uuid

import pytest

from tests.support.factories import auth_header, create_user_and_login, create_web_order


@pytest.fixture()
def admin(db_session, apps, seeded):
    _, token = create_user_and_login(db_session, apps["identity"], "ADMIN")
    client = apps["admin"]
    headers = auth_header(token)

    class _Admin:
        def get(self, path, **kw):
            return client.get(path, headers=headers, **kw)

        def post(self, path, json=None):
            return client.post(path, json=json, headers=headers)

        def patch(self, path, json):
            return client.patch(path, json=json, headers=headers)

        def delete(self, path):
            return client.delete(path, headers=headers)

    return _Admin()


def _err(resp, status: int, detail: str) -> None:
    assert resp.status_code == status, resp.text
    assert resp.json()["detail"] == detail


def test_category_crud_and_errors(admin, seeded):
    created = admin.post("/categories", {"nombre": "  Postres  ", "orden": 9})
    assert created.status_code == 201 and created.json()["nombre"] == "Postres"
    cat_id = created.json()["id"]

    _err(admin.post("/categories", {"nombre": "Postres"}), 409, "Categoría duplicada")
    assert any(c["id"] == cat_id for c in admin.get("/categories").json())

    other = admin.post("/categories", {"nombre": "Bebidas frías"}).json()
    _err(admin.patch(f"/categories/{other['id']}", {"nombre": "Postres"}), 409, "Nombre de categoría duplicado")
    patched = admin.patch(f"/categories/{cat_id}", {"orden": 1, "activo": False})
    assert patched.status_code == 200 and (patched.json()["orden"], patched.json()["activo"]) == (1, False)

    _err(admin.patch(f"/categories/{uuid.uuid4()}", {"orden": 2}), 404, "Categoría no encontrado")
    assert admin.delete(f"/categories/{cat_id}").status_code == 204
    _err(admin.delete(f"/categories/{cat_id}"), 404, "Categoría no encontrado")

    product = seeded[0]
    _err(
        admin.delete(f"/categories/{product.category_id}"),
        409,
        "No se puede eliminar la categoría porque tiene productos asociados",
    )


def test_product_crud_and_errors(admin, apps, seeded):
    product, termino = seeded
    cat_id = str(product.category_id)

    _err(
        admin.post("/products", {"category_id": str(uuid.uuid4()), "nombre": "X", "precio": "10.00"}),
        404,
        "Categoría no encontrado",
    )
    created = admin.post("/products", {"category_id": cat_id, "nombre": " Papas ", "precio": "45.50"})
    assert created.status_code == 201
    body = created.json()
    assert (body["nombre"], body["precio"], body["disponible"]) == ("Papas", "45.50", True)

    patched = admin.patch(f"/products/{body['id']}", {"precio": "50.00", "disponible": False})
    assert (patched.json()["precio"], patched.json()["disponible"]) == ("50.00", False)
    _err(admin.patch(f"/products/{body['id']}", {"category_id": str(uuid.uuid4())}), 404, "Categoría no encontrado")
    _err(admin.patch(f"/products/{uuid.uuid4()}", {"precio": "1.00"}), 404, "Producto no encontrado")
    assert any(p["id"] == body["id"] for p in admin.get("/products").json())

    assert admin.delete(f"/products/{body['id']}").status_code == 204
    create_web_order(apps["orders"], product, termino, "CASH")
    _err(
        admin.delete(f"/products/{product.id}"),
        409,
        "No se puede eliminar el producto porque tiene pedidos asociados",
    )


def test_modifier_groups_modifiers_and_links(admin, apps, seeded):
    product, termino = seeded
    create_web_order(apps["orders"], product, termino, "CASH")  # 'Termino medio' queda referenciado
    _err(
        admin.post("/modifier-groups", {"nombre": "Salsas", "minimo": 3, "maximo": 1}),
        422,
        "maximo debe ser mayor o igual que minimo",
    )
    group = admin.post("/modifier-groups", {"nombre": "Salsas", "minimo": 0, "maximo": 2})
    assert group.status_code == 201
    group_id = group.json()["id"]
    _err(admin.patch(f"/modifier-groups/{group_id}", {"minimo": 5}), 422, "maximo debe ser mayor o igual que minimo")
    assert admin.patch(f"/modifier-groups/{group_id}", {"maximo": 3}).json()["maximo"] == 3
    _err(admin.patch(f"/modifier-groups/{uuid.uuid4()}", {"maximo": 3}), 404, "Grupo de modificadores no encontrado")

    _err(
        admin.post("/modifiers", {"group_id": str(uuid.uuid4()), "nombre": "BBQ", "precio_extra": "5.00"}),
        404,
        "Grupo de modificadores no encontrado",
    )
    modifier = admin.post("/modifiers", {"group_id": group_id, "nombre": " BBQ ", "precio_extra": "5.00"})
    assert modifier.status_code == 201 and modifier.json()["nombre"] == "BBQ"
    mod_id = modifier.json()["id"]
    assert admin.patch(f"/modifiers/{mod_id}", {"precio_extra": "7.00"}).json()["precio_extra"] == "7.00"
    _err(admin.patch(f"/modifiers/{uuid.uuid4()}", {"precio_extra": "1.00"}), 404, "Modificador no encontrado")
    assert any(m["id"] == mod_id for m in admin.get("/modifiers").json())
    assert any(g["id"] == group_id for g in admin.get("/modifier-groups").json())

    synced = admin.post(f"/products/{product.id}/modifier-groups", {"group_ids": [group_id, group_id]})
    assert synced.status_code == 200 and synced.json() == {"group_ids": [group_id]}
    _err(
        admin.post(f"/products/{product.id}/modifier-groups", {"group_ids": [str(uuid.uuid4())]}),
        404,
        "Grupo de modificadores no encontrado",
    )
    assert admin.delete(f"/products/{product.id}/modifier-groups/{group_id}").status_code == 204
    _err(admin.delete(f"/products/{product.id}/modifier-groups/{group_id}"), 404, "Asociación no encontrada")

    assert admin.delete(f"/modifiers/{mod_id}").status_code == 204
    assert admin.delete(f"/modifier-groups/{group_id}").status_code == 204

    _err(
        admin.delete(f"/modifiers/{termino.id}"),
        409,
        "No se puede eliminar el modificador porque está referenciado en pedidos",
    )


def test_users_create_update_and_errors(admin):
    roles = {r["nombre"]: r["id"] for r in admin.get("/roles").json()}
    payload = {"role_id": roles["CASHIER"], "nombre": " Caja Dos ", "correo": "CAJA.DOS@ryva-burgers.com", "password": "Temporal-12345"}
    created = admin.post("/users", payload)
    assert created.status_code == 201
    body = created.json()
    assert (body["nombre"], body["correo"], body["role_nombre"], body["must_change_password"]) == (
        "Caja Dos",
        "caja.dos@ryva-burgers.com",
        "CASHIER",
        True,
    )
    assert "password" not in body and "password_hash" not in body

    _err(admin.post("/users", payload), 409, "Correo ya registrado")
    _err(admin.post("/users", {**payload, "correo": "otro@ryva-burgers.com", "role_id": str(uuid.uuid4())}), 404, "Rol no encontrado")

    patched = admin.patch(f"/users/{body['id']}", {"role_id": roles["KITCHEN"], "activo": False})
    assert patched.status_code == 200
    assert (patched.json()["role_nombre"], patched.json()["activo"]) == ("KITCHEN", False)
    _err(admin.patch(f"/users/{body['id']}", {"role_id": str(uuid.uuid4())}), 404, "Rol no encontrado")
    _err(admin.patch(f"/users/{uuid.uuid4()}", {"activo": True}), 404, "Usuario no encontrado")
    assert any(u["id"] == body["id"] for u in admin.get("/users").json())


def test_orders_listing_filters(admin, apps, seeded):
    product, termino = seeded
    web = create_web_order(apps["orders"], product, termino, "CASH")

    pending_web = admin.get("/orders", params={"estado": "PENDING", "origen": "WEB"}).json()
    assert web["id"] in [o["id"] for o in pending_web]
    assert admin.get("/orders", params={"estado": "DELIVERED"}).json() == []


@pytest.mark.parametrize(
    "method, path",
    [
        ("get", "/categories"),
        ("get", "/products"),
        ("get", "/modifier-groups"),
        ("get", "/modifiers"),
        ("get", "/roles"),
        ("get", "/users"),
        ("get", "/orders"),
        ("get", "/reports/summary"),
        ("post", "/categories"),
    ],
)
def test_every_admin_route_requires_admin_role(db_session, apps, seeded, method, path):
    _, cashier_token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    client = apps["admin"]
    assert getattr(client, method)(path).status_code == 401
    assert getattr(client, method)(path, headers=auth_header(cashier_token)).status_code == 403
