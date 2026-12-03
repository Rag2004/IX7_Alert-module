"""Position and PnL mismatch alerts from a backend broker snapshot."""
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


def _row_label(row: dict[str, Any]) -> str:
    symbol = str(row.get("symbol") or row.get("contract_label") or row.get("security_id") or "").strip()
    delta = row.get("delta")
    if symbol and delta is not None:
        return f"{symbol} delta {delta}"
    if symbol:
        return symbol
    if delta is not None:
        return f"delta {delta}"
    return "qty"


def position_fingerprint(snapshot: dict[str, Any]) -> str:
    parts: list[str] = []
    for row in snapshot.get("qty_mismatches") or []:
        if isinstance(row, dict):
            parts.append(f"ext:{row.get('security_id')}:{row.get('delta')}")
    for row in snapshot.get("internal_qty_mismatches") or []:
        if isinstance(row, dict):
            parts.append(f"int:{row.get('strategy_id')}:{row.get('security_id')}:{row.get('delta')}")
    broker = snapshot.get("broker") or ""
    return f"{broker}|qty|" + "|".join(sorted(parts))


def pnl_fingerprint(snapshot: dict[str, Any], delta: float) -> str:
    broker = snapshot.get("broker") or ""
    return f"{broker}|pnl:{round(delta, 2)}"


def _event(
    *,
    event_id: str,
    kind: str,
    title: str,
    message: str,
    meta: dict[str, Any],
) -> dict[str, Any]:
    return {
        "id": event_id,
        "ts": datetime.now(timezone.utc).isoformat(),
        "kind": kind,
        "silent": False,
        "title": title,
        "message": message,
        "strategy_id": "",
        "security_id": "",
        "meta": meta,
    }


def alerts_from_snapshot(snapshot: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Position on any qty delta. PnL on the smaller of ₹1000 and 10% of |broker total|."""
    if not isinstance(snapshot, dict):
        return []
    events: list[dict[str, Any]] = []
    qty_rows = [row for row in (snapshot.get("qty_mismatches") or []) if isinstance(row, dict)]
    internal_rows = [row for row in (snapshot.get("internal_qty_mismatches") or []) if isinstance(row, dict)]
    if qty_rows or internal_rows:
        labels = [_row_label(row) for row in (qty_rows + internal_rows)[:5]]
        events.append(
            _event(
                event_id=f"pos:{position_fingerprint(snapshot)}",
                kind=KIND_POSITION,
                title="Position mismatch",
                message="Qty mismatch · " + " · ".join(labels),
                meta={"count": len(qty_rows) + len(internal_rows)},
            )
        )

    desk = _num((snapshot.get("desk_pnl") or {}).get("total"))
    broker_pnl = snapshot.get("broker_pnl")
    if isinstance(broker_pnl, dict) and "total" in broker_pnl:
        broker = _num(broker_pnl.get("total"))
        mismatch, threshold = pnl_is_mismatch(desk, broker)
        if mismatch:
            delta = round(desk - broker, 2)
            events.append(
                _event(
                    event_id=f"pnl:{pnl_fingerprint(snapshot, delta)}",
                    kind=KIND_PNL,
                    title="PnL mismatch",
                    message=(
                        f"PnL mismatch · desk {desk:.2f} · broker {broker:.2f} · "
                        f"delta {delta:.2f} · threshold {threshold:.2f}"
                    ),
                    meta={"desk_total": desk, "broker_total": broker, "delta": delta, "threshold": threshold},
                )
            )
    return events


class FingerprintGate:
    """Drop a repeated fingerprint until the window expires."""

    def __init__(self, window_sec: float) -> None:
        self.window_sec = window_sec
        self._seen: dict[str, float] = {}

    def allow(self, fingerprint: str, now: float) -> bool:
        previous = self._seen.get(fingerprint)
        if previous is not None and (now - previous) < self.window_sec:
            return False
        self._seen[fingerprint] = now
        return True
