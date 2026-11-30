"""SSE event builder and per-session pub/sub matching contracts/ui-events.schema.json."""

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timezone
import json
from typing import Any
import uuid


ALLOWED_EVENT_TYPES = {
    "state",
    "transcript_partial",
    "transcript_final",
    "assistant_text",
    "card",
    "confirmation_request",
    "clarification",
    "error",
    "metrics",
}


def build_ui_event(session_id: str, event_type: str, data: dict[str, Any]) -> dict[str, Any]:
    """Create a schema-compliant UI event envelope."""
    if event_type not in ALLOWED_EVENT_TYPES:
        raise ValueError(f"Unsupported event type: {event_type}")
    return {
        "id": f"evt_{uuid.uuid4().hex[:8]}",
        "ts": datetime.now(timezone.utc).astimezone().isoformat(timespec="milliseconds"),
        "session_id": session_id,
        "type": event_type,
        "data": data,
    }


class SessionEventBus:
    """In-memory per-session SSE fan-out queue with 15s keep-alive support."""

    def __init__(self) -> None:
        self._queues: dict[str, list[asyncio.Queue[dict[str, Any]]]] = {}
        self._history: dict[str, list[dict[str, Any]]] = {}

    def create_session(self, session_id: str) -> None:
        self._queues.setdefault(session_id, [])
        self._history.setdefault(session_id, [])

    def remove_session(self, session_id: str) -> None:
        self._queues.pop(session_id, None)
        self._history.pop(session_id, None)

    async def publish(self, session_id: str, event_type: str, data: dict[str, Any]) -> dict[str, Any]:
        event = build_ui_event(session_id, event_type, data)
        history = self._history.setdefault(session_id, [])
        history.append(event)
        for queue in list(self._queues.get(session_id, [])):
            await queue.put(event)
        return event

    async def stream(self, session_id: str) -> AsyncIterator[str]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._queues.setdefault(session_id, []).append(queue)
        try:
            for past in list(self._history.get(session_id, [])):
                yield f"id: {past['id']}\nevent: {past['type']}\ndata: {json.dumps(past, ensure_ascii=False)}\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield (
                        f"id: {event['id']}\n"
                        f"event: {event['type']}\n"
                        f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                    )
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            subscribers = self._queues.get(session_id, [])
            if queue in subscribers:
                subscribers.remove(queue)

