"""Poll the desk backend and publish mismatch alerts."""
from __future__ import annotations

import logging
import time

import httpx

from app.config import settings
from app.hub import hub
from app.mismatch import OpenProblems, has_broker_pnl, pnl_event, position_event, row_is_current

logger = logging.getLogger(__name__)


def _get(path: str, params: dict | None = None) -> dict:
    headers = {}
    key = (settings.INTERNAL_API_KEY or "").strip()
    if key:
        headers["X-Internal-Key"] = key
    with httpx.Client(timeout=20.0) as client:
        response = client.get(f"{settings.BACKEND_URL.rstrip('/')}{path}", params=params, headers=headers)
        response.raise_for_status()
        body = response.json()
    return body if isinstance(body, dict) else {}


def fetch_snapshot() -> dict:
    params = {"broker": settings.BROKER_ID} if settings.BROKER_ID else None
    return _get("/api/reconciliation/broker-snapshot", params)


def fetch_recon_rows() -> list[dict]:
    """Open rows written by the recon service. Rows dismissed on the Broker Recon page are left out."""
    rows = _get("/api/reconciliation/state-alerts")["alerts"]
    return [row for row in rows if isinstance(row, dict)]


def new_tracker() -> OpenProblems:
    return OpenProblems(settings.MISMATCH_CONFIRM_POLLS, settings.MISMATCH_REPEAT_SEC)


def _publish(ready: list[dict], cleared: list[str]) -> None:
    hub.clear(cleared)
    for event in ready:
        hub.publish(event)


def check_positions(tracker: OpenProblems, now: float) -> None:
    events: list[dict] = []
    unknown: set[str] = set()
    for row in fetch_recon_rows():
        event = position_event(row)
        if event is None:
            continue
        if row_is_current(row, now, settings.POSITION_STALE_SEC):
            events.append(event)
        else:
            unknown.add(event["key"])
    _publish(*tracker.update(events, now, unknown=unknown))


def check_pnl(tracker: OpenProblems, now: float) -> None:
    snapshot = fetch_snapshot()
    if not has_broker_pnl(snapshot):
        return
    event = pnl_event(snapshot)
    _publish(*tracker.update([event] if event else [], now))


def _loop(name: str, check, interval: float) -> None:
    tracker = new_tracker()
    while True:
        try:
            check(tracker, time.time())
        except httpx.HTTPError as exc:
            logger.warning("%s check failed: %s", name, exc)
        except Exception:
            logger.exception("%s check failed", name)
        time.sleep(max(5.0, float(interval)))


def position_loop() -> None:
    _loop("position", check_positions, settings.POSITION_POLL_SEC)


def pnl_loop() -> None:
    _loop("pnl", check_pnl, settings.MISMATCH_POLL_SEC)
