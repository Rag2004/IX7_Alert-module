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
    for tag in ("LegSL", "StopLoss"):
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


def test_rejected_cancelled_and_pending_emit_nothing():
    for status in ("REJECTED", "CANCELLED", "PENDING", "FEED_TIMEOUT"):
        assert classify_execution({"execution_id": "x", "status": status, "order_class": "ENTRY"}) is None


def test_duplicate_execution_id_emits_once():
    seen: set[str] = set()
    fields = {"execution_id": "same", "status": "FILLED", "order_class": "ENTRY"}
    first = take_once(classify_execution(fields), seen)
    second = take_once(classify_execution(fields), seen)
    assert first is not None
    assert second is None
