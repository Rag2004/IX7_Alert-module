"""Map execution and RMS rejection fields onto the closed alert set."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

TARGET_TAGS = frozenset({"LegTarget", "Target"})
SL_TAGS = frozenset({"LegSL", "MateSL", "CostSL", "PerLegSL", "TrailStop", "StopLoss", "StrategySL", "PortfolioSL"})

KIND_ENTRY_EXIT = "entry_exit"
KIND_TARGET = "target"
KIND_SL = "sl"
KIND_RMS = "rms"
KIND_BROKER_REJECT = "broker_reject"

# The desk stopped these itself, so the broker did not refuse them.
DESK_STOPPED = frozenset({"CANCELLED", "ACCOUNT_DISABLED"})
# Published as CANCELLED, but the cause is a price change the broker refused.
MODIFY_REJECTED = "KOTAK_MODIFY_REJECTED"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(fields: dict[str, Any], key: str) -> str:
    return str(fields.get(key) or "").strip()


def _tag(fields: dict[str, Any]) -> str:
    return _text(fields, "exit_type") or _text(fields, "order_tag")


def classify_execution(fields: dict[str, Any]) -> dict[str, Any] | None:
    """Fills and broker rejections. Deliberate cancels and pending executions emit nothing."""
    status = _text(fields, "status").upper()
    if status in {"REJECTED", "CANCELLED"}:
        return classify_broker_reject(fields)
    if status != "FILLED":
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


def _contract(fields: dict[str, Any]) -> str:
    strike = _text(fields, "strike")
    if strike.endswith(".0"):
        strike = strike[:-2]
    if not _text(fields, "underlying") or strike in ("", "0"):
        return _text(fields, "security_id")
    parts = (_text(fields, "underlying"), _text(fields, "expiry"), strike, _text(fields, "option_type"))
    return " ".join(part for part in parts if part)


def classify_broker_reject(fields: dict[str, Any]) -> dict[str, Any] | None:
    broker_status = _text(fields, "broker_status").upper()
    if broker_status in DESK_STOPPED:
        return None
    if _text(fields, "status").upper() == "CANCELLED" and broker_status != MODIFY_REJECTED:
        return None
    key = _text(fields, "order_id") or _text(fields, "execution_id")
    if not key:
        return None
    if broker_status == MODIFY_REJECTED:
        reason = "price change refused, order cancelled"
    else:
        reason = _text(fields, "rejection_reason") or broker_status or "rejected"
    strategy_id = _text(fields, "strategy_id")
    order_class = _text(fields, "order_class").upper() or "ENTRY"
    order = " ".join(
        part
        for part in (order_class, _text(fields, "side").upper(), _text(fields, "quantity"), _contract(fields))
        if part
    )
    return {
        "id": f"rej:{key}",
        "ts": _now(),
        "kind": KIND_BROKER_REJECT,
        "silent": False,
        "title": "Broker rejected order",
        "message": f"{strategy_id or '—'} · {order} · {reason}",
        "strategy_id": strategy_id,
        "security_id": _text(fields, "security_id"),
        "meta": {"order_class": order_class, "broker_status": broker_status, "reason": reason},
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
