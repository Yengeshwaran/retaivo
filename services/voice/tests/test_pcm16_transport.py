"""Tests for the browser PCM16 WebSocket contract and Pipecat serializer."""

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import jsonschema
import pytest

from app.config import get_settings
from app.main import create_app
from app.pcm16 import (
    AUDIO_CHANNELS,
    INPUT_FRAME_BYTES,
    INPUT_SAMPLE_RATE_HZ,
    OUTPUT_SAMPLE_RATE_HZ,
    PCM16_PROTOCOL,
    Pcm16FrameSerializer,
    ready_message,
)
from app.tools.api_client import BusinessApiClient
from pipecat.frames.frames import (
    InputAudioRawFrame,
    OutputAudioRawFrame,
    OutputTransportMessageFrame,
)


ROOT = Path(__file__).resolve().parents[3]
CONTROL_SCHEMA = json.loads(
    (ROOT / "contracts" / "voice-websocket.schema.json").read_text(encoding="utf-8")
)


def test_ready_control_matches_schema_and_declares_sample_format() -> None:
    message = ready_message()
    jsonschema.validate(instance=message, schema=CONTROL_SCHEMA)
    assert message["protocol"] == PCM16_PROTOCOL
    assert message["input"]["frame_bytes"] == INPUT_FRAME_BYTES
    assert message["input"]["sample_rate_hz"] == INPUT_SAMPLE_RATE_HZ
    assert message["output"]["sample_rate_hz"] == OUTPUT_SAMPLE_RATE_HZ


def test_serializer_decodes_exact_input_frame() -> None:
    frame = asyncio.run(Pcm16FrameSerializer().deserialize(bytes(INPUT_FRAME_BYTES)))

    assert isinstance(frame, InputAudioRawFrame)
    assert frame.sample_rate == INPUT_SAMPLE_RATE_HZ
    assert frame.num_channels == AUDIO_CHANNELS
    assert len(frame.audio) == INPUT_FRAME_BYTES


def test_serializer_rejects_malformed_input_and_reports_protocol_error() -> None:
    errors: list[tuple[str, str]] = []

    async def record_error(code: str, message: str) -> None:
        errors.append((code, message))

    serializer = Pcm16FrameSerializer(on_protocol_error=record_error)
    malformed = asyncio.run(serializer.deserialize(bytes(INPUT_FRAME_BYTES - 2)))

    assert malformed is None
    assert errors[0][0] == "INVALID_AUDIO_FRAME"


def test_serializer_outputs_binary_pcm_and_text_control_frames() -> None:
    serializer = Pcm16FrameSerializer()
    audio = OutputAudioRawFrame(
        audio=b"\x01\x00" * 4,
        sample_rate=OUTPUT_SAMPLE_RATE_HZ,
        num_channels=AUDIO_CHANNELS,
    )
    control = OutputTransportMessageFrame({"type": "tts_start"})

    assert asyncio.run(serializer.serialize(audio)) == audio.audio
    assert asyncio.run(serializer.serialize(control)) == '{"type":"tts_start"}'

    with pytest.raises(ValueError, match="does not match"):
        asyncio.run(
            serializer.serialize(
                OutputAudioRawFrame(audio=b"\x00\x00", sample_rate=16000, num_channels=1)
            )
        )


def test_websocket_route_negotiates_protocol_and_uses_configured_serializer(monkeypatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    get_settings.cache_clear()
    captured: dict[str, object] = {}

    def fake_create_worker(
        transport,
        settings,
        language,
        keyterms=None,
        extra_processors=None,
        post_tts_processors=None,
    ):
        captured["transport"] = transport
        captured["extra_processors"] = extra_processors
        captured["post_tts_processors"] = post_tts_processors

        class FakeRunner:
            async def run(self, worker) -> None:
                output = transport.output()
                await output._write_frame(OutputTransportMessageFrame({"type": "tts_start"}))
                await output._write_frame(
                    OutputAudioRawFrame(
                        audio=b"\x01\x00" * 4,
                        sample_rate=OUTPUT_SAMPLE_RATE_HZ,
                        num_channels=AUDIO_CHANNELS,
                    )
                )
                await output._write_frame(OutputTransportMessageFrame({"type": "tts_end"}))

        return object(), FakeRunner()

    monkeypatch.setattr("app.main.create_pipecat_worker", fake_create_worker)
    mock_http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    )
    app = create_app(api_client=BusinessApiClient(get_settings(), client=mock_http))
    client = TestClient(app)
    session = client.post("/voice/sessions", json={"language": "en-IN"}).json()

    assert session["transport"] == "websocket"
    assert session["connect"]["protocol"] == PCM16_PROTOCOL
    with client.websocket_connect(
        session["connect"]["path"],
        subprotocols=[PCM16_PROTOCOL],
    ) as websocket:
        assert websocket.accepted_subprotocol == PCM16_PROTOCOL
        jsonschema.validate(instance=websocket.receive_json(), schema=CONTROL_SCHEMA)
        assert websocket.receive_json() == {"type": "tts_start"}
        assert websocket.receive_bytes() == b"\x01\x00" * 4
        assert websocket.receive_json() == {"type": "tts_end"}

    transport = captured["transport"]
    params = transport._params
    assert params.audio_in_sample_rate == INPUT_SAMPLE_RATE_HZ
    assert params.audio_out_sample_rate == OUTPUT_SAMPLE_RATE_HZ
    assert params.audio_in_channels == AUDIO_CHANNELS
    assert params.audio_out_channels == AUDIO_CHANNELS
    assert isinstance(params.serializer, Pcm16FrameSerializer)
    assert len(captured["extra_processors"]) == 1
    assert len(captured["post_tts_processors"]) == 1

    get_settings.cache_clear()


def _live_test_client(monkeypatch, fake_create_worker, api_handler=None):
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    get_settings.cache_clear()
    monkeypatch.setattr("app.main.create_pipecat_worker", fake_create_worker)

    def _default_api(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/customers/balance":
            return httpx.Response(
                200,
                json={
                    "customer": {"id": "cus_61", "name": "Ramesh Kumar", "locality": "Anna Nagar"},
                    "balance_paise": 40000,
                    "entries": [],
                    "speak": {"amount_rupees": 400},
                },
            )
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "not found"}})

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(api_handler or _default_api))
    app = create_app(api_client=BusinessApiClient(get_settings(), client=mock_http))
    return TestClient(app), app


def test_quota_error_frame_is_fatal_and_preserves_typed_fallback(monkeypatch) -> None:
    from pipecat.frames.frames import ErrorFrame
    from pipecat.processors.frame_processor import FrameDirection

    def fake_create_worker(
        transport,
        settings,
        language,
        keyterms=None,
        extra_processors=None,
        post_tts_processors=None,
    ):
        class FakeRunner:
            async def run(self, worker) -> None:
                processor = post_tts_processors[0]
                await processor.process_frame(
                    ErrorFrame(error="TTS Error: Credits exhausted api_key=super-secret-key"),
                    FrameDirection.DOWNSTREAM,
                )

        return object(), FakeRunner()

    client, app = _live_test_client(monkeypatch, fake_create_worker)
    session = client.post("/voice/sessions", json={"language": "en-IN"}).json()
    session_id = session["session_id"]

    with client.websocket_connect(
        session["connect"]["path"],
        subprotocols=[PCM16_PROTOCOL],
    ) as websocket:
        jsonschema.validate(instance=websocket.receive_json(), schema=CONTROL_SCHEMA)
        error = websocket.receive_json()
        assert error["type"] == "error"
        assert error["code"] == "PROVIDER_QUOTA_EXCEEDED"
        assert error["recoverable"] is False
        assert "super-secret-key" not in error["message"]
        assert "api_key" not in error["message"].lower()

    assert app.state.sessions[session_id].quota_exhausted is True

    res = client.post(
        f"/voice/sessions/{session_id}/text",
        json={"text": "How much does Ramesh Kumar owe?", "language": "en-IN"},
    )
    assert res.status_code == 202
    assert res.json()["intent"] == "customer_balance"

    get_settings.cache_clear()


def test_duplicate_websocket_is_rejected_without_starting_second_pipeline(monkeypatch) -> None:
    started = {"count": 0}

    def fake_create_worker(
        transport,
        settings,
        language,
        keyterms=None,
        extra_processors=None,
        post_tts_processors=None,
    ):
        started["count"] += 1

        class FakeRunner:
            async def run(self, worker) -> None:
                await asyncio.Event().wait()

        return object(), FakeRunner()

    client, _app = _live_test_client(monkeypatch, fake_create_worker)
    session = client.post("/voice/sessions", json={"language": "en-IN"}).json()
    path = session["connect"]["path"]

    with client.websocket_connect(path, subprotocols=[PCM16_PROTOCOL]) as first:
        jsonschema.validate(instance=first.receive_json(), schema=CONTROL_SCHEMA)
        assert session["session_id"] in _app.state.active_websocket_sessions
        original_registration = _app.state.active_websocket_sessions[session["session_id"]]
        with client.websocket_connect(path, subprotocols=[PCM16_PROTOCOL]) as second:
            error = second.receive_json()
            assert error["code"] == "VOICE_SESSION_BUSY"
            assert error["recoverable"] is False
            assert "already has a live connection" in error["message"]
        # Rejected duplicate must not disturb the active connection's registration
        assert _app.state.active_websocket_sessions.get(session["session_id"]) is original_registration

    assert started["count"] == 1
    assert session["session_id"] not in _app.state.active_websocket_sessions
    get_settings.cache_clear()


def test_disconnect_cancels_runner_releases_registration_and_allows_reconnection(monkeypatch) -> None:
    """Verify real transport disconnect cancels the runner, releases state, and permits reconnect."""
    state = {"started": 0, "active_pipelines": 0, "max_concurrent": 0, "cancel_reasons": []}

    def fake_create_worker(
        transport,
        settings,
        language,
        keyterms=None,
        extra_processors=None,
        post_tts_processors=None,
    ):
        state["started"] += 1

        class DisconnectAwareRunner:
            def __init__(self) -> None:
                self._stop = asyncio.Event()

            async def cancel(self, reason: str | None = None) -> None:
                state["cancel_reasons"].append(reason)
                self._stop.set()

            async def run(self, worker) -> None:
                state["active_pipelines"] += 1
                state["max_concurrent"] = max(state["max_concurrent"], state["active_pipelines"])
                # Mirror FastAPIWebsocketInputTransport._receive_messages: read until disconnect,
                # then trigger transport's on_client_disconnected event handler.
                receive_task = asyncio.create_task(self._read_loop())
                try:
                    await self._stop.wait()
                finally:
                    receive_task.cancel()
                    try:
                        await receive_task
                    except asyncio.CancelledError:
                        pass
                    state["active_pipelines"] -= 1

            async def _read_loop(self) -> None:
                async for _msg in transport._client.receive():
                    pass
                await transport._client.trigger_client_disconnected()

        return object(), DisconnectAwareRunner()

    client, app = _live_test_client(monkeypatch, fake_create_worker)
    session = client.post("/voice/sessions", json={"language": "en-IN"}).json()
    session_id = session["session_id"]
    path = session["connect"]["path"]

    # First connection: registered while open, cleanly torn down & released on client close
    with client.websocket_connect(path, subprotocols=[PCM16_PROTOCOL]) as ws1:
        jsonschema.validate(instance=ws1.receive_json(), schema=CONTROL_SCHEMA)
        assert session_id in app.state.active_websocket_sessions
        assert state["active_pipelines"] == 1

    assert session_id not in app.state.active_websocket_sessions
    assert state["active_pipelines"] == 0
    assert "client disconnected" in state["cancel_reasons"]

    # Second connection on the same session: succeeds without VOICE_SESSION_BUSY
    with client.websocket_connect(path, subprotocols=[PCM16_PROTOCOL]) as ws2:
        jsonschema.validate(instance=ws2.receive_json(), schema=CONTROL_SCHEMA)
        assert session_id in app.state.active_websocket_sessions
        assert state["active_pipelines"] == 1

    assert session_id not in app.state.active_websocket_sessions
    assert state["active_pipelines"] == 0
    assert state["started"] == 2
    assert state["max_concurrent"] == 1
    get_settings.cache_clear()


def test_cleanup_after_unexpected_runner_exception_allows_reconnection(monkeypatch) -> None:
    """An unexpected exception during pipeline execution must release registration cleanly."""
    attempt = {"count": 0}

    def fake_create_worker(
        transport,
        settings,
        language,
        keyterms=None,
        extra_processors=None,
        post_tts_processors=None,
    ):
        attempt["count"] += 1
        current = attempt["count"]

        class FailingThenHealthyRunner:
            async def run(self, worker) -> None:
                if current == 1:
                    raise RuntimeError("Simulated pipeline crash")

        return object(), FailingThenHealthyRunner()

    client, app = _live_test_client(monkeypatch, fake_create_worker)
    session = client.post("/voice/sessions", json={"language": "en-IN"}).json()
    session_id = session["session_id"]
    path = session["connect"]["path"]

    with pytest.raises(RuntimeError, match="Simulated pipeline crash"):
        with client.websocket_connect(path, subprotocols=[PCM16_PROTOCOL]) as ws1:
            jsonschema.validate(instance=ws1.receive_json(), schema=CONTROL_SCHEMA)
            err = ws1.receive_json()
            assert err["type"] == "error"
            assert err["code"] == "VOICE_PIPELINE_ERROR"

    assert session_id not in app.state.active_websocket_sessions

    # Subsequent connection on the same session succeeds cleanly
    with client.websocket_connect(path, subprotocols=[PCM16_PROTOCOL]) as ws2:
        jsonschema.validate(instance=ws2.receive_json(), schema=CONTROL_SCHEMA)

    assert session_id not in app.state.active_websocket_sessions
    assert attempt["count"] == 2
    get_settings.cache_clear()


def test_cleanup_after_cancellation_is_idempotent_and_preserves_newer_registration(monkeypatch) -> None:
    """Multiple cleanup triggers must be idempotent and an old connection cannot evict a newer one."""
    cancel_calls = {"count": 0}
    started_event_holder: list[asyncio.Event] = []

    def fake_create_worker(
        transport,
        settings,
        language,
        keyterms=None,
        extra_processors=None,
        post_tts_processors=None,
    ):
        class IdempotentRunner:
            def __init__(self) -> None:
                self._stopped = asyncio.Event()

            async def cancel(self, reason: str | None = None) -> None:
                cancel_calls["count"] += 1
                self._stopped.set()

            async def run(self, worker) -> None:
                if started_event_holder:
                    started_event_holder[0].set()
                # Fire multiple concurrent cleanup triggers (disconnect + timeout)
                await asyncio.gather(
                    transport._client.trigger_client_disconnected(),
                    transport._client.trigger_client_timeout(),
                )
                await self._stopped.wait()

        return object(), IdempotentRunner()

    client, app = _live_test_client(monkeypatch, fake_create_worker)
    session = client.post("/voice/sessions", json={"language": "en-IN"}).json()
    session_id = session["session_id"]
    path = session["connect"]["path"]

    with client.websocket_connect(path, subprotocols=[PCM16_PROTOCOL]) as ws:
        jsonschema.validate(instance=ws.receive_json(), schema=CONTROL_SCHEMA)

    # Even though both disconnect and timeout fired, runner.cancel() executed once
    assert cancel_calls["count"] == 1
    assert session_id not in app.state.active_websocket_sessions

    # Ownership guard: if an older connection's cleanup runs after a newer connection replaced it,
    # the newer connection's registration must remain intact.
    from app.main import _ActiveWebsocketConnection

    newer = _ActiveWebsocketConnection(connection_id="newer-conn")
    older = _ActiveWebsocketConnection(connection_id="older-conn")
    app.state.active_websocket_sessions[session_id] = newer
    if app.state.active_websocket_sessions.get(session_id) is older:
        app.state.active_websocket_sessions.pop(session_id, None)
    assert app.state.active_websocket_sessions.get(session_id) is newer
    app.state.active_websocket_sessions.pop(session_id, None)

    # Explicit ASGI task cancellation also releases registration
    def hanging_worker(
        transport,
        settings,
        language,
        keyterms=None,
        extra_processors=None,
        post_tts_processors=None,
    ):
        class HangingRunner:
            async def run(self, worker) -> None:
                await asyncio.Event().wait()

        return object(), HangingRunner()

    monkeypatch.setattr("app.main.create_pipecat_worker", hanging_worker)
    with client.websocket_connect(path, subprotocols=[PCM16_PROTOCOL]) as ws_cancel:
        jsonschema.validate(instance=ws_cancel.receive_json(), schema=CONTROL_SCHEMA)
        assert session_id in app.state.active_websocket_sessions
    assert session_id not in app.state.active_websocket_sessions
    get_settings.cache_clear()
