"""Alert service. Sounds and the four message kinds only."""
from __future__ import annotations

import asyncio
import logging
import threading

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from app.config import SOUNDS_DIR, settings
from app.consumer import consumer_loop
from app.hub import hub
from app.poller import pnl_loop, position_loop

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)-8s %(name)s %(message)s",
)
# One line per poll would bury the messages that matter.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

app = FastAPI(title="Alert Service", version="0.1.0")

if SOUNDS_DIR.is_dir():
    app.mount("/sounds", StaticFiles(directory=str(SOUNDS_DIR)), name="sounds")


@app.get("/health")
def health():
    return {"status": "ok", "service": "alert"}


@app.get("/api/alerts/recent")
def recent():
    return {"alerts": hub.recent_messages()}


@app.websocket("/ws/alerts")
async def ws_alerts(websocket: WebSocket):
    await websocket.accept()
    await hub.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        hub.disconnect(websocket)


@app.on_event("startup")
def startup():
    hub.bind(asyncio.get_event_loop())
    threading.Thread(target=consumer_loop, name="alert-consumer", daemon=True).start()
    threading.Thread(target=position_loop, name="alert-position", daemon=True).start()
    threading.Thread(target=pnl_loop, name="alert-pnl", daemon=True).start()
    logger.info("alert_service listening on %s", settings.ALERT_SERVICE_PORT)


def main():
    uvicorn.run(app, host="0.0.0.0", port=settings.ALERT_SERVICE_PORT)


if __name__ == "__main__":
    main()
