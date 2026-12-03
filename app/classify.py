"""Map execution and RMS rejection fields onto the closed alert set."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

TARGET_TAGS = frozenset({"LegTarget", "Target"})
SL_TAGS = frozenset({"LegSL", "MateSL", "PerLegSL", "TrailStop", "StopLoss", "PortfolioSL"})

KIND_ENTRY_EXIT = "entry_exit"
KIND_TARGET = "target"
KIND_SL = "sl"
KIND_RMS = "rms"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(fields: dict[str, Any], key: str) -> str:
    return str(fields.get(key) or "").strip()


def _tag(fields: dict[str, Any]) -> str:
    return _text(fields, "exit_type") or _text(fields, "order_tag")


def classify_execution(fields: dict[str, Any]) -> dict[str, Any] | None:
    """Filled orders only. Rejected, cancelled, and pending executions emit nothing."""
    if _text(fields, "status").upper() != "FILLED":
        return None
    execution_id = _text(fields, "execution_id")
    if not execution_id:
        return None
    order_class = _text(fields, "order_class").upper() or "ENTRY"
    tag = _tag(fields)
    if order_class != "ENTRY" and tag in TARGET_TAGS:
        kind = KIND_TARGET
    elif order_class != "ENTRY" and tag in SL_TAGS:
        kind = KIND_SL
    else:
        kind = KIND_ENTRY_EXIT
    return {
        "id": execution_id,
        "ts": _now(),
        "kind": kind,
        "silent": True,
        "title": "",
        "message": "",
        "strategy_id": _text(fields, "strategy_id"),
        "security_id": _text(fields, "security_id"),
        "meta": {"order_class": order_class, "tag": tag},
    }


def classify_rejection(fields: dict[str, Any], msg_id: str) -> dict[str, Any]:
    strategy_id = _text(fields, "strategy_id")
    security_id = _text(fields, "security_id")
    reason = _text(fields, "reason_code") or "rejected"
    message = " · ".join(part for part in (strategy_id or "—", reason, security_id) if part)
    return {
        "id": f"rms:{msg_id}",
        "ts": _now(),
        "kind": KIND_RMS,
        "silent": False,
        "title": "RMS rejection",
        "message": message,
        "strategy_id": strategy_id,
        "security_id": security_id,
        "meta": {"reason_code": reason},
    }


def take_once(event: dict[str, Any] | None, seen: set[str]) -> dict[str, Any] | None:
    """Emit each execution or rejection id once."""
    if event is None:
        return None
    event_id = str(event.get("id") or "")
    if not event_id or event_id in seen:
        return None
    seen.add(event_id)
    return event
