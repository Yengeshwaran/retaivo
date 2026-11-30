"""FastAPI application for services/voice: sessions, SSE stream, and typed fallback."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass, field
import logging
import time
from typing import Any
import uuid

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
import httpx
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketState

from app.agent.intents import Intent
from app.agent.llm_extractor import extract_intent_with_sarvam_llm
from app.agent.router import load_templates, resolve_conversational_followup, route_utterance
from app.agent.speakable import format_paise_inr, rupees_to_speakable
from app.config import SUPPORTED_LANGUAGES, get_settings
from app.events import SessionEventBus
from app.pcm16 import (
    AUDIO_CHANNELS,
    INPUT_FRAME_BYTES,
    INPUT_FRAME_DURATION_MS,
    INPUT_FRAME_SAMPLES,
    INPUT_SAMPLE_RATE_HZ,
    OUTPUT_AUDIO_FORMAT,
    OUTPUT_SAMPLE_RATE_HZ,
    PCM16_PROTOCOL,
    Pcm16FrameSerializer,
    ready_message,
)
from app.pipeline import create_pipecat_worker
from app.tools.api_client import BusinessApiClient

logger = logging.getLogger(__name__)

# Keywords present in Sarvam provider error messages that indicate an
# unrecoverable billing/quota failure. These are matched case-insensitively
# against the ErrorFrame error text so we never accidentally expose raw
# API keys or HTTP headers.
_QUOTA_KEYWORDS = frozenset(
    {
        "quota_exceeded",
        "credits exhausted",
        "payment required",
        "billing",
        "402",
    }
)
_SAFE_QUOTA_MESSAGE = (
    "Live voice is unavailable because the speech provider has no remaining credits. "
    "Typed commands still work."
)
_SAFE_FATAL_MESSAGE = (
    "Live voice stopped because the speech provider rejected the request. "
    "Typed commands still work."
)
_SAFE_RECOVERABLE_MESSAGE = "Voice processing could not complete this request."
_SAFE_BUSY_MESSAGE = "This voice session already has a live connection."


_SHORT_LANG_MAP = {
    "en": "en-IN",
    "hi": "hi-IN",
    "ta": "ta-IN",
    "te": "te-IN",
    "kn": "kn-IN",
}


def _normalize_language(raw: Any, fallback: str) -> str:
    """Resolve Pipecat Language enum or BCP-47/short code into SUPPORTED_LANGUAGES."""
    if raw is None:
        return fallback
    value = getattr(raw, "value", raw)
    code = str(value).strip()
    if code in SUPPORTED_LANGUAGES:
        return code
    short = code.split("-", 1)[0].lower()
    return _SHORT_LANG_MAP.get(short, fallback)


def _is_quota_error(error_text: str) -> bool:
    """Return True when the error text indicates a provider quota/billing block."""
    lowered = error_text.lower()
    return any(keyword in lowered for keyword in _QUOTA_KEYWORDS)


def _error_frame_text(frame: object) -> str:
    """Collect provider error text without assuming a single Pipecat field name."""
    chunks: list[str] = []
    for attr in ("error", "message", "reason"):
        value = getattr(frame, attr, None)
        if value:
            chunks.append(str(value))
    exception = getattr(frame, "exception", None)
    if exception:
        chunks.append(str(exception))
    return " ".join(chunks).strip() or str(frame)


def pipeline_error_payload(error_text: str, *, fatal_flag: bool = False) -> dict[str, Any]:
    """Return a client-safe WebSocket/SSE error payload. Never includes raw provider text."""
    quota = _is_quota_error(error_text)
    if quota:
        return {
            "type": "error",
            "code": "PROVIDER_QUOTA_EXCEEDED",
            "message": _SAFE_QUOTA_MESSAGE,
            "recoverable": False,
        }
    if fatal_flag:
        return {
            "type": "error",
            "code": "VOICE_PROVIDER_FATAL",
            "message": _SAFE_FATAL_MESSAGE,
            "recoverable": False,
        }
    return {
        "type": "error",
        "code": "VOICE_PIPELINE_ERROR",
        "message": _SAFE_RECOVERABLE_MESSAGE,
        "recoverable": True,
    }


@dataclass
class VoiceSessionState:
    session_id: str
    language: str
    shop_id: str = "shop_demo"
    receiving_session_id: str | None = None
    last_reply: str = ""
    last_speakable: str = ""
    quota_exhausted: bool = False  # Set True on fatal provider quota/billing failure
    active_product: dict[str, Any] | None = None
    pending_product_candidates: list[dict[str, Any]] = field(default_factory=list)
    active_customer: dict[str, Any] | None = None
    pending_customer_candidates: list[dict[str, Any]] = field(default_factory=list)
    active_topic: str | None = None  # "product" | "customer" | None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class _ActiveWebsocketConnection:
    """Ownership record for a session's active live WebSocket pipeline."""

    connection_id: str
    closing: bool = False
    closed_event: asyncio.Event = field(default_factory=asyncio.Event)
    shutdown: Callable[[str], Awaitable[None]] | None = None


_SHUTDOWN_GRACE_SECONDS = 2.0


class CreateSessionRequest(BaseModel):
    language: str = Field(default="ta-IN")
    receiving_session_id: str | None = None


class TextCommandRequest(BaseModel):
    text: str = Field(..., min_length=1)
    language: str | None = None


class SwitchLanguageRequest(BaseModel):
    language: str


def create_app(api_client: BusinessApiClient | None = None) -> FastAPI:
    """Create the FastAPI voice orchestration app."""
    settings = get_settings()
    bus = SessionEventBus()
    sessions: dict[str, VoiceSessionState] = {}
    active_websocket_sessions: dict[str, _ActiveWebsocketConnection] = {}
    client = api_client or BusinessApiClient(settings)

    def live_voice_available() -> bool:
        providers = settings.provider_status()
        return (
            not settings.is_demo_mode
            and settings.transport_mode == "websocket"
            and providers["sarvam_stt"]
            and providers["sarvam_tts"]
        )

    app = FastAPI(
        title="RETAIVO Voice Service",
        version="0.1.0",
        description="Pipecat voice orchestration, SSE events, and typed demo fallback.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/voice/health")
    async def voice_health() -> dict[str, Any]:
        providers = settings.provider_status()
        demo_mode = settings.is_demo_mode
        return {
            "status": "ok",
            "demo_mode": demo_mode,
            "transport": "websocket" if live_voice_available() else "none",
            "providers": providers,
        }

    @app.post("/voice/sessions", status_code=201)
    async def create_session(payload: CreateSessionRequest) -> dict[str, Any]:
        language = payload.language if payload.language in SUPPORTED_LANGUAGES else settings.default_language
        session_id = f"vs_{uuid.uuid4().hex[:8]}"
        sessions[session_id] = VoiceSessionState(
            session_id=session_id,
            language=language,
            shop_id=settings.shop_id,
            receiving_session_id=payload.receiving_session_id,
        )
        bus.create_session(session_id)
        await bus.publish(session_id, "state", {"state": "idle", "language": language})

        providers = settings.provider_status()
        demo_mode = settings.is_demo_mode
        transport = "websocket" if live_voice_available() else "none"
        connect = (
            {
                "path": f"/voice/sessions/{session_id}/ws",
                "protocol": PCM16_PROTOCOL,
                "subprotocol": PCM16_PROTOCOL,
                "input": {
                    "encoding": OUTPUT_AUDIO_FORMAT,
                    "sample_rate_hz": INPUT_SAMPLE_RATE_HZ,
                    "channels": AUDIO_CHANNELS,
                    "frame_duration_ms": INPUT_FRAME_DURATION_MS,
                    "frame_samples": INPUT_FRAME_SAMPLES,
                    "frame_bytes": INPUT_FRAME_BYTES,
                },
                "output": {
                    "encoding": OUTPUT_AUDIO_FORMAT,
                    "sample_rate_hz": OUTPUT_SAMPLE_RATE_HZ,
                    "channels": AUDIO_CHANNELS,
                    "framing": "one-websocket-binary-message-per-pipecat-audio-frame",
                },
            }
            if transport == "websocket"
            else None
        )
        return {
            "session_id": session_id,
            "transport": transport,
            "connect": connect,
            "demo_mode": demo_mode,
            "providers": providers,
        }

    @app.get("/voice/sessions/{session_id}/events")
    async def session_events(session_id: str) -> StreamingResponse:
        if session_id not in sessions:
            raise HTTPException(status_code=404, detail="Voice session not found")
        return StreamingResponse(
            bus.stream(session_id),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post("/voice/sessions/{session_id}/language")
    async def switch_language(session_id: str, payload: SwitchLanguageRequest) -> dict[str, Any]:
        session = sessions.get(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Voice session not found")
        if payload.language not in SUPPORTED_LANGUAGES:
            raise HTTPException(status_code=400, detail="Unsupported language")
        session.language = payload.language
        await bus.publish(session_id, "state", {"state": "idle", "language": payload.language})
        return {"session_id": session_id, "language": payload.language}

    def _format_product_reply(
        candidate: dict[str, Any],
        attribute: str,
        templates: dict[str, str],
        language: str,
    ) -> tuple[str, str]:
        """Format verified product metadata into (display_text, speakable_tts_text)."""
        name = str(candidate["name"])
        brand = str(candidate.get("brand") or "").strip()
        pack_size = str(candidate.get("pack_size") or "").strip()
        unit = str(candidate.get("unit") or "").strip()
        mrp_raw = candidate.get("mrp_paise")
        has_mrp = isinstance(mrp_raw, int)

        if attribute == "brand" and brand:
            article = "an" if brand[0].lower() in "aeiou" else "a"
            text = templates["product_brand"].format(name=name, brand=brand, article=article)
            return text, text
        if attribute == "pack_size" and pack_size:
            text = templates["product_pack_size"].format(name=name, pack_size=pack_size, unit=unit or "unit")
            return text, text
        if attribute == "summary" and has_mrp and brand and pack_size:
            display = templates["product_summary"].format(
                name=name,
                brand=brand,
                pack_size=pack_size,
                unit=unit or "unit",
                amount=format_paise_inr(mrp_raw),
            )
            speakable = templates["product_summary"].format(
                name=name,
                brand=brand,
                pack_size=pack_size,
                unit=unit or "unit",
                amount=rupees_to_speakable(mrp_raw, language),
            )
            return display, speakable
        if has_mrp:
            display = templates["product_price"].format(
                name=name,
                amount=format_paise_inr(mrp_raw),
            )
            speakable = templates["product_price"].format(
                name=name,
                amount=rupees_to_speakable(mrp_raw, language),
            )
            return display, speakable
        fallback = templates["product_match"].format(name=name)
        return fallback, fallback

    async def _handle_utterance(
        session: VoiceSessionState,
        text: str,
        language: str,
        utterance_id: str,
        *,
        emit_transcript_final: bool = True,
        publish_idle: bool = True,
        emit_metrics: bool = True,
    ) -> tuple[Intent, str]:
        session.language = language
        templates = load_templates(language)
        started_at = time.perf_counter()
        if emit_transcript_final:
            await bus.publish(
                session.session_id,
                "transcript_final",
                {"text": text, "utterance_id": utterance_id, "detected_language": language},
            )
        await bus.publish(session.session_id, "state", {"state": "thinking", "language": language})

        followup_decision = resolve_conversational_followup(
            text,
            active_product=session.active_product,
            pending_product_candidates=session.pending_product_candidates,
            active_customer=session.active_customer,
            pending_customer_candidates=session.pending_customer_candidates,
            active_topic=session.active_topic,
        )
        decision = followup_decision if followup_decision is not None else route_utterance(text)
        llm_ms = 0
        if decision.intent == Intent.HELP and "unmatched" in decision.slots:
            llm_started_at = time.perf_counter()
            llm_decision = await extract_intent_with_sarvam_llm(text, language, settings)
            if llm_decision is not None:
                decision = llm_decision
                llm_ms = int((time.perf_counter() - llm_started_at) * 1000)

        tool_ms = 0
        speakable_reply = ""
        if decision.intent == Intent.CUSTOMER_BALANCE:
            session.pending_product_candidates = []
            customer_id = str(decision.slots.get("customer_id") or "").strip()
            customer_name = str(decision.slots.get("name") or "").strip()
            if not customer_id and not customer_name:
                reply = templates["customer_not_found"]
                speakable_reply = reply
                await bus.publish(
                    session.session_id,
                    "assistant_text",
                    {"text": reply, "speakable": speakable_reply, "utterance_id": utterance_id},
                )
            else:
                try:
                    tool_started_at = time.perf_counter()
                    if customer_id:
                        status_code, data = await client.get_customer_balance_by_id(customer_id)
                    else:
                        status_code, data = await client.get_customer_balance(customer_name)
                    tool_ms = int((time.perf_counter() - tool_started_at) * 1000)
                    if status_code == 200:
                        reply = templates["customer_balance"].format(
                            name=data["customer"]["name"],
                            amount=rupees_to_speakable(int(data["balance_paise"]), language),
                        )
                        speakable_reply = reply
                        session.active_customer = data["customer"]
                        session.pending_customer_candidates = []
                        session.active_topic = "customer"
                        session.last_reply = reply
                        session.last_speakable = speakable_reply
                        await bus.publish(
                            session.session_id,
                            "assistant_text",
                            {"text": reply, "speakable": speakable_reply, "utterance_id": utterance_id},
                        )
                        await bus.publish(
                            session.session_id,
                            "card",
                            {"card": "customer_balance", "payload": data},
                        )
                    elif status_code == 409:
                        candidates = data.get("error", {}).get("details", {}).get("candidates", [])
                        options = [
                            {
                                "id": candidate["id"],
                                "label": f"{candidate['name']}, {candidate.get('locality', '')}".strip(", "),
                            }
                            for candidate in candidates
                        ]
                        labels = " or ".join(candidate["name"] for candidate in candidates[:2])
                        reply = templates["customer_ambiguous"].format(options=labels)
                        speakable_reply = reply
                        session.pending_customer_candidates = list(candidates)
                        session.active_topic = "customer"
                        session.last_reply = reply
                        session.last_speakable = speakable_reply
                        await bus.publish(
                            session.session_id,
                            "clarification",
                            {"slot": "customer", "options": options},
                        )
                        await bus.publish(
                            session.session_id,
                            "assistant_text",
                            {"text": reply, "speakable": speakable_reply, "utterance_id": utterance_id},
                        )
                    else:
                        reply = templates["customer_not_found"]
                        speakable_reply = reply
                        await bus.publish(
                            session.session_id,
                            "assistant_text",
                            {"text": reply, "speakable": speakable_reply, "utterance_id": utterance_id},
                        )
                except httpx.HTTPError:
                    reply = templates["fallback_error"]
                    speakable_reply = reply
                    await bus.publish(
                        session.session_id,
                        "error",
                        {"code": "PROVIDER_UNAVAILABLE", "message": reply, "recoverable": True},
                    )
        elif decision.intent == Intent.PRICE_HISTORY:
            session.pending_customer_candidates = []
            product_query = str(decision.slots.get("query") or "").strip()
            attribute = str(decision.slots.get("attribute") or "price")
            selected_product_id = str(decision.slots.get("selected_product_id") or "").strip()
            if not product_query:
                reply = templates["product_not_found"]
                speakable_reply = reply
                await bus.publish(
                    session.session_id,
                    "assistant_text",
                    {"text": reply, "speakable": speakable_reply, "utterance_id": utterance_id},
                )
            else:
                try:
                    tool_started_at = time.perf_counter()
                    status_code, data = await client.resolve_products(product_query)
                    tool_ms = int((time.perf_counter() - tool_started_at) * 1000)
                    candidates = data.get("candidates", []) if status_code == 200 else []
                    decision_kind = data.get("decision") if status_code == 200 else "NO_MATCH"
                    chosen: dict[str, Any] | None = None
                    if selected_product_id and candidates:
                        chosen = next(
                            (c for c in candidates if c.get("product_id") == selected_product_id),
                            None,
                        )
                    if chosen is None and decision_kind == "AUTO" and candidates:
                        chosen = candidates[0]

                    if chosen is not None:
                        reply, speakable_reply = _format_product_reply(
                            chosen, attribute, templates, language
                        )
                        session.active_product = dict(chosen)
                        session.pending_product_candidates = []
                        session.active_topic = "product"
                        session.last_reply = reply
                        session.last_speakable = speakable_reply
                        await bus.publish(
                            session.session_id,
                            "assistant_text",
                            {"text": reply, "speakable": speakable_reply, "utterance_id": utterance_id},
                        )
                    elif decision_kind == "ASK" and candidates:
                        labels = " or ".join(candidate["name"] for candidate in candidates[:2])
                        options = [
                            {"id": candidate["product_id"], "label": candidate["name"]}
                            for candidate in candidates[:3]
                        ]
                        reply = templates["product_ambiguous"].format(options=labels)
                        speakable_reply = reply
                        session.pending_product_candidates = list(candidates[:3])
                        session.active_topic = "product"
                        session.last_reply = reply
                        session.last_speakable = speakable_reply
                        await bus.publish(
                            session.session_id,
                            "clarification",
                            {"slot": "product", "options": options},
                        )
                        await bus.publish(
                            session.session_id,
                            "assistant_text",
                            {"text": reply, "speakable": speakable_reply, "utterance_id": utterance_id},
                        )
                    else:
                        reply = templates["product_not_found"]
                        speakable_reply = reply
                        await bus.publish(
                            session.session_id,
                            "assistant_text",
                            {"text": reply, "speakable": speakable_reply, "utterance_id": utterance_id},
                        )
                except httpx.HTTPError:
                    reply = templates["fallback_error"]
                    speakable_reply = reply
                    await bus.publish(
                        session.session_id,
                        "error",
                        {"code": "PROVIDER_UNAVAILABLE", "message": reply, "recoverable": True},
                    )
        elif decision.intent == Intent.STOP:
            reply = templates["stopped"]
            speakable_reply = reply
            await bus.publish(
                session.session_id,
                "assistant_text",
                {"text": reply, "speakable": speakable_reply, "utterance_id": utterance_id},
            )
        else:
            reply = (
                session.last_reply
                if decision.intent == Intent.REPEAT and session.last_reply
                else templates["help"]
            )
            speakable_reply = (
                session.last_speakable
                if decision.intent == Intent.REPEAT and session.last_speakable
                else reply
            )
            await bus.publish(
                session.session_id,
                "assistant_text",
                {"text": reply, "speakable": speakable_reply, "utterance_id": utterance_id},
            )

        if emit_metrics:
            await bus.publish(
                session.session_id,
                "metrics",
                {
                    "speech_end_to_first_audio_ms": int((time.perf_counter() - started_at) * 1000),
                    "stt_ms": 0,
                    "tool_ms": tool_ms,
                    "llm_ms": llm_ms,
                    "tts_first_byte_ms": 0,
                },
            )
        if publish_idle:
            await bus.publish(
                session.session_id,
                "state",
                {"state": "idle", "language": language},
            )
        return decision.intent, speakable_reply or reply

    @app.post("/voice/sessions/{session_id}/text", status_code=202)
    async def send_text_command(session_id: str, payload: TextCommandRequest) -> dict[str, Any]:
        session = sessions.get(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Voice session not found")

        language = payload.language if payload.language in SUPPORTED_LANGUAGES else session.language
        utterance_id = f"utt_{uuid.uuid4().hex[:8]}"
        intent, _ = await _handle_utterance(session, payload.text, language, utterance_id)
        return {"session_id": session_id, "utterance_id": utterance_id, "intent": intent.value}

    async def _reject_live_socket(
        websocket: WebSocket,
        *,
        code: str,
        message: str,
        close_code: int,
    ) -> None:
        """Accept then close so browsers see a WebSocket error, not an HTTP 403 handshake."""
        await websocket.accept(subprotocol=PCM16_PROTOCOL)
        payload = {
            "type": "error",
            "code": code,
            "message": message,
            "recoverable": False,
        }
        await websocket.send_json(payload)
        await websocket.close(code=close_code, reason=code)

    @app.websocket("/voice/sessions/{session_id}/ws")
    async def voice_websocket(websocket: WebSocket, session_id: str) -> None:
        session = sessions.get(session_id)
        if not session or not live_voice_available():
            await websocket.close(code=1008)
            return
        if PCM16_PROTOCOL not in websocket.scope.get("subprotocols", []):
            await websocket.close(code=1002, reason="Unsupported audio protocol")
            return
        if session.quota_exhausted:
            await _reject_live_socket(
                websocket,
                code="PROVIDER_QUOTA_EXCEEDED",
                message=_SAFE_QUOTA_MESSAGE,
                close_code=1008,
            )
            return
        existing = active_websocket_sessions.get(session_id)
        if existing is not None and existing.closing:
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(
                    existing.closed_event.wait(),
                    timeout=_SHUTDOWN_GRACE_SECONDS,
                )
        if session_id in active_websocket_sessions:
            await _reject_live_socket(
                websocket,
                code="VOICE_SESSION_BUSY",
                message=_SAFE_BUSY_MESSAGE,
                close_code=1013,
            )
            return

        connection = _ActiveWebsocketConnection(connection_id=uuid.uuid4().hex)
        active_websocket_sessions[session_id] = connection
        accepted = False
        pipeline_stop = asyncio.Event()
        shutdown_lock = asyncio.Lock()
        shutdown_started = False
        runner_ref: list[Any] = []
        run_task: asyncio.Task[Any] | None = None
        stop_task: asyncio.Task[Any] | None = None

        async def request_shutdown(reason: str) -> None:
            nonlocal shutdown_started
            connection.closing = True
            pipeline_stop.set()
            async with shutdown_lock:
                if shutdown_started:
                    return
                shutdown_started = True
                runner_obj = runner_ref[0] if runner_ref else None
                if runner_obj is not None and hasattr(runner_obj, "cancel"):
                    with suppress(Exception):
                        await runner_obj.cancel(reason=reason)

        connection.shutdown = request_shutdown
        try:
            from pipecat.frames.frames import (
                ErrorFrame,
                Frame,
                InterimTranscriptionFrame,
                OutputTransportMessageFrame,
                TTSStartedFrame,
                TTSStoppedFrame,
                TTSSpeakFrame,
                TranscriptionFrame,
            )
            from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
            from pipecat.transports.websocket.fastapi import (
                FastAPIWebsocketParams,
                FastAPIWebsocketTransport,
            )

            async def report_protocol_error(code: str, message: str) -> None:
                if session_id in sessions:
                    await bus.publish(
                        session_id,
                        "error",
                        {"code": code, "message": message, "recoverable": False},
                    )
                if websocket.application_state == WebSocketState.CONNECTED:
                    with suppress(Exception):
                        await websocket.send_json(
                            {
                                "type": "error",
                                "code": code,
                                "message": message,
                                "recoverable": False,
                            }
                        )
                        await websocket.close(code=1003, reason=code)
                await request_shutdown(code)

            class IntentBridgeProcessor(FrameProcessor):
                def __init__(self) -> None:
                    super().__init__()
                    self._utterance_id: str | None = None

                async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
                    await super().process_frame(frame, direction)
                    if isinstance(frame, InterimTranscriptionFrame) and frame.text.strip():
                        if self._utterance_id is None:
                            self._utterance_id = f"utt_{uuid.uuid4().hex[:8]}"
                        await bus.publish(
                            session_id,
                            "transcript_partial",
                            {
                                "text": frame.text,
                                "utterance_id": self._utterance_id,
                            },
                        )
                        await self.push_frame(frame, direction)
                        return

                    if isinstance(frame, TranscriptionFrame) and frame.text.strip():
                        utterance_id = self._utterance_id or f"utt_{uuid.uuid4().hex[:8]}"
                        self._utterance_id = None
                        detected_language = getattr(frame, "language", None)
                        language = _normalize_language(detected_language, session.language)
                        await bus.publish(
                            session_id,
                            "transcript_final",
                            {
                                "text": frame.text,
                                "utterance_id": utterance_id,
                                "detected_language": language,
                            },
                        )
                        _, reply = await _handle_utterance(
                            session,
                            frame.text,
                            language,
                            utterance_id,
                            emit_transcript_final=False,
                            publish_idle=False,
                            emit_metrics=False,
                        )
                        await self.push_frame(
                            TTSSpeakFrame(text=reply),
                            FrameDirection.DOWNSTREAM,
                        )
                        return

                    await self.push_frame(frame, direction)

            class TTSLifecycleProcessor(FrameProcessor):
                async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
                    await super().process_frame(frame, direction)
                    if isinstance(frame, TTSStartedFrame):
                        await bus.publish(
                            session_id,
                            "state",
                            {"state": "speaking", "language": session.language},
                        )
                        await self.push_frame(
                            OutputTransportMessageFrame({"type": "tts_start"}),
                            FrameDirection.DOWNSTREAM,
                        )
                    elif isinstance(frame, TTSStoppedFrame):
                        await bus.publish(
                            session_id,
                            "state",
                            {"state": "idle", "language": session.language},
                        )
                        await self.push_frame(
                            OutputTransportMessageFrame({"type": "tts_end"}),
                            FrameDirection.DOWNSTREAM,
                        )
                    elif isinstance(frame, ErrorFrame):
                        error_text = _error_frame_text(frame)
                        error_message = pipeline_error_payload(
                            error_text,
                            fatal_flag=bool(getattr(frame, "fatal", False)),
                        )
                        if not error_message["recoverable"] and _is_quota_error(error_text):
                            session.quota_exhausted = True
                        if session_id in sessions:
                            await bus.publish(
                                session_id,
                                "error",
                                {
                                    "code": error_message["code"],
                                    "message": error_message["message"],
                                    "recoverable": error_message["recoverable"],
                                },
                            )
                        if error_message["recoverable"]:
                            await self.push_frame(
                                OutputTransportMessageFrame(error_message),
                                FrameDirection.DOWNSTREAM,
                            )
                        else:
                            if websocket.application_state == WebSocketState.CONNECTED:
                                with suppress(Exception):
                                    await websocket.send_json(error_message)
                                    close_code = (
                                        1008
                                        if error_message["code"] == "PROVIDER_QUOTA_EXCEEDED"
                                        else 1011
                                    )
                                    await websocket.close(
                                        code=close_code,
                                        reason=str(error_message["code"]),
                                    )
                            await request_shutdown(str(error_message["code"]))
                            return
                    await self.push_frame(frame, direction)

            serializer = Pcm16FrameSerializer(on_protocol_error=report_protocol_error)
            transport = FastAPIWebsocketTransport(
                websocket=websocket,
                params=FastAPIWebsocketParams(
                    audio_in_enabled=True,
                    audio_in_sample_rate=INPUT_SAMPLE_RATE_HZ,
                    audio_in_channels=AUDIO_CHANNELS,
                    audio_out_enabled=True,
                    audio_out_sample_rate=OUTPUT_SAMPLE_RATE_HZ,
                    audio_out_channels=AUDIO_CHANNELS,
                    add_wav_header=False,
                    fixed_audio_packet_size=None,
                    serializer=serializer,
                ),
            )

            @transport.event_handler("on_client_disconnected")
            async def _on_client_disconnected(_transport: Any, _ws: Any) -> None:
                await request_shutdown("client disconnected")

            @transport.event_handler("on_session_timeout")
            async def _on_session_timeout(_transport: Any, _ws: Any) -> None:
                await request_shutdown("session timeout")

            worker, runner = create_pipecat_worker(
                transport=transport,
                settings=settings,
                language=session.language,
                extra_processors=[IntentBridgeProcessor()],
                post_tts_processors=[TTSLifecycleProcessor()],
            )
            runner_ref.append(runner)

            await websocket.accept(subprotocol=PCM16_PROTOCOL)
            accepted = True
            await websocket.send_json(ready_message())
            await bus.publish(
                session_id,
                "state",
                {"state": "listening", "language": session.language},
            )
            run_task = asyncio.create_task(runner.run(worker))
            stop_task = asyncio.create_task(pipeline_stop.wait())
            done, _ = await asyncio.wait(
                {run_task, stop_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if run_task in done:
                if not run_task.cancelled():
                    exception = run_task.exception()
                    if exception is not None:
                        raise exception
            else:
                await request_shutdown("pipeline shutdown")
                if not run_task.done():
                    _, still_pending = await asyncio.wait(
                        {run_task},
                        timeout=_SHUTDOWN_GRACE_SECONDS,
                    )
                    if still_pending:
                        run_task.cancel()
                        with suppress(asyncio.CancelledError, Exception):
                            await run_task
        except WebSocketDisconnect:
            await request_shutdown("websocket disconnected")
        except Exception:
            if accepted:
                error = {
                    "type": "error",
                    "code": "VOICE_PIPELINE_ERROR",
                    "message": "The live voice connection ended unexpectedly.",
                    "recoverable": True,
                }
                if session_id in sessions:
                    await bus.publish(
                        session_id,
                        "error",
                        {
                            "code": error["code"],
                            "message": error["message"],
                            "recoverable": error["recoverable"],
                        },
                    )
                if websocket.application_state == WebSocketState.CONNECTED:
                    with suppress(Exception):
                        await websocket.send_json(error)
                        await websocket.close(code=1011, reason=error["code"])
            raise
        finally:
            try:
                connection.closing = True
                if stop_task is not None and not stop_task.done():
                    stop_task.cancel()
                    with suppress(asyncio.CancelledError):
                        await stop_task
                if run_task is not None and not run_task.done():
                    await request_shutdown("websocket cleanup")
                    if not run_task.done():
                        _, still_pending = await asyncio.wait(
                            {run_task},
                            timeout=_SHUTDOWN_GRACE_SECONDS,
                        )
                        if still_pending:
                            run_task.cancel()
                    with suppress(asyncio.CancelledError, Exception):
                        await run_task
                if accepted and websocket.application_state == WebSocketState.CONNECTED:
                    with suppress(Exception):
                        await websocket.close(code=1000)
            finally:
                if active_websocket_sessions.get(session_id) is connection:
                    active_websocket_sessions.pop(session_id, None)
                connection.closed_event.set()
            if session_id in sessions:
                with suppress(Exception):
                    await bus.publish(
                        session_id,
                        "state",
                        {"state": "idle", "language": session.language},
                    )

    @app.delete("/voice/sessions/{session_id}", status_code=204)
    async def delete_session(session_id: str) -> None:
        if session_id not in sessions:
            raise HTTPException(status_code=404, detail="Voice session not found")
        existing = active_websocket_sessions.get(session_id)
        if existing is not None and existing.shutdown is not None:
            with suppress(Exception):
                await existing.shutdown("session deleted")
        sessions.pop(session_id, None)
        bus.remove_session(session_id)

    app.state.sessions = sessions
    app.state.event_bus = bus
    app.state.active_websocket_sessions = active_websocket_sessions
    return app


app = create_app()

