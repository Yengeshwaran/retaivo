"""Tests for services/voice health, keyless demo sessions, router, SSE schema, and full intent orchestration."""

import json
from pathlib import Path
import uuid

from fastapi.testclient import TestClient
import httpx
import jsonschema
import pytest

from app.agent.intents import Intent
from app.agent.router import load_templates, route_utterance
from app.agent.speakable import rupees_to_speakable
from app.config import SUPPORTED_LANGUAGES, get_settings
from app.main import create_app
from app.pipeline import build_pipeline_config
from app.tools.api_client import BusinessApiClient


REPO_ROOT = Path(__file__).resolve().parents[3]
UI_EVENT_SCHEMA = json.loads(
    (REPO_ROOT / "contracts" / "ui-events.schema.json").read_text(encoding="utf-8")
)
UTTERANCES_30 = json.loads(
    (REPO_ROOT / "samples" / "utterances" / "utterances_30.json").read_text(encoding="utf-8")
)


def _validate_events(events: list[dict]) -> None:
    for evt in events:
        jsonschema.validate(instance=evt, schema=UI_EVENT_SCHEMA)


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
    assert data["connect"] is None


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
    _validate_events(history)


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


def test_utterances_30_intent_and_slots() -> None:
    for item in UTTERANCES_30:
        decision = route_utterance(item["text"])
        assert decision.intent.value == item["expected_intent"], f"Failed intent for {item['id']}: {item['text']}"
        expected_slots = item.get("slots", {})
        if "name" in expected_slots:
            assert decision.slots.get("name", "").lower() == expected_slots["name"].lower()
        if "supplier" in expected_slots:
            assert decision.slots.get("supplier", "").lower() == expected_slots["supplier"].lower()
        if "product" in expected_slots:
            assert decision.slots.get("product", "").lower() == expected_slots["product"].lower()
        if "items" in expected_slots:
            got_items = decision.slots.get("items", [])
            assert len(got_items) == len(expected_slots["items"])
            for got, exp in zip(got_items, expected_slots["items"], strict=True):
                assert got["product"].lower() == exp["product"].lower()
                assert got["accepted"] == exp["accepted"]
                assert got["damaged"] == exp["damaged"]
        if "qty" in expected_slots:
            assert decision.slots.get("qty") == expected_slots["qty"]


def test_telugu_and_kannada_routing_and_templates() -> None:
    for lang in SUPPORTED_LANGUAGES:
        tpl = load_templates(lang)
        assert "receiving_started" in tpl
        assert "claim_confirmed" in tpl
        assert "₹" not in tpl["customer_balance"]

    assert route_utterance("రమేష్ ఎంత బాకీ ఉంది?").intent == Intent.CUSTOMER_BALANCE
    assert route_utterance("శరవణ డెలివరీ ప్రారంభించు").intent == Intent.START_RECEIVING
    assert route_utterance("ఫార్చ్యూన్ ఆయిల్ 10 వచ్చింది, సర్ఫ్ 8 మంచిది 2 డ్యామేజ్").intent == Intent.RECORD_RECEIVED
    assert route_utterance("తేడా ఏమిటి?").intent == Intent.SHOW_RECONCILIATION
    assert route_utterance("సప్లయర్ రిపోర్ట్ తయారు చేయి").intent == Intent.PROPOSE_CLAIM
    assert route_utterance("అవును ఆమోదించు").intent == Intent.CONFIRM
    assert route_utterance("వద్దు డ్రాఫ్ట్ ఉంచు").intent == Intent.REJECT
    assert route_utterance("ఆపు").intent == Intent.STOP

    assert route_utterance("ರಮೇಶ್ ಎಷ್ಟು ಬಾಕಿ ಇದೆ?").intent == Intent.CUSTOMER_BALANCE
    assert route_utterance("ಶರವಣ ಡೆಲಿವರಿ ಪ್ರಾರಂಭಿಸಿ").intent == Intent.START_RECEIVING
    assert route_utterance("ಫಾರ್ಚೂನ್ ಆಯಿಲ್ 10 ಬಂದಿದೆ, ಸರ್ಫ್ 8 ಒಳ್ಳೆಯದು 2 ಡ್ಯಾಮೇಜ್").intent == Intent.RECORD_RECEIVED
    assert route_utterance("ವ್ಯತ್ಯಾಸ ಏನು?").intent == Intent.SHOW_RECONCILIATION
    assert route_utterance("ಸಪ್ಲೈಯರ್ ರಿಪೋರ್ಟ್ ತಯಾರಿಸಿ").intent == Intent.PROPOSE_CLAIM
    assert route_utterance("ಹೌದು ಒಪ್ಪಿಗೆ").intent == Intent.CONFIRM
    assert route_utterance("ಬೇಡ ಡ್ರಾಫ್ಟ್ ಇಡಿ").intent == Intent.REJECT
    assert route_utterance("ನಿಲ್ಲಿಸು").intent == Intent.STOP


def test_full_receiving_reconciliation_and_claim_flow(monkeypatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "auto")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    get_settings.cache_clear()

    recorded_requests: list[tuple[str, str, dict | None]] = []

    def _mock_api(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-Shop-Id"] == "shop_demo"
        if request.method == "POST":
            # Validate UUID Idempotency-Key on every mutation
            uuid.UUID(request.headers["Idempotency-Key"])

        body = json.loads(request.content.decode("utf-8")) if request.content else None
        recorded_requests.append((request.method, request.url.path, body))

        if request.url.path == "/api/v1/customers/balance":
            return httpx.Response(
                409,
                json={
                    "error": {
                        "code": "AMBIGUOUS_CUSTOMER",
                        "message": "Two customers match 'ramesh'.",
                        "details": {
                            "candidates": [
                                {"id": "cus_61", "name": "Ramesh Kumar", "locality": "Anna Nagar"},
                                {"id": "cus_62", "name": "Ramesh Babu", "locality": "T Nagar"},
                            ]
                        },
                    }
                },
            )
        if request.url.path == "/api/v1/suppliers/resolve":
            return httpx.Response(
                200,
                json={
                    "query": request.url.params.get("q", ""),
                    "candidates": [{"supplier_id": "sup_01", "name": "Saravana Traders", "score": 96}],
                },
            )
        if request.url.path == "/api/v1/receiving-sessions":
            return httpx.Response(
                201,
                json={
                    "id": "rcv_01",
                    "shop_id": "shop_demo",
                    "supplier": {"id": "sup_01", "name": "Saravana Traders"},
                    "po_id": "po_01",
                    "mode": "three_way",
                    "status": "open",
                    "source": "voice",
                },
            )
        if request.url.path == "/api/v1/products/resolve":
            q = request.url.params.get("q", "").lower()
            if "ambiguous" in q:
                return httpx.Response(
                    200,
                    json={
                        "query": q,
                        "normalized": q,
                        "candidates": [
                            {"product_id": "prd_07", "name": "Fortune Sunlite Refined Oil 1 L", "score": 93},
                            {"product_id": "prd_08", "name": "Fortune Sunlite Refined Oil 5 L", "score": 84},
                        ],
                        "decision": "ASK",
                    },
                )
            if "fortune" in q:
                return httpx.Response(
                    200,
                    json={
                        "query": q,
                        "normalized": q,
                        "candidates": [
                            {"product_id": "prd_07", "name": "Fortune Sunlite Refined Oil 1 L", "score": 98}
                        ],
                        "decision": "AUTO",
                    },
                )
            return httpx.Response(
                200,
                json={
                    "query": q,
                    "normalized": q,
                    "candidates": [{"product_id": "prd_12", "name": "Surf Excel 1 kg", "score": 95}],
                    "decision": "AUTO",
                },
            )
        if request.url.path == "/api/v1/price-history":
            return httpx.Response(
                200,
                json={
                    "supplier_id": "sup_01",
                    "product_id": "prd_07",
                    "entries": [{"rate_paise": 9600, "date": "2026-11-15", "source": "owner_approved"}],
                },
            )
        if request.url.path == "/api/v1/receiving-sessions/rcv_01/received":
            return httpx.Response(
                200,
                json={
                    "session_id": "rcv_01",
                    "recorded": len((body or {}).get("items", [])),
                    "status": "awaiting_confirmation",
                    "readback": [
                        {"product": "Fortune Sunlite Refined Oil 1 L", "accepted": 10, "damaged": 0, "unit": "bottle"},
                        {"product": "Surf Excel 1 kg", "accepted": 8, "damaged": 2, "unit": "pack"},
                    ],
                },
            )
        if request.url.path == "/api/v1/receiving-sessions/rcv_01/reconciliation":
            return httpx.Response(
                200,
                json={
                    "session_id": "rcv_01",
                    "mode": "three_way",
                    "reference": {"po_id": "po_01", "history": "owner_approved"},
                    "rows": [],
                    "totals": {
                        "potential_shortage_paise": 20000,
                        "potential_damage_paise": 20000,
                        "potential_rate_variance_paise": 4800,
                    },
                    "disclaimer": "Potential discrepancies for owner review. Not proof of supplier liability.",
                },
            )
        if request.url.path == "/api/v1/receiving-sessions/rcv_01/propose-claim":
            return httpx.Response(
                201,
                json={
                    "claim": {"id": "clm_01", "status": "draft", "total_potential_paise": 44800},
                    "pending_action": {
                        "id": "act_01",
                        "kind": "approve_claim",
                        "status": "pending",
                        "readback": "Report for Saravana Traders: potential discrepancy draft. Approve claim draft?",
                    },
                },
            )
        if request.url.path == "/api/v1/pending-actions/act_01/confirm":
            return httpx.Response(
                200,
                json={
                    "action": {"id": "act_01", "status": "confirmed"},
                    "claim": {"id": "clm_01", "status": "approved", "pdf_url": "/api/v1/claims/clm_01/pdf"},
                    "session": {"id": "rcv_01", "status": "closed"},
                    "audit_id": "aud_09",
                },
            )
        if request.url.path == "/api/v1/pending-actions/act_01/reject":
            return httpx.Response(200, json={"action": {"id": "act_01", "status": "rejected"}})
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "not found"}})

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_api))
    api_client = BusinessApiClient(get_settings(), client=mock_http)
    app = create_app(api_client=api_client)
    client = TestClient(app)

    session_id = client.post("/voice/sessions", json={"language": "en-IN"}).json()["session_id"]

    # 1. Customer ambiguity -> clarification
    res = client.post(f"/voice/sessions/{session_id}/text", json={"text": "How much does Ramesh owe?"})
    assert res.status_code == 202
    assert res.json()["intent"] == "customer_balance"

    # 2. Price history -> card + speakable rupees
    res = client.post(f"/voice/sessions/{session_id}/text", json={"text": "Last rate of Fortune oil from Saravana?"})
    assert res.status_code == 202
    assert res.json()["intent"] == "price_history"

    # 3. Start receiving -> stores receiving_session_id
    res = client.post(f"/voice/sessions/{session_id}/text", json={"text": "Start Saravana delivery"})
    assert res.status_code == 202
    assert res.json()["intent"] == "start_receiving"
    assert app.state.sessions[session_id].receiving_session_id == "rcv_01"

    # 4. Ambiguous product -> clarification, no POST /received
    pre_post_count = sum(1 for m, p, _ in recorded_requests if m == "POST" and p.endswith("/received"))
    res = client.post(f"/voice/sessions/{session_id}/text", json={"text": "ambiguous oil 5 received"})
    assert res.status_code == 202
    assert res.json()["intent"] == "record_received"
    post_count = sum(1 for m, p, _ in recorded_requests if m == "POST" and p.endswith("/received"))
    assert post_count == pre_post_count

    # 5. Clear AUTO products -> posts /received
    res = client.post(
        f"/voice/sessions/{session_id}/text",
        json={"text": "Fortune oil 10 received, detergent 8 good 2 damaged"},
    )
    assert res.status_code == 202
    assert res.json()["intent"] == "record_received"
    assert any(m == "POST" and p == "/api/v1/receiving-sessions/rcv_01/received" for m, p, _ in recorded_requests)

    # 6. Correct last quantity
    res = client.post(f"/voice/sessions/{session_id}/text", json={"text": "No, 9 not 10"})
    assert res.status_code == 202
    assert res.json()["intent"] == "correct"

    # 7. Reconciliation -> cautious wording + card
    res = client.post(f"/voice/sessions/{session_id}/text", json={"text": "What is the difference?"})
    assert res.status_code == 202
    assert res.json()["intent"] == "show_reconciliation"

    # 8. Propose claim -> confirmation_request + pending_action_id
    res = client.post(f"/voice/sessions/{session_id}/text", json={"text": "Prepare the supplier report"})
    assert res.status_code == 202
    assert res.json()["intent"] == "propose_claim"
    assert app.state.sessions[session_id].pending_action_id == "act_01"

    # 9. Confirm -> claim_ready card with pdf_url
    res = client.post(f"/voice/sessions/{session_id}/text", json={"text": "Yes approve"})
    assert res.status_code == 202
    assert res.json()["intent"] == "confirm"
    assert app.state.sessions[session_id].pending_action_id is None

    # 10. Propose again and Reject
    client.post(f"/voice/sessions/{session_id}/text", json={"text": "Prepare the supplier report"})
    assert app.state.sessions[session_id].pending_action_id == "act_01"
    res = client.post(f"/voice/sessions/{session_id}/text", json={"text": "No keep as draft"})
    assert res.status_code == 202
    assert res.json()["intent"] == "reject"
    assert app.state.sessions[session_id].pending_action_id is None

    history = app.state.event_bus._history[session_id]
    _validate_events(history)

    assert any(e["type"] == "clarification" and e["data"]["slot"] == "customer" for e in history)
    assert any(e["type"] == "clarification" and e["data"]["slot"] == "product" for e in history)
    assert any(e["type"] == "card" and e["data"]["card"] == "price_history" for e in history)
    assert any(
        e["type"] == "assistant_text" and "ninety six rupees" in e["data"]["text"]
        for e in history
    )
    assert any(e["type"] == "card" and e["data"]["card"] == "reconciliation" for e in history)
    assert any(
        e["type"] == "assistant_text" and "potential" in e["data"]["text"].lower()
        for e in history
    )
    assert any(
        e["type"] == "confirmation_request"
        and e["data"]["action_id"] == "act_01"
        and e["data"]["expires_in_s"] == 60
        for e in history
    )
    assert any(
        e["type"] == "card"
        and e["data"]["card"] == "claim_ready"
        and e["data"]["payload"]["claim"]["pdf_url"] == "/api/v1/claims/clm_01/pdf"
        for e in history
    )


def test_websocket_rejected_in_demo_mode(monkeypatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "auto")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    get_settings.cache_clear()

    client = TestClient(create_app())
    session_id = client.post("/voice/sessions", json={"language": "en-IN"}).json()["session_id"]

    with pytest.raises(Exception):
        with client.websocket_connect(f"/voice/sessions/{session_id}/ws"):
            pass


def test_websocket_live_mode_routes_transcripts_and_keyterms(monkeypatch) -> None:
    import sys
    import types

    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    get_settings.cache_clear()

    # Provide lightweight stub modules for pipecat frames/transport in offline unit test
    frames_mod = types.ModuleType("pipecat.frames.frames")

    class Frame:
        pass

    class InterimTranscriptionFrame(Frame):
        def __init__(self, text: str) -> None:
            self.text = text

    class TranscriptionFrame(Frame):
        def __init__(self, text: str, language: str = "en-IN") -> None:
            self.text = text
            self.language = language

    class TTSSpeakFrame(Frame):
        def __init__(self, text: str) -> None:
            self.text = text

    frames_mod.Frame = Frame
    frames_mod.InterimTranscriptionFrame = InterimTranscriptionFrame
    frames_mod.TranscriptionFrame = TranscriptionFrame
    frames_mod.TTSSpeakFrame = TTSSpeakFrame

    proc_mod = types.ModuleType("pipecat.processors.frame_processor")

    class FrameDirection:
        DOWNSTREAM = "downstream"

    class FrameProcessor:
        def __init__(self) -> None:
            self.pushed: list[tuple[object, object]] = []

        async def process_frame(self, frame: object, direction: object) -> None:
            pass

        async def push_frame(self, frame: object, direction: object) -> None:
            self.pushed.append((frame, direction))

    proc_mod.FrameDirection = FrameDirection
    proc_mod.FrameProcessor = FrameProcessor

    ws_mod = types.ModuleType("pipecat.transports.websocket.fastapi")

    class FastAPIWebsocketParams:
        def __init__(self, **kwargs: object) -> None:
            self.kwargs = kwargs

    class FastAPIWebsocketTransport:
        def __init__(self, websocket: object, params: object) -> None:
            self.websocket = websocket
            self.params = params

    ws_mod.FastAPIWebsocketParams = FastAPIWebsocketParams
    ws_mod.FastAPIWebsocketTransport = FastAPIWebsocketTransport

    for name, mod in [
        ("pipecat", types.ModuleType("pipecat")),
        ("pipecat.frames", types.ModuleType("pipecat.frames")),
        ("pipecat.frames.frames", frames_mod),
        ("pipecat.processors", types.ModuleType("pipecat.processors")),
        ("pipecat.processors.frame_processor", proc_mod),
        ("pipecat.transports", types.ModuleType("pipecat.transports")),
        ("pipecat.transports.websocket", types.ModuleType("pipecat.transports.websocket")),
        ("pipecat.transports.websocket.fastapi", ws_mod),
    ]:
        monkeypatch.setitem(sys.modules, name, mod)

    captured: dict[str, object] = {}

    class FakeRunner:
        async def run(self, worker: object) -> None:
            bridge = captured["extra_processors"][0]  # type: ignore[index]
            await bridge.process_frame(InterimTranscriptionFrame("Ramesh"), FrameDirection.DOWNSTREAM)
            await bridge.process_frame(
                TranscriptionFrame("How much does Ramesh Kumar owe?", language="en-IN"),
                FrameDirection.DOWNSTREAM,
            )

    def fake_create_pipecat_worker(transport, settings, language, keyterms=None, extra_processors=None):
        captured["keyterms"] = keyterms
        captured["language"] = language
        captured["extra_processors"] = extra_processors
        return object(), FakeRunner()

    monkeypatch.setattr("app.main.create_pipecat_worker", fake_create_pipecat_worker)

    def _mock_api(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/voice/keyterms":
            return httpx.Response(200, json={"keyterms": ["Fortune Sunlite oil", "Ramesh Kumar"]})
        if request.url.path == "/api/v1/customers/balance":
            return httpx.Response(
                200,
                json={
                    "customer": {"id": "cus_61", "name": "Ramesh Kumar", "locality": "Anna Nagar"},
                    "balance_paise": 40000,
                    "entries": [],
                },
            )
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "not found"}})

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_api))
    api_client = BusinessApiClient(get_settings(), client=mock_http)
    app = create_app(api_client=api_client)
    client = TestClient(app)

    sess = client.post("/voice/sessions", json={"language": "en-IN"}).json()
    assert sess["transport"] == "websocket"
    assert sess["demo_mode"] is False
    session_id = sess["session_id"]

    with client.websocket_connect(f"/voice/sessions/{session_id}/ws"):
        pass

    assert captured["keyterms"] == ["Fortune Sunlite oil", "Ramesh Kumar"]
    history = app.state.event_bus._history[session_id]
    assert any(e["type"] == "transcript_partial" and e["data"]["text"] == "Ramesh" for e in history)
    assert any(e["type"] == "transcript_final" and "Ramesh Kumar" in e["data"]["text"] for e in history)
    assert any(e["type"] == "assistant_text" and "four hundred rupees" in e["data"]["text"] for e in history)
    assert any(e["type"] == "metrics" for e in history)
    _validate_events(history)


def test_language_switch_and_session_delete(monkeypatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "auto")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    get_settings.cache_clear()

    client = TestClient(create_app())
    session_id = client.post("/voice/sessions", json={"language": "ta-IN"}).json()["session_id"]

    res = client.post(f"/voice/sessions/{session_id}/language", json={"language": "kn-IN"})
    assert res.status_code == 200
    assert res.json() == {"session_id": session_id, "language": "kn-IN"}

    del_res = client.delete(f"/voice/sessions/{session_id}")
    assert del_res.status_code == 204
    assert client.post(f"/voice/sessions/{session_id}/language", json={"language": "en-IN"}).status_code == 404

