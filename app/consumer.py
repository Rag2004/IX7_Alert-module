"""Read execution and rejection streams without taking another service's messages."""
from __future__ import annotations

import logging
import time

import redis as redis_lib

from app.classify import classify_execution, classify_rejection, take_once
from app.config import settings
from app.hub import hub

logger = logging.getLogger(__name__)


def _redis() -> redis_lib.Redis:
    return redis_lib.Redis.from_url(settings.REDIS_URL, decode_responses=True)


def ensure_groups(client: redis_lib.Redis) -> None:
    for stream in (settings.STREAM_EXECUTIONS, settings.STREAM_REJECTIONS):
        try:
            client.xgroup_create(stream, settings.CONSUMER_GROUP, id="$", mkstream=True)
            logger.info("Created consumer group %s on %s", settings.CONSUMER_GROUP, stream)
        except redis_lib.exceptions.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise
            logger.info("Consumer group %s already exists on %s", settings.CONSUMER_GROUP, stream)


def handle_message(stream: str, msg_id: str, fields: dict, seen: set[str]) -> dict | None:
    if stream == settings.STREAM_REJECTIONS:
        event = classify_rejection(fields, str(msg_id))
    else:
        event = classify_execution(fields)
    return take_once(event, seen)


def consumer_loop(stop: object | None = None) -> None:
    seen: set[str] = set()
    while True:
        if stop is not None and getattr(stop, "is_set", lambda: False)():
            return
        try:
            client = _redis()
            ensure_groups(client)
            while True:
                if stop is not None and getattr(stop, "is_set", lambda: False)():
                    return
                batches = client.xreadgroup(
                    groupname=settings.CONSUMER_GROUP,
                    consumername=settings.CONSUMER_NAME,
                    streams={
                        settings.STREAM_EXECUTIONS: ">",
                        settings.STREAM_REJECTIONS: ">",
                    },
                    count=20,
                    block=1000,
                )
                if not batches:
                    continue
                for stream_name, messages in batches:
                    for msg_id, fields in messages:
                        try:
                            event = handle_message(str(stream_name), str(msg_id), fields or {}, seen)
                            if event is not None:
                                hub.publish(event)
                        except Exception:
                            logger.exception("alert classify failed id=%s", msg_id)
                        client.xack(stream_name, settings.CONSUMER_GROUP, msg_id)
        except redis_lib.exceptions.ConnectionError:
            logger.error("Redis connection lost. Reconnecting in 5s")
            time.sleep(5)
        except Exception:
            logger.exception("Alert consumer error")
            time.sleep(1)
