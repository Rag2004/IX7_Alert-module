"""Poll the desk backend snapshot and publish mismatch alerts."""
from __future__ import annotations

import logging
import time

import httpx

from app.config import settings
from app.hub import hub
from app.mismatch import FingerprintGate, alerts_from_snapshot

logger = logging.getLogger(__name__)


def fetch_snapshot() -> dict | None:
    base = settings.BACKEND_URL.rstrip("/")
    url = f"{base}/api/reconciliation/broker-snapshot"
    params = {"broker": settings.BROKER_ID} if settings.BROKER_ID else None
    with httpx.Client(timeout=20.0) as client:
        response = client.get(url, params=params)
        response.raise_for_status()
        body = response.json()
    return body if isinstance(body, dict) else None


def due_alerts(snapshot: dict | None, gate: FingerprintGate, now: float) -> list[dict]:
    ready: list[dict] = []
    for event in alerts_from_snapshot(snapshot):
        if gate.allow(str(event["id"]), now):
            ready.append(event)
    return ready


def mismatch_loop() -> None:
    gate = FingerprintGate(settings.MISMATCH_DEDUPE_SEC)
    interval = max(5.0, float(settings.MISMATCH_POLL_SEC))
    while True:
        try:
            ready = due_alerts(fetch_snapshot(), gate, time.time())
            for event in ready:
                hub.publish(event)
        except Exception:
            logger.exception("mismatch poll failed")
        time.sleep(interval)
