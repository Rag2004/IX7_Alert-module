"""PnL gate uses the smaller of ₹1000 and 10%. Qty delta is its own alert."""
from app.mismatch import FingerprintGate, alerts_from_snapshot, pnl_is_mismatch


def test_pnl_above_smaller_threshold_alerts():
    # 10% of 20000 is 2000, so ₹1000 comes first. Delta 2000 is past that.
    mismatch, threshold = pnl_is_mismatch(18000, 20000)
    assert threshold == 1000
    assert mismatch is True


def test_pnl_at_or_under_the_smaller_band_does_not_alert():
    # 10% of 5000 is 500, which comes first. Delta 400 stays inside that band.
    mismatch, threshold = pnl_is_mismatch(4600, 5000)
    assert threshold == 500
    assert mismatch is False

    # 10% of 20000 is 2000, so ₹1000 comes first. Delta 800 stays inside it.
    mismatch, threshold = pnl_is_mismatch(19200, 20000)
    assert threshold == 1000
    assert mismatch is False


def test_qty_delta_emits_position_mismatch_when_pnl_is_inside_band():
    events = alerts_from_snapshot(
        {
            "broker": "kotak_sandbox",
            "qty_mismatches": [{"security_id": "100", "symbol": "NIFTY", "delta": 2}],
            "internal_qty_mismatches": [],
            "desk_pnl": {"total": 1000},
            "broker_pnl": {"total": 1000},
        }
    )
    kinds = [event["kind"] for event in events]
    assert kinds == ["position_mismatch"]
    assert "NIFTY" in events[0]["message"]
    assert events[0]["silent"] is False


def test_pnl_delta_above_band_emits_pnl_mismatch():
    events = alerts_from_snapshot(
        {
            "broker": "kotak_sandbox",
            "qty_mismatches": [],
            "internal_qty_mismatches": [],
            "desk_pnl": {"total": 0},
            "broker_pnl": {"total": 20000},
        }
    )
    assert [event["kind"] for event in events] == ["pnl_mismatch"]
    assert "threshold 1000.00" in events[0]["message"]


def test_qty_delta_without_broker_pnl_does_not_invent_a_pnl_alert():
    events = alerts_from_snapshot(
        {
            "desk_pnl": {"total": 25000},
            "qty_mismatches": [{"security_id": "1", "symbol": "NIFTY", "delta": 1}],
            "internal_qty_mismatches": [],
        }
    )
    assert [event["kind"] for event in events] == ["position_mismatch"]


def test_fingerprint_gate_holds_for_the_window():
    gate = FingerprintGate(1800)
    assert gate.allow("pos:1", 0) is True
    assert gate.allow("pos:1", 10) is False
    assert gate.allow("pos:1", 1800) is True
