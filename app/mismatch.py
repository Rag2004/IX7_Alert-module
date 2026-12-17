"""Position alerts from the recon rows and PnL alerts from the backend broker snapshot."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.config import settings

KIND_POSITION = "position_mismatch"
KIND_PNL = "pnl_mismatch"


def pnl_threshold(broker_total: float, *, pct: float | None = None, absolute: float | None = None) -> float:
    """Smaller of the rupee cap and the percent band. That one fires first."""
    pct_value = settings.PNL_TOLERANCE_PCT if pct is None else pct
    absolute_value = settings.PNL_TOLERANCE_ABSOLUTE if absolute is None else absolute
    return min(float(absolute_value), abs(float(broker_total)) * float(pct_value))


def pnl_is_mismatch(
    desk_total: float,
    broker_total: float,
    *,
    pct: float | None = None,
    absolute: float | None = None,
) -> tuple[bool, float]:
    threshold = pnl_threshold(broker_total, pct=pct, absolute=absolute)
    delta = abs(float(desk_total) - float(broker_total))
    return delta > threshold, threshold


def _num(value: object) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0


def _event(*, key: str, kind: str, title: str, message: str, meta: dict[str, Any]) -> dict[str, Any]:
    """``key`` names the problem. The tracker gives each occurrence its own id."""
    return {
        "key": key,
        "ts": datetime.now(timezone.utc).isoformat(),
        "kind": kind,
        "silent": False,
        "title": title,
        "message": message,
        "strategy_id": str(meta.get("strategy_id") or ""),
        "security_id": str(meta.get("security_id") or ""),
        "meta": meta,
    }


def position_event(row: dict[str, Any]) -> dict[str, Any] | None:
    """One open recon row: strategy, desk and broker quantities for a contract."""
    fingerprint = str(row.get("fingerprint") or "")
    if not fingerprint:
        return None
    contract = str(row.get("instrument") or row.get("security_id") or "").strip()
    strategy_id = str(row.get("strategy_id") or "").strip()
    quantities = (
        f"strategy {row.get('strategy_qty', 0)}, desk {row.get('infra_qty', 0)}, broker {row.get('broker_qty', 0)}"
    )
    return _event(
        key=f"pos:{fingerprint}",
        kind=KIND_POSITION,
        title="Position mismatch",
        message=" · ".join(part for part in (strategy_id, contract, quantities) if part),
        meta={
            "strategy_id": strategy_id,
            "security_id": row.get("security_id"),
            "strategy_qty": row.get("strategy_qty"),
            "infra_qty": row.get("infra_qty"),
            "broker_qty": row.get("broker_qty"),
        },
    )


def row_is_current(row: dict[str, Any], now: float, stale_sec: float) -> bool:
    """False when recon has stopped stamping the row, for example after the broker logout."""
    try:
        stamped = datetime.fromisoformat(str(row.get("updated_at") or "").replace("Z", "+00:00"))
    except ValueError:
        return False
    if stamped.tzinfo is None:
        stamped = stamped.replace(tzinfo=timezone.utc)
    return now - stamped.timestamp() <= stale_sec


def pnl_event(snapshot: dict[str, Any]) -> dict[str, Any] | None:
    """PnL on the smaller of ₹1000 and 10% of |broker total|."""
    desk = _num((snapshot.get("desk_pnl") or {}).get("total"))
    broker = _num((snapshot.get("broker_pnl") or {}).get("total"))
    mismatch, threshold = pnl_is_mismatch(desk, broker)
    if not mismatch:
        return None
    delta = round(desk - broker, 2)
    return _event(
        key=f"pnl:{snapshot.get('broker') or ''}",
        kind=KIND_PNL,
        title="PnL mismatch",
        message=(
            f"PnL mismatch · desk {desk:.2f} · broker {broker:.2f} · "
            f"delta {delta:.2f} · threshold {threshold:.2f}"
        ),
        meta={"desk_total": desk, "broker_total": broker, "delta": delta, "threshold": threshold},
    )


def has_broker_pnl(snapshot: dict[str, Any] | None) -> bool:
    broker = (snapshot or {}).get("broker_pnl")
    return isinstance(broker, dict) and "total" in broker


class OpenProblems:
    """Announce a problem once it is confirmed, repeat while it stays open, and report when it clears."""

    def __init__(self, confirm_polls: int, repeat_sec: float) -> None:
        self.confirm_polls = max(1, int(confirm_polls))
        self.repeat_sec = repeat_sec
        self._open: dict[str, dict[str, Any]] = {}

    def update(
        self, events: list[dict[str, Any]], now: float, *, unknown: set[str] | None = None
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Return (events to publish, ids to clear). ``unknown`` keys keep their state untouched."""
        present = {str(event["key"]): event for event in events}
        ready: list[dict[str, Any]] = []
        cleared: list[str] = []
        for key in [key for key in self._open if key not in present and key not in (unknown or set())]:
            sent_id = self._open.pop(key)["id"]
            if sent_id:
                cleared.append(sent_id)
        for key, event in present.items():
            state = self._open.setdefault(key, {"polls": 0, "id": "", "sent": 0.0})
            state["polls"] += 1
            if state["polls"] < self.confirm_polls:
                continue
            if state["id"]:
                if now - state["sent"] < self.repeat_sec:
                    continue
                cleared.append(state["id"])
            state["id"] = f"{key}@{int(now)}"
            state["sent"] = now
            ready.append({**{name: value for name, value in event.items() if name != "key"}, "id": state["id"]})
        return ready, cleared
