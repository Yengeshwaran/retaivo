"""FastAPI application for services/voice: sessions, SSE stream, WebSocket, and typed fallback."""

from dataclasses import dataclass, field
import time
from typing import Any
import uuid

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
import httpx
from pydantic import BaseModel, Field

from app.agent.intents import Intent
from app.agent.router import load_templates, route_utterance
from app.agent.speakable import rupees_to_speakable
from app.config import SUPPORTED_LANGUAGES, get_settings
from app.events import SessionEventBus
from app.pipeline import create_pipecat_worker
from app.tools.api_client import BusinessApiClient


@dataclass
class VoiceSessionState:
    session_id: str
    language: str
    receiving_session_id: str | None = None
    pending_action_id: str | None = None
    supplier_id: str | None = None
    last_received_items: list[dict[str, Any]] = field(default_factory=list)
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


def _format_received_summary(readback: list[dict[str, Any]], items: list[dict[str, Any]]) -> str:
    if readback:
        parts = [
            f"{row.get('product', '')} {row.get('accepted', 0)} accepted {row.get('damaged', 0)} damaged".strip()
            for row in readback
        ]
        return ", ".join(parts)
    parts = [
        f"{item.get('product_id', '')} {item.get('accepted_qty', 0)} accepted {item.get('damaged_qty', 0)} damaged".strip()
        for item in items
    ]
    return ", ".join(parts)


def _format_reconciliation_summary(totals: dict[str, Any], language: str) -> str:
    parts: list[str] = []
    shortage = int(totals.get("potential_shortage_paise", 0) or 0)
    damage = int(totals.get("potential_damage_paise", 0) or 0)
    rate_var = int(totals.get("potential_rate_variance_paise", 0) or 0)
    if shortage > 0:
        parts.append(f"potential shortage {rupees_to_speakable(shortage, language)}")
    if damage > 0:
        parts.append(f"potential damage {rupees_to_speakable(damage, language)}")
    if rate_var > 0:
        parts.append(f"potential rate variance {rupees_to_speakable(rate_var, language)}")
    return ", ".join(parts)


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

    async def _publish_assistant_text(
        session: VoiceSessionState,
        utterance_id: str,
        reply: str,
    ) -> None:
        session.last_reply = reply
        await bus.publish(
            session.session_id,
            "assistant_text",
            {"text": reply, "speakable": reply, "utterance_id": utterance_id},
        )

    async def _handle_utterance(
        session: VoiceSessionState,
        text: str,
        lang: str,
        utterance_id: str,
        *,
        emit_transcript_final: bool = True,
        stt_ms: int = 0,
    ) -> tuple[Intent, str]:
        session_id = session.session_id
        session.language = lang
        templates = load_templates(lang)
        t0 = time.perf_counter()

        if emit_transcript_final:
            await bus.publish(
                session_id,
                "transcript_final",
                {"text": text, "utterance_id": utterance_id, "detected_language": lang},
            )
        await bus.publish(session_id, "state", {"state": "thinking", "language": lang})

        decision = route_utterance(text)
        tool_ms = 0
        reply = templates["help"]

        try:
            if decision.intent == Intent.CUSTOMER_BALANCE:
                t_tool = time.perf_counter()
                status_code, data = await client.get_customer_balance(decision.slots["name"])
                tool_ms = int((time.perf_counter() - t_tool) * 1000)
                if status_code == 200:
                    speakable = rupees_to_speakable(int(data["balance_paise"]), lang)
                    reply = templates["customer_balance"].format(
                        name=data["customer"]["name"],
                        amount=speakable,
                    )
                    await _publish_assistant_text(session, utterance_id, reply)
                    await bus.publish(session_id, "card", {"card": "customer_balance", "payload": data})
                elif status_code == 409:
                    candidates = data.get("error", {}).get("details", {}).get("candidates", [])
                    options = [
                        {"id": c["id"], "label": f"{c['name']}, {c.get('locality', '')}".strip(", ")}
                        for c in candidates
                    ]
                    labels = " or ".join(c["name"] for c in candidates[:2])
                    reply = templates["customer_ambiguous"].format(options=labels)
                    await bus.publish(session_id, "clarification", {"slot": "customer", "options": options})
                    await _publish_assistant_text(session, utterance_id, reply)
                else:
                    reply = templates["customer_not_found"]
                    await _publish_assistant_text(session, utterance_id, reply)

            elif decision.intent == Intent.START_RECEIVING:
                supplier_query = decision.slots.get("supplier", "").strip()
                if not supplier_query:
                    reply = templates["supplier_not_found"]
                    await bus.publish(session_id, "clarification", {"slot": "supplier", "options": []})
                    await _publish_assistant_text(session, utterance_id, reply)
                else:
                    t_tool = time.perf_counter()
                    sup_res = await client.resolve_supplier(supplier_query)
                    candidates = sup_res.get("candidates", [])
                    if not candidates:
                        tool_ms = int((time.perf_counter() - t_tool) * 1000)
                        reply = templates["supplier_not_found"]
                        await bus.publish(session_id, "clarification", {"slot": "supplier", "options": []})
                        await _publish_assistant_text(session, utterance_id, reply)
                    elif len(candidates) > 1 and (
                        candidates[0].get("score", 0) < 90
                        and (candidates[0].get("score", 0) - candidates[1].get("score", 0)) < 10
                    ):
                        tool_ms = int((time.perf_counter() - t_tool) * 1000)
                        options = [{"id": c["supplier_id"], "label": c["name"]} for c in candidates]
                        labels = " or ".join(c["name"] for c in candidates[:2])
                        reply = templates["supplier_ambiguous"].format(options=labels)
                        await bus.publish(session_id, "clarification", {"slot": "supplier", "options": options})
                        await _publish_assistant_text(session, utterance_id, reply)
                    else:
                        chosen = candidates[0]
                        supplier_id = chosen["supplier_id"]
                        supplier_name = chosen["name"]
                        status_code, rcv_data = await client.create_receiving_session(
                            supplier_id=supplier_id,
                            po_id=None,
                            source="voice",
                        )
                        tool_ms = int((time.perf_counter() - t_tool) * 1000)
                        if status_code in (200, 201):
                            session.receiving_session_id = rcv_data["id"]
                            session.supplier_id = supplier_id
                            reply = templates["receiving_started"].format(supplier=supplier_name)
                            await _publish_assistant_text(session, utterance_id, reply)
                        else:
                            reply = templates["fallback_error"]
                            await bus.publish(
                                session_id,
                                "error",
                                {"code": "PROVIDER_UNAVAILABLE", "message": reply, "recoverable": True},
                            )

            elif decision.intent == Intent.RECORD_RECEIVED:
                if not session.receiving_session_id:
                    reply = templates["no_active_receiving"]
                    await _publish_assistant_text(session, utterance_id, reply)
                else:
                    raw_items = decision.slots.get("items", [])
                    t_tool = time.perf_counter()
                    resolved_items: list[dict[str, Any]] = []
                    clarification_emitted = False

                    for item in raw_items:
                        _, prod_res = await client.resolve_product(
                            item["product"],
                            supplier_id=session.supplier_id,
                        )
                        prod_decision = prod_res.get("decision")
                        candidates = prod_res.get("candidates", [])
                        if prod_decision == "AUTO" and candidates:
                            resolved_items.append(
                                {
                                    "product_id": candidates[0]["product_id"],
                                    "accepted_qty": int(item["accepted"]),
                                    "damaged_qty": int(item["damaged"]),
                                }
                            )
                        else:
                            options = [{"id": c["product_id"], "label": c["name"]} for c in candidates]
                            await bus.publish(session_id, "clarification", {"slot": "product", "options": options})
                            if options:
                                labels = " or ".join(o["label"] for o in options[:2])
                                reply = templates["product_clarification"].format(options=labels)
                            else:
                                reply = templates["product_not_found"].format(product=item["product"])
                            await _publish_assistant_text(session, utterance_id, reply)
                            clarification_emitted = True
                            break

                    if not clarification_emitted and resolved_items:
                        status_code, rec_data = await client.record_received(
                            session.receiving_session_id,
                            items=resolved_items,
                            source="voice",
                            utterance_id=utterance_id,
                            transcript=text,
                        )
                        tool_ms = int((time.perf_counter() - t_tool) * 1000)
                        if status_code in (200, 201):
                            session.last_received_items = resolved_items
                            summary = _format_received_summary(rec_data.get("readback", []), resolved_items)
                            reply = templates["received_recorded"].format(summary=summary)
                            await _publish_assistant_text(session, utterance_id, reply)
                        else:
                            reply = templates["fallback_error"]
                            await bus.publish(
                                session_id,
                                "error",
                                {"code": "INVALID_STATE", "message": reply, "recoverable": True},
                            )
                    else:
                        tool_ms = int((time.perf_counter() - t_tool) * 1000)

            elif decision.intent == Intent.PRICE_HISTORY:
                product_query = decision.slots.get("product", "").strip()
                supplier_query = decision.slots.get("supplier", "").strip()
                t_tool = time.perf_counter()

                supplier_id = session.supplier_id
                supplier_name = supplier_query or "supplier"
                if supplier_query:
                    sup_res = await client.resolve_supplier(supplier_query)
                    sup_cands = sup_res.get("candidates", [])
                    if not sup_cands:
                        tool_ms = int((time.perf_counter() - t_tool) * 1000)
                        reply = templates["supplier_not_found"]
                        await bus.publish(session_id, "clarification", {"slot": "supplier", "options": []})
                        await _publish_assistant_text(session, utterance_id, reply)
                        supplier_id = None
                    else:
                        supplier_id = sup_cands[0]["supplier_id"]
                        supplier_name = sup_cands[0]["name"]
                elif not supplier_id:
                    tool_ms = int((time.perf_counter() - t_tool) * 1000)
                    reply = templates["supplier_not_found"]
                    await bus.publish(session_id, "clarification", {"slot": "supplier", "options": []})
                    await _publish_assistant_text(session, utterance_id, reply)

                if supplier_id and product_query:
                    _, prod_res = await client.resolve_product(product_query, supplier_id=supplier_id)
                    prod_cands = prod_res.get("candidates", [])
                    if prod_res.get("decision") in ("ASK", "NO_MATCH") or not prod_cands:
                        tool_ms = int((time.perf_counter() - t_tool) * 1000)
                        options = [{"id": c["product_id"], "label": c["name"]} for c in prod_cands]
                        await bus.publish(session_id, "clarification", {"slot": "product", "options": options})
                        if options:
                            labels = " or ".join(o["label"] for o in options[:2])
                            reply = templates["product_clarification"].format(options=labels)
                        else:
                            reply = templates["product_not_found"].format(product=product_query)
                        await _publish_assistant_text(session, utterance_id, reply)
                    else:
                        chosen_prod = prod_cands[0]
                        status_code, ph_data = await client.get_price_history(
                            supplier_id=supplier_id,
                            product_id=chosen_prod["product_id"],
                        )
                        tool_ms = int((time.perf_counter() - t_tool) * 1000)
                        if status_code == 200:
                            await bus.publish(session_id, "card", {"card": "price_history", "payload": ph_data})
                            entries = ph_data.get("entries", [])
                            if entries:
                                speakable = rupees_to_speakable(int(entries[0]["rate_paise"]), lang)
                                reply = templates["price_history"].format(
                                    product=chosen_prod["name"],
                                    supplier=supplier_name,
                                    amount=speakable,
                                )
                            else:
                                reply = templates["price_history_empty"].format(
                                    product=chosen_prod["name"],
                                    supplier=supplier_name,
                                )
                            await _publish_assistant_text(session, utterance_id, reply)
                        else:
                            reply = templates["fallback_error"]
                            await bus.publish(
                                session_id,
                                "error",
                                {"code": "NOT_FOUND", "message": reply, "recoverable": True},
                            )

            elif decision.intent == Intent.SHOW_RECONCILIATION:
                if not session.receiving_session_id:
                    reply = templates["no_active_receiving"]
                    await _publish_assistant_text(session, utterance_id, reply)
                else:
                    t_tool = time.perf_counter()
                    status_code, recon_data = await client.get_reconciliation(
                        session.receiving_session_id,
                        mode="three_way",
                    )
                    tool_ms = int((time.perf_counter() - t_tool) * 1000)
                    if status_code == 200:
                        await bus.publish(session_id, "card", {"card": "reconciliation", "payload": recon_data})
                        summary = _format_reconciliation_summary(recon_data.get("totals", {}), lang)
                        reply = (
                            templates["reconciliation_summary"].format(summary=summary)
                            if summary
                            else templates["reconciliation_clear"]
                        )
                        await _publish_assistant_text(session, utterance_id, reply)
                    else:
                        reply = templates["fallback_error"]
                        await bus.publish(
                            session_id,
                            "error",
                            {"code": "NOT_FOUND", "message": reply, "recoverable": True},
                        )

            elif decision.intent == Intent.PROPOSE_CLAIM:
                if not session.receiving_session_id:
                    reply = templates["no_active_receiving"]
                    await _publish_assistant_text(session, utterance_id, reply)
                else:
                    t_tool = time.perf_counter()
                    status_code, prop_data = await client.propose_claim(session.receiving_session_id)
                    tool_ms = int((time.perf_counter() - t_tool) * 1000)
                    if status_code in (200, 201):
                        pending = prop_data.get("pending_action", {})
                        action_id = pending["id"]
                        readback = pending.get("readback", "Approve potential discrepancy claim draft?")
                        session.pending_action_id = action_id
                        await bus.publish(
                            session_id,
                            "confirmation_request",
                            {"action_id": action_id, "readback": readback, "expires_in_s": 60},
                        )
                        reply = templates["confirm_claim_prompt"].format(readback=readback)
                        await _publish_assistant_text(session, utterance_id, reply)
                    else:
                        reply = templates["fallback_error"]
                        await bus.publish(
                            session_id,
                            "error",
                            {"code": "INVALID_STATE", "message": reply, "recoverable": True},
                        )

            elif decision.intent == Intent.CONFIRM:
                if not session.pending_action_id:
                    reply = templates["no_pending_action"]
                    await _publish_assistant_text(session, utterance_id, reply)
                else:
                    t_tool = time.perf_counter()
                    status_code, conf_data = await client.confirm_pending_action(
                        session.pending_action_id,
                        via="voice",
                        utterance_id=utterance_id,
                        transcript=text,
                    )
                    tool_ms = int((time.perf_counter() - t_tool) * 1000)
                    if status_code == 200:
                        session.pending_action_id = None
                        await bus.publish(session_id, "card", {"card": "claim_ready", "payload": conf_data})
                        reply = templates["claim_confirmed"]
                        await _publish_assistant_text(session, utterance_id, reply)
                    else:
                        reply = templates["fallback_error"]
                        await bus.publish(
                            session_id,
                            "error",
                            {"code": "INVALID_STATE", "message": reply, "recoverable": True},
                        )

            elif decision.intent == Intent.REJECT:
                if not session.pending_action_id:
                    reply = templates["no_pending_action"]
                    await _publish_assistant_text(session, utterance_id, reply)
                else:
                    t_tool = time.perf_counter()
                    status_code, _ = await client.reject_pending_action(
                        session.pending_action_id,
                        via="voice",
                        utterance_id=utterance_id,
                        transcript=text,
                    )
                    tool_ms = int((time.perf_counter() - t_tool) * 1000)
                    if status_code == 200:
                        session.pending_action_id = None
                        reply = templates["claim_rejected"]
                        await _publish_assistant_text(session, utterance_id, reply)
                    else:
                        reply = templates["fallback_error"]
                        await bus.publish(
                            session_id,
                            "error",
                            {"code": "INVALID_STATE", "message": reply, "recoverable": True},
                        )

            elif decision.intent == Intent.CORRECT:
                qty = decision.slots.get("qty")
                if session.receiving_session_id and session.last_received_items and qty is not None:
                    updated_items = [dict(item) for item in session.last_received_items]
                    updated_items[-1]["accepted_qty"] = int(qty)
                    t_tool = time.perf_counter()
                    status_code, rec_data = await client.record_received(
                        session.receiving_session_id,
                        items=updated_items,
                        source="voice",
                        utterance_id=utterance_id,
                        transcript=text,
                    )
                    tool_ms = int((time.perf_counter() - t_tool) * 1000)
                    if status_code in (200, 201):
                        session.last_received_items = updated_items
                        summary = _format_received_summary(rec_data.get("readback", []), updated_items)
                        reply = templates["received_recorded"].format(summary=summary)
                    else:
                        reply = templates["corrected"].format(qty=qty)
                    await _publish_assistant_text(session, utterance_id, reply)
                else:
                    reply = templates["corrected"].format(qty=qty if qty is not None else 0)
                    await _publish_assistant_text(session, utterance_id, reply)

            elif decision.intent == Intent.STOP:
                reply = templates["stopped"]
                await _publish_assistant_text(session, utterance_id, reply)

            else:
                reply = session.last_reply if (decision.intent == Intent.REPEAT and session.last_reply) else templates["help"]
                await _publish_assistant_text(session, utterance_id, reply)

        except httpx.HTTPError:
            reply = templates["fallback_error"]
            await bus.publish(
                session_id,
                "error",
                {"code": "PROVIDER_UNAVAILABLE", "message": reply, "recoverable": True},
            )

        total_ms = int((time.perf_counter() - t0) * 1000)
        await bus.publish(
            session_id,
            "metrics",
            {
                "speech_end_to_first_audio_ms": total_ms,
                "stt_ms": stt_ms,
                "tool_ms": tool_ms,
                "llm_ms": 0,
                "tts_first_byte_ms": 0,
            },
        )
        await bus.publish(session_id, "state", {"state": "idle", "language": lang})
        return decision.intent, reply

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
        utterance_id = f"utt_{uuid.uuid4().hex[:8]}"
        intent, _ = await _handle_utterance(session, payload.text, lang, utterance_id)
        return {"session_id": session_id, "utterance_id": utterance_id, "intent": intent.value}

    @app.websocket("/voice/sessions/{session_id}/ws")
    async def voice_websocket(websocket: WebSocket, session_id: str) -> None:
        session = sessions.get(session_id)
        if not session or settings.is_demo_mode or not settings.sarvam_api_key:
            await websocket.close(code=1008)
            return

        await websocket.accept()
        try:
            keyterms = await client.get_keyterms(supplier_id=session.supplier_id)
        except httpx.HTTPError:
            keyterms = []

        from pipecat.frames.frames import (
            Frame,
            InterimTranscriptionFrame,
            TTSSpeakFrame,
            TranscriptionFrame,
        )
        from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
        from pipecat.transports.websocket.fastapi import (
            FastAPIWebsocketParams,
            FastAPIWebsocketTransport,
        )

        class _IntentBridgeProcessor(FrameProcessor):
            async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
                await super().process_frame(frame, direction)
                if isinstance(frame, InterimTranscriptionFrame) and frame.text.strip():
                    await bus.publish(
                        session_id,
                        "transcript_partial",
                        {
                            "text": frame.text,
                            "utterance_id": f"utt_{uuid.uuid4().hex[:8]}",
                        },
                    )
                elif isinstance(frame, TranscriptionFrame) and frame.text.strip():
                    utt_id = f"utt_{uuid.uuid4().hex[:8]}"
                    detected_lang = getattr(frame, "language", None)
                    lang = str(detected_lang) if str(detected_lang) in SUPPORTED_LANGUAGES else session.language
                    await bus.publish(
                        session_id,
                        "transcript_final",
                        {
                            "text": frame.text,
                            "utterance_id": utt_id,
                            "detected_language": lang,
                        },
                    )
                    _, reply = await _handle_utterance(
                        session,
                        frame.text,
                        lang,
                        utt_id,
                        emit_transcript_final=False,
                    )
                    await self.push_frame(TTSSpeakFrame(text=reply), FrameDirection.DOWNSTREAM)
                    return
                await self.push_frame(frame, direction)

        transport = FastAPIWebsocketTransport(
            websocket=websocket,
            params=FastAPIWebsocketParams(
                audio_in_enabled=True,
                audio_out_enabled=True,
                add_wav_header=False,
            ),
        )
        bridge = _IntentBridgeProcessor()
        worker, runner = create_pipecat_worker(
            transport=transport,
            settings=settings,
            language=session.language,
            keyterms=keyterms,
            extra_processors=[bridge],
        )

        await bus.publish(session_id, "state", {"state": "listening", "language": session.language})
        try:
            await runner.run(worker)
        except WebSocketDisconnect:
            pass
        finally:
            await bus.publish(session_id, "state", {"state": "idle", "language": session.language})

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
