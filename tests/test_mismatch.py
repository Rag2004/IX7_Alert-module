"""PnL gate uses the smaller of ₹1000 and 10%. Positions come from the recon rows."""
from datetime import datetime, timezone

import httpx
import pytest

from app import poller
from app.config import settings
from app.hub import AlertHub
from app.mismatch import pnl_is_mismatch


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


T0 = datetime(2026, 12, 17, 5, 0, tzinfo=timezone.utc).timestamp()


def _row(now, broker_qty=0):
    return {
        "fingerprint": f"SN|kotak_sandbox|NIFTY-24Dec2026-26000-CE|place_broker|-75|-75|{broker_qty}|MIS",
        "strategy_id": "SN",
        "instrument": "NIFTY-24Dec2026-26000-CE",
        "security_id": "99",
        "strategy_qty": -75,
        "infra_qty": -75,
        "broker_qty": broker_qty,
        "updated_at": datetime.fromtimestamp(now, timezone.utc).isoformat(),
    }


@pytest.fixture
def desk(monkeypatch):
    """Drive one check at a time against a scripted backend."""

    class Desk:
        def __init__(self):
            self.hub = AlertHub()
            self.positions = poller.new_tracker()
            self.pnl = poller.new_tracker()

        def check(self, rows, now):
            monkeypatch.setattr(poller, "fetch_recon_rows", lambda: rows)
            poller.check_positions(self.positions, now)
            return self.hub.recent_messages()

        def check_pnl(self, desk_total, broker_total, now):
            broker = None if broker_total is None else {"total": broker_total}
            snapshot = {"broker": "kotak_sandbox", "desk_pnl": {"total": desk_total}, "broker_pnl": broker}
            monkeypatch.setattr(poller, "fetch_snapshot", lambda: snapshot)
            poller.check_pnl(self.pnl, now)
            return self.hub.recent_messages()

    built = Desk()
    monkeypatch.setattr(poller, "hub", built.hub)
    return built


def test_mismatch_alerts_on_the_second_check(desk):
    assert desk.check([_row(T0)], T0) == []
    shown = desk.check([_row(T0 + 15)], T0 + 15)
    assert [item["kind"] for item in shown] == ["position_mismatch"]
    assert shown[0]["message"] == "SN · NIFTY-24Dec2026-26000-CE · strategy -75, desk -75, broker 0"


def test_order_still_filling_does_not_alert(desk):
    assert desk.check([_row(T0, broker_qty=0)], T0) == []
    assert desk.check([_row(T0 + 15, broker_qty=-25)], T0 + 15) == []
    assert desk.check([], T0 + 30) == []


def test_mismatch_clears_then_alerts_again_with_a_new_id(desk):
    desk.check([_row(T0)], T0)
    first = desk.check([_row(T0 + 15)], T0 + 15)[0]["id"]
    assert desk.check([], T0 + 30) == []
    desk.check([_row(T0 + 45)], T0 + 45)
    shown = desk.check([_row(T0 + 60)], T0 + 60)
    assert len(shown) == 1
    assert shown[0]["id"] != first


def test_open_mismatch_repeats_after_thirty_minutes(desk):
    desk.check([_row(T0)], T0)
    first = desk.check([_row(T0 + 15)], T0 + 15)[0]["id"]
    assert desk.check([_row(T0 + 900)], T0 + 900)[0]["id"] == first
    later = T0 + 15 + 1800
    shown = desk.check([_row(later)], later)
    assert len(shown) == 1
    assert shown[0]["id"] != first


def test_row_left_open_after_the_broker_logout_is_not_repeated(desk):
    for step in range(5):
        assert desk.check([_row(T0)], T0 + 3600 * (step + 1)) == []

    desk.check([_row(T0)], T0)
    first = desk.check([_row(T0 + 15)], T0 + 15)
    assert desk.check([_row(T0 + 15)], T0 + 7200) == first


def test_moving_pnl_gap_is_one_alert_until_it_closes(desk):
    assert desk.check_pnl(0, 20000, T0) == []
    first = desk.check_pnl(0, 20001.5, T0 + 60)
    assert [item["kind"] for item in first] == ["pnl_mismatch"]
    assert "threshold 1000.00" in first[0]["message"]
    assert desk.check_pnl(0, 20344.1, T0 + 120) == first
    assert desk.check_pnl(0, None, T0 + 180) == first
    assert desk.check_pnl(20000, 20100, T0 + 240) == []


def test_backend_calls_carry_the_internal_key(monkeypatch):
    seen = []

    def reply(request):
        seen.append(request.headers.get("x-internal-key"))
        return httpx.Response(200, json={"alerts": [{"fingerprint": "a"}]})

    real = httpx.Client
    monkeypatch.setattr(poller.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(reply), **kw))
    monkeypatch.setattr(settings, "INTERNAL_API_KEY", "desk-key")
    assert poller.fetch_recon_rows() == [{"fingerprint": "a"}]
    assert seen == ["desk-key"]
