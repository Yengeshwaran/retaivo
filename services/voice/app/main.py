"""FastAPI application for services/voice: sessions, SSE stream, and typed fallback."""

from dataclasses import dataclass, field
import time
from typing import Any
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
import httpx
from pydantic import BaseModel, Field

from app.agent.intents import Intent
from app.agent.router import load_templates, route_utterance
from app.agent.speakable import rupees_to_speakable
from app.config import SUPPORTED_LANGUAGES, get_settings
from app.events import SessionEventBus
from app.tools.api_client import BusinessApiClient


@dataclass
class VoiceSessionState:
    session_id: str
    language: str
    receiving_session_id: str | None = None
    last_reply: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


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
    client = api_client or BusinessApiClient(settings)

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
            "transport": "none" if demo_mode else settings.transport_mode,
            "providers": providers,
        }

    @app.post("/voice/sessions", status_code=201)
    async def create_session(payload: CreateSessionRequest) -> dict[str, Any]:
        language = payload.language if payload.language in SUPPORTED_LANGUAGES else settings.default_language
        session_id = f"vs_{uuid.uuid4().hex[:8]}"
        sessions[session_id] = VoiceSessionState(
            session_id=session_id,
            language=language,
            receiving_session_id=payload.receiving_session_id,
        )
        bus.create_session(session_id)
        await bus.publish(session_id, "state", {"state": "idle", "language": language})

        demo_mode = settings.is_demo_mode
        providers = settings.provider_status()
        transport = "none" if demo_mode else settings.transport_mode
        connect = None if demo_mode else {"path": f"/voice/sessions/{session_id}/ws", "ice_servers": settings.ice_servers}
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

    @app.post("/voice/sessions/{session_id}/text", status_code=202)
    async def send_text_command(session_id: str, payload: TextCommandRequest) -> dict[str, Any]:
        session = sessions.get(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Voice session not found")

        lang = payload.language if payload.language in SUPPORTED_LANGUAGES else session.language
        session.language = lang
        utterance_id = f"utt_{uuid.uuid4().hex[:8]}"
        templates = load_templates(lang)

        t0 = time.perf_counter()
        await bus.publish(
            session_id,
            "transcript_final",
            {"text": payload.text, "utterance_id": utterance_id, "detected_language": lang},
        )
        await bus.publish(session_id, "state", {"state": "thinking", "language": lang})

        decision = route_utterance(payload.text)
        tool_ms = 0

        if decision.intent == Intent.CUSTOMER_BALANCE:
            try:
                t_tool = time.perf_counter()
                status_code, data = await client.get_customer_balance(decision.slots["name"])
                tool_ms = int((time.perf_counter() - t_tool) * 1000)
                if status_code == 200:
                    speakable = rupees_to_speakable(int(data["balance_paise"]), lang)
                    reply = templates["customer_balance"].format(
                        name=data["customer"]["name"],
                        amount=speakable,
                    )
                    session.last_reply = reply
                    await bus.publish(
                        session_id,
                        "assistant_text",
                        {"text": reply, "speakable": reply, "utterance_id": utterance_id},
                    )
                    await bus.publish(session_id, "card", {"card": "customer_balance", "payload": data})
                elif status_code == 409:
                    candidates = data.get("error", {}).get("details", {}).get("candidates", [])
                    options = [
                        {"id": c["id"], "label": f"{c['name']}, {c.get('locality', '')}".strip(", ")}
                        for c in candidates
                    ]
                    labels = " or ".join(c["name"] for c in candidates[:2])
                    reply = templates["customer_ambiguous"].format(options=labels)
                    session.last_reply = reply
                    await bus.publish(session_id, "clarification", {"slot": "customer", "options": options})
                    await bus.publish(
                        session_id,
                        "assistant_text",
                        {"text": reply, "speakable": reply, "utterance_id": utterance_id},
                    )
                else:
                    reply = templates["customer_not_found"]
                    await bus.publish(
                        session_id,
                        "assistant_text",
                        {"text": reply, "speakable": reply, "utterance_id": utterance_id},
                    )
            except httpx.HTTPError:
                reply = templates["fallback_error"]
                await bus.publish(
                    session_id,
                    "error",
                    {"code": "PROVIDER_UNAVAILABLE", "message": reply, "recoverable": True},
                )
        elif decision.intent == Intent.STOP:
            reply = templates["stopped"]
            await bus.publish(
                session_id,
                "assistant_text",
                {"text": reply, "speakable": reply, "utterance_id": utterance_id},
            )
        else:
            reply = session.last_reply if (decision.intent == Intent.REPEAT and session.last_reply) else templates["help"]
            await bus.publish(
                session_id,
                "assistant_text",
                {"text": reply, "speakable": reply, "utterance_id": utterance_id},
            )

        total_ms = int((time.perf_counter() - t0) * 1000)
        await bus.publish(
            session_id,
            "metrics",
            {
                "speech_end_to_first_audio_ms": total_ms,
                "stt_ms": 0,
                "tool_ms": tool_ms,
                "llm_ms": 0,
                "tts_first_byte_ms": 0,
            },
        )
        await bus.publish(session_id, "state", {"state": "idle", "language": lang})
        return {"session_id": session_id, "utterance_id": utterance_id, "intent": decision.intent.value}

    @app.delete("/voice/sessions/{session_id}", status_code=204)
    async def delete_session(session_id: str) -> None:
        if session_id not in sessions:
            raise HTTPException(status_code=404, detail="Voice session not found")
        sessions.pop(session_id, None)
        bus.remove_session(session_id)

    app.state.sessions = sessions
    app.state.event_bus = bus
    return app


app = create_app()

