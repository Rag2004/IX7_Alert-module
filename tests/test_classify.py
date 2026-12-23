"""Classifier: only filled entry/exit, target, SL, and RMS messages."""
from app.classify import (
    classify_execution,
    classify_rejection,
    take_once,
)


def test_filled_entry_is_silent_entry_exit():
    event = classify_execution(
        {"execution_id": "e1", "status": "FILLED", "order_class": "ENTRY", "strategy_id": "SN"}
    )
    assert event["kind"] == "entry_exit"
    assert event["silent"] is True
    assert event["message"] == ""


def test_generic_exit_is_silent_entry_exit():
    event = classify_execution(
        {
            "execution_id": "e2",
            "status": "FILLED",
            "order_class": "EXIT",
            "order_tag": "TimeExit",
            "exit_type": "TimeExit",
        }
    )
    assert event["kind"] == "entry_exit"
    assert event["silent"] is True


def test_leg_target_is_silent_target():
    event = classify_execution(
        {
            "execution_id": "e3",
            "status": "FILLED",
            "order_class": "EXIT",
            "exit_type": "LegTarget",
        }
    )
    assert event["kind"] == "target"
    assert event["silent"] is True


def test_leg_sl_and_stop_loss_are_silent_sl():
    for tag in ("LegSL", "CostSL", "StrategySL", "StopLoss"):
        event = classify_execution(
            {
                "execution_id": f"e-{tag}",
                "status": "FILLED",
                "order_class": "EXIT",
                "order_tag": tag,
            }
        )
        assert event["kind"] == "sl"
        assert event["silent"] is True


def test_rms_rejection_is_a_message():
    event = classify_rejection(
        {"strategy_id": "SN", "security_id": "99", "reason_code": "max_loss"},
        "1-0",
    )
    assert event["kind"] == "rms"
    assert event["silent"] is False
    assert "SN" in event["message"]
    assert "max_loss" in event["message"]
    assert "99" in event["message"]


KOTAK_REJECT = {
    "execution_id": "x1",
    "order_id": "",
    "status": "REJECTED",
    "broker_status": "INSUFFICIENT_MARGIN",
    "rejection_reason": "Margin shortfall",
    "strategy_id": "SN",
    "security_id": "99",
    "side": "SELL",
    "quantity": "75",
    "order_class": "ENTRY",
    "underlying": "NIFTY",
    "expiry": "2026-12-24",
    "strike": "26000.0",
    "option_type": "CE",
}


def test_broker_rejection_is_a_message_with_the_reason():
    event = classify_execution(KOTAK_REJECT)
    assert event["kind"] == "broker_reject"
    assert event["silent"] is False
    assert event["message"] == "SN · ENTRY SELL 75 NIFTY 2026-12-24 26000 CE · Margin shortfall"


def test_refused_price_change_is_a_broker_rejection():
    event = classify_execution(
        {**KOTAK_REJECT, "status": "CANCELLED", "broker_status": "KOTAK_MODIFY_REJECTED", "order_class": "EXIT"}
    )
    assert event["kind"] == "broker_reject"
    assert "price change refused" in event["message"]


def test_orders_the_desk_stopped_emit_nothing():
    for status, broker_status in (
        ("REJECTED", "CANCELLED"),
        ("REJECTED", "ACCOUNT_DISABLED"),
        ("CANCELLED", "KOTAK_ENTRY_CHASE_EXHAUSTED"),
        ("PENDING", "WORKING"),
    ):
        fields = {**KOTAK_REJECT, "status": status, "broker_status": broker_status}
        assert classify_execution(fields) is None


def test_one_rejected_order_published_twice_emits_once():
    seen: set[str] = set()
    first = {**KOTAK_REJECT, "order_id": "K1"}
    again = {**first, "execution_id": "x2"}
    assert take_once(classify_execution(first), seen) is not None
    assert take_once(classify_execution(again), seen) is None


def test_duplicate_execution_id_emits_once():
    seen: set[str] = set()
    fields = {"execution_id": "same", "status": "FILLED", "order_class": "ENTRY"}
    first = take_once(classify_execution(fields), seen)
    second = take_once(classify_execution(fields), seen)
    assert first is not None
    assert second is None
