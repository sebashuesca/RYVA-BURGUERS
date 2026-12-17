"""Guardas de arquitectura: main.py de cada servicio refactorizado solo cablea la app (NO MONOLITO)."""

from pathlib import Path
import re

import pytest

SERVICES_DIR = Path(__file__).resolve().parents[2] / "services"
ROUTE_DECORATOR = re.compile(r"@(app|router)\.(get|post|put|patch|delete)\(")
SQL_HINT = re.compile(r"\bselect\(|db\.(add|commit|scalar|scalars|execute)\(")


@pytest.mark.parametrize(
    "service, routers",
    [
        ("orders", ["public_orders.py", "staff_orders.py"]),
        ("notification-worker", ["telegram_webhook.py"]),
        ("admin-api", ["catalog.py", "modifiers.py", "users.py", "orders_payments.py", "reports.py"]),
    ],
)
def test_main_only_wires_routers(service, routers):
    app_dir = SERVICES_DIR / service / "app"
    main_src = (app_dir / "main.py").read_text(encoding="utf-8")

    assert not ROUTE_DECORATOR.search(main_src), f"{service}/app/main.py define rutas"
    assert not SQL_HINT.search(main_src), f"{service}/app/main.py accede a la BD"
    assert len(main_src.splitlines()) <= 40
    for router_file in routers:
        router_src = (app_dir / "routers" / router_file).read_text(encoding="utf-8")
        assert not SQL_HINT.search(router_src), f"{router_file} mezcla SQL con HTTP"
