"""Tarea 1: máquina de estados y guard P0 como dominio puro + mapeo HTTP común."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from _common.domain.errors import (
    InvalidCommandError,
    InvalidTransitionError,
    NotFoundError,
    PaymentStateConflict,
    TransferP0Violation,
)
from _common.domain.order_states import ALLOWED_ORDER_TRANSITIONS, validate_order_transition
from _common.domain.transfer_guard import ensure_transfer_p0_guard
from _common.http_errors import register_domain_error_handlers
from _common.models import Payment


def test_invalid_transitions_raise_domain_error():
    with pytest.raises(InvalidTransitionError):
        validate_order_transition("PENDING", "DELIVERED")
    with pytest.raises(InvalidTransitionError):
        validate_order_transition("REJECTED", "ACCEPTED")
    with pytest.raises(InvalidTransitionError):
        validate_order_transition("ACCEPTED", "REJECTED")


def test_full_kds_path_is_valid():
    for current, target in [
        ("PENDING", "ACCEPTED"),
        ("ACCEPTED", "PREPARING"),
        ("PREPARING", "READY"),
        ("READY", "DELIVERED"),
    ]:
        validate_order_transition(current, target)


def test_terminal_states_have_no_exits():
    for terminal in ("DELIVERED", "REJECTED", "CANCELLED"):
        assert ALLOWED_ORDER_TRANSITIONS[terminal] == frozenset()


def test_domain_layer_does_not_depend_on_fastapi():
    from pathlib import Path

    import _common.domain as domain_pkg

    for source in Path(domain_pkg.__file__).parent.glob("*.py"):
        assert "fastapi" not in source.read_text(encoding="utf-8"), source.name


@pytest.mark.parametrize("estado", ["PENDING", "DECLARED"])
def test_p0_guard_blocks_unconfirmed_transfer(estado):
    with pytest.raises(TransferP0Violation):
        ensure_transfer_p0_guard([Payment(metodo="TRANSFER", estado=estado)])


def test_p0_guard_allows_cash_and_confirmed_transfer():
    ensure_transfer_p0_guard(
        [
            Payment(metodo="CASH", estado="PENDING"),
            Payment(metodo="TRANSFER", estado="CONFIRMED"),
        ]
    )


def test_domain_errors_map_to_http():
    app = FastAPI()
    register_domain_error_handlers(app)
    errors = {
        "nf": NotFoundError("no existe"),
        "p0": TransferP0Violation("p0"),
        "tr": InvalidTransitionError("tr"),
        "pc": PaymentStateConflict("pc"),
        "cmd": InvalidCommandError("cmd"),
    }

    for key, exc in errors.items():

        def _raise(exc=exc):
            raise exc

        app.add_api_route(f"/{key}", _raise, methods=["GET"])

    client = TestClient(app)
    statuses = {key: client.get(f"/{key}").status_code for key in errors}
    assert statuses == {"nf": 404, "p0": 403, "tr": 409, "pc": 409, "cmd": 422}
    assert client.get("/nf").json() == {"detail": "no existe", "code": "not_found"}
    assert client.get("/p0").json()["code"] == "transfer_requires_admin"
