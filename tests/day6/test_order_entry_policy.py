"""Día 6, Tarea 1: regla de entrada a cocina como función pura (tabla de verdad completa)."""

import pytest

from _common.domain.errors import InvalidCommandError
from _common.domain.order_entry import EntryDecision, decide_entry

PENDING_WITH_ALERT = EntryDecision(order_status="PENDING", payment_status="PENDING", alert_admin=True, publish_to_kitchen=False)
STRAIGHT_TO_KITCHEN = EntryDecision(order_status="ACCEPTED", payment_status="CONFIRMED", alert_admin=False, publish_to_kitchen=True)


@pytest.mark.parametrize(
    "direct_pos, payment_method, expected",
    [
        # Web público: nunca directo a cocina, siempre alerta (TRANSFER además exige confirmación ADMIN).
        (False, "CASH", PENDING_WITH_ALERT),
        (False, "LOCAL_CARD", PENDING_WITH_ALERT),
        (False, "TRANSFER", PENDING_WITH_ALERT),
        # /posprivate autenticado: cobro presencial directo a cocina.
        (True, "CASH", STRAIGHT_TO_KITCHEN),
        (True, "LOCAL_CARD", STRAIGHT_TO_KITCHEN),
        # /posprivate con TRANSFER: pendiente hasta confirmación del ADMIN.
        (True, "TRANSFER", PENDING_WITH_ALERT),
    ],
)
def test_entry_truth_table(direct_pos, payment_method, expected):
    assert decide_entry(direct_pos=direct_pos, payment_method=payment_method) == expected


@pytest.mark.parametrize("direct_pos", [False, True])
def test_unknown_payment_method_is_rejected(direct_pos):
    with pytest.raises(InvalidCommandError):
        decide_entry(direct_pos=direct_pos, payment_method="CRYPTO")


def test_no_combination_sends_unconfirmed_payment_to_kitchen():
    for direct_pos in (False, True):
        for method in ("CASH", "LOCAL_CARD", "TRANSFER"):
            decision = decide_entry(direct_pos=direct_pos, payment_method=method)
            if decision.publish_to_kitchen:
                assert decision.order_status == "ACCEPTED" and decision.payment_status == "CONFIRMED"
                assert method != "TRANSFER"
            else:
                assert decision.order_status == "PENDING" and decision.alert_admin
