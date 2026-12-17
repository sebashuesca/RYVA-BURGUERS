"""Día 7, Tarea 3: política pura de visibilidad de pedidos (sin BD)."""

import hashlib
import uuid

import pytest

from _common.domain.errors import AccessDenied, AuthenticationRequired
from _common.domain.order_access import can_view_order, ensure_pos_origin_is_staff, hash_tracking_token

OWNER = uuid.uuid4()
STRANGER = uuid.uuid4()
TOKEN = "token-de-seguimiento-" + uuid.uuid4().hex
TOKEN_HASH = hashlib.sha256(TOKEN.encode()).hexdigest()


def _can_view(**overrides) -> bool:
    args = {
        "order_user_id": OWNER,
        "tracking_token_hash": TOKEN_HASH,
        "viewer_id": None,
        "viewer_role": None,
        "presented_token": None,
    }
    args.update(overrides)
    return can_view_order(**args)


def test_hash_is_sha256_hexdigest():
    assert hash_tracking_token(TOKEN) == TOKEN_HASH
    assert len(hash_tracking_token(TOKEN)) == 64


@pytest.mark.parametrize("role", ["ADMIN", "CASHIER", "KITCHEN"])
def test_staff_sees_any_order(role):
    assert _can_view(viewer_id=STRANGER, viewer_role=role) is True


def test_owner_sees_own_order():
    assert _can_view(viewer_id=OWNER, viewer_role="CUSTOMER") is True


def test_correct_token_grants_view():
    assert _can_view(presented_token=TOKEN) is True


def test_wrong_token_is_denied():
    assert _can_view(presented_token=TOKEN + "x") is False


def test_nothing_presented_is_denied():
    assert _can_view() is False


def test_other_customer_is_denied():
    assert _can_view(viewer_id=STRANGER, viewer_role="CUSTOMER") is False


def test_anonymous_order_has_no_owner():
    assert _can_view(order_user_id=None, viewer_id=STRANGER, viewer_role="CUSTOMER") is False


def test_order_without_hash_rejects_any_presented_token():
    assert _can_view(tracking_token_hash=None, presented_token=TOKEN) is False
    assert _can_view(tracking_token_hash=None, presented_token="") is False


def test_web_origin_needs_no_staff():
    ensure_pos_origin_is_staff("WEB", None)
    ensure_pos_origin_is_staff("WEB", "CUSTOMER")


def test_pos_origin_without_viewer_requires_authentication():
    with pytest.raises(AuthenticationRequired) as exc:
        ensure_pos_origin_is_staff("POS", None)
    assert exc.value.message == "Autenticación requerida para pedidos POS"
    assert exc.value.code == "authentication_required"


@pytest.mark.parametrize("role", ["KITCHEN", "CUSTOMER"])
def test_pos_origin_with_non_staff_role_is_denied(role):
    with pytest.raises(AccessDenied) as exc:
        ensure_pos_origin_is_staff("POS", role)
    assert exc.value.message == "Rol insuficiente para registrar pedidos POS"
    assert exc.value.code == "forbidden"


@pytest.mark.parametrize("role", ["ADMIN", "CASHIER"])
def test_pos_origin_with_staff_role_passes(role):
    ensure_pos_origin_is_staff("POS", role)
