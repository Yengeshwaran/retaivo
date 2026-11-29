"""Tests for services/voice health, keyless demo sessions, router, SSE schema, and pipeline spec."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import jsonschema

from app.agent.intents import Intent
from app.agent.router import route_utterance
from app.agent.speakable import rupees_to_speakable
from app.config import get_settings
from app.main import create_app
from app.pipeline import build_pipeline_config
from app.tools.api_client import BusinessApiClient


UI_EVENT_SCHEMA = json.loads(
    (Path(__file__).resolve().parents[3] / "contracts" / "ui-events.schema.json").read_text(encoding="utf-8")
)


def test_voice_health_and_keyless_session(monkeypatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "auto")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.delenv("CARTESIA_API_KEY", raising=False)
    get_settings.cache_clear()

    client = TestClient(create_app())
    health = client.get("/voice/health")
    assert health.status_code == 200
    assert health.json() == {
        "status": "ok",
        "demo_mode": True,
        "transport": "none",
        "providers": {
            "sarvam_stt": False,
            "sarvam_tts": False,
            "sarvam_llm": False,
            "cartesia_tts": False,
        },
    }

    session = client.post("/voice/sessions", json={"language": "ta-IN"})
    assert session.status_code == 201
    data = session.json()
    assert data["session_id"].startswith("vs_")
    assert data["demo_mode"] is True
    assert data["transport"] == "none"


def test_typed_fallback_emits_valid_sse_events(monkeypatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "auto")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    get_settings.cache_clear()

    def _mock_api(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-Shop-Id"] == "shop_demo"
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

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_api))
    api_client = BusinessApiClient(get_settings(), client=mock_http)
    app = create_app(api_client=api_client)

    client = TestClient(app)
    session_id = client.post("/voice/sessions", json={"language": "en-IN"}).json()["session_id"]

    res = client.post(f"/voice/sessions/{session_id}/text", json={"text": "How much does Ramesh Kumar owe?"})
    assert res.status_code == 202
    assert res.json()["intent"] == "customer_balance"

    history = app.state.event_bus._history[session_id]
    assert any(evt["type"] == "assistant_text" and "four hundred rupees" in evt["data"]["text"] for evt in history)
    assert any(evt["type"] == "card" and evt["data"]["payload"]["balance_paise"] == 40000 for evt in history)
    for evt in history:
        jsonschema.validate(instance=evt, schema=UI_EVENT_SCHEMA)


def test_pipeline_spec_and_router_rules() -> None:
    cfg = build_pipeline_config(get_settings(), language="ta-IN", keyterms=["Fortune oil"] * 60)
    assert cfg["worker_api"] == ("PipelineWorker", "WorkerRunner")
    assert cfg["stt_kwargs"]["settings"]["model"] == "saaras:v4"
    assert cfg["stt_kwargs"]["settings"]["language"] is None
    assert cfg["stt_kwargs"]["endpointing"] == "vad"
    assert cfg["stt_kwargs"]["sample_rate"] == 16000
    assert len(cfg["stt_kwargs"]["keyterms"]) == 50
    assert cfg["tts_kwargs"]["settings"]["model"] == "bulbul:v4-flash"
    assert cfg["tts_kwargs"]["settings"]["min_buffer_size"] == 30
    assert cfg["turn_strategy"]["class"] == "MinWordsUserTurnStartStrategy"
    assert cfg["spec"].use_silero_vad is False

    assert route_utterance("रमेश का बाकी कितना है?").intent == Intent.CUSTOMER_BALANCE
    assert route_utterance("ரமேஷ் எவ்வளவு பாக்கி?").intent == Intent.CUSTOMER_BALANCE
    assert route_utterance("Start Saravana delivery").intent == Intent.START_RECEIVING
    assert rupees_to_speakable(40000, "en-IN") == "four hundred rupees"

