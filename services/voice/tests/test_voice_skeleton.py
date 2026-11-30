"""Tests for services/voice health, keyless demo sessions, router, SSE schema, and pipeline spec."""

import json
import asyncio
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import jsonschema

from app.agent.intents import Intent
from app.agent.router import route_utterance
from app.agent.speakable import rupees_to_speakable
from app.config import Settings, get_settings
from app.main import _is_quota_error, create_app, pipeline_error_payload
from app.pipeline import build_pipeline_config, create_pipecat_worker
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
    assert cfg["tts_kwargs"]["settings"]["voice"] == "gokul_ta_narration"
    assert "voice_id" not in cfg["tts_kwargs"]["settings"]
    assert cfg["tts_kwargs"]["settings"]["min_buffer_size"] == 30
    assert cfg["turn_strategy"]["class"] == "ExternalUserTurnStrategies"
    assert cfg["spec"].use_silero_vad is False

    balance_utterances = (
        "How much does Ramesh Kumar owe?",
        "Ramesh Kumar का बाकी कितना है?",
        "Ramesh Kumar பாக்கி எவ்வளவு?",
        "Ramesh Kumar బాకీ ఎంత?",
        "Ramesh Kumar ಬಾಕಿ ಎಷ್ಟು?",
    )
    for utterance in balance_utterances:
        decision = route_utterance(utterance)
        assert decision.intent == Intent.CUSTOMER_BALANCE
        assert decision.slots["name"] == "Ramesh Kumar"

    natural_balance_cases = (
        ("What is Ramesh's outstanding balance?", "Ramesh"),
        ("What is Ramesh Kumar's outstanding balance?", "Ramesh Kumar"),
        ("What's Lakshmi Narayanan's balance?", "Lakshmi Narayanan"),
        ("Tell me Suresh G's pending balance please", "Suresh G"),
        ("Check Ramesh Babu due balance", "Ramesh Babu"),
        ("What is the balance?", ""),
    )
    for utterance, expected_name in natural_balance_cases:
        decision = route_utterance(utterance)
        assert decision.intent == Intent.CUSTOMER_BALANCE
        assert decision.slots["name"] == expected_name

    assert route_utterance("Start Saravana delivery").intent == Intent.START_RECEIVING
    assert rupees_to_speakable(40000, "en-IN") == "four hundred rupees"


def test_natural_outstanding_balance_query_handles_ambiguity_and_exact_lookup(monkeypatch) -> None:
    """Verify 'What is Ramesh's outstanding balance?' extracts 'Ramesh' and surfaces 409 clarification."""
    monkeypatch.setenv("DEMO_MODE", "auto")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    get_settings.cache_clear()
    seen_queries: list[str] = []

    def _mock_api(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/customers/balance":
            name = request.url.params.get("name", "")
            seen_queries.append(name)
            if name.lower() == "ramesh":
                return httpx.Response(
                    409,
                    json={
                        "error": {
                            "code": "AMBIGUOUS_CUSTOMER",
                            "message": "Multiple customers match 'Ramesh'.",
                            "details": {
                                "candidates": [
                                    {"id": "cus_61", "name": "Ramesh Kumar", "locality": "Anna Nagar"},
                                    {"id": "cus_62", "name": "Ramesh Babu", "locality": "T Nagar"},
                                ]
                            },
                        }
                    },
                )
            if name.lower() == "ramesh kumar":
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

    ambig_res = client.post(
        f"/voice/sessions/{session_id}/text",
        json={"text": "What is Ramesh's outstanding balance?"},
    )
    assert ambig_res.status_code == 202
    assert seen_queries == ["Ramesh"]
    history = app.state.event_bus._history[session_id]
    clarifications = [evt for evt in history if evt["type"] == "clarification"]
    assert len(clarifications) == 1
    assert [opt["id"] for opt in clarifications[0]["data"]["options"]] == ["cus_61", "cus_62"]

    exact_res = client.post(
        f"/voice/sessions/{session_id}/text",
        json={"text": "What is Ramesh Kumar's outstanding balance?"},
    )
    assert exact_res.status_code == 202
    assert seen_queries == ["Ramesh", "Ramesh Kumar"]
    cards = [evt for evt in app.state.event_bus._history[session_id] if evt["type"] == "card"]
    assert len(cards) == 1
    assert cards[0]["data"]["payload"]["customer"]["id"] == "cus_61"
    assert cards[0]["data"]["payload"]["balance_paise"] == 40000

    # Empty-name balance query does not fabricate "Ramesh"
    empty_res = client.post(
        f"/voice/sessions/{session_id}/text",
        json={"text": "What is the outstanding balance?"},
    )
    assert empty_res.status_code == 202
    assert seen_queries == ["Ramesh", "Ramesh Kumar"]
    last_assistant = [
        evt for evt in app.state.event_bus._history[session_id] if evt["type"] == "assistant_text"
    ][-1]
    assert "could not find" in last_assistant["data"]["text"].lower()


def test_multilingual_balance_and_product_routing_all_five_languages() -> None:
    """Verify deterministic routing & extraction for all 5 languages + codemix phrases."""
    balance_cases = (
        # English
        ("Ramesh balance.", "Ramesh"),
        ("What is Ramesh Kumar's outstanding balance?", "Ramesh Kumar"),
        ("How much does Lakshmi owe?", "Lakshmi"),
        # Tamil + mixed
        ("ரமேஷ் பாக்கி எவ்வளவு?", "ரமேஷ்"),
        ("ரமேஷ் குமாரின் நிலுவைத் தொகை என்ன?", "ரமேஷ் குமார்"),
        ("Ramesh-இன் balance எவ்வளவு?", "Ramesh"),
        # Hindi
        ("रमेश का बकाया कितना है?", "रमेश"),
        ("रमेश कुमार का बैलेंस बताओ।", "रमेश कुमार"),
        ("लक्ष्मी पर कितना बकाया है?", "लक्ष्मी"),
        # Telugu
        ("రమేష్ బాకీ ఎంత?", "రమేష్"),
        ("రమేష్ కుమార్ బాకీ ఎంత ఉంది?", "రమేష్ కుమార్"),
        # Kannada
        ("ರಮೇಶ್ ಬಾಕಿ ಎಷ್ಟು?", "ರಮೇಶ್"),
        ("ರಮೇಶ್ ಕುಮಾರ್ ಬಾಕಿ ಎಷ್ಟು ಇದೆ?", "ರಮೇಶ್ ಕುಮಾರ್"),
    )
    for utterance, expected_name in balance_cases:
        decision = route_utterance(utterance)
        assert decision.intent == Intent.CUSTOMER_BALANCE, f"Failed intent for {utterance!r}"
        assert decision.slots["name"] == expected_name, f"Got {decision.slots['name']!r} for {utterance!r}"

    product_cases = (
        ("What is the price of fortune oil?", "fortune oil"),
        ("ஃபார்ச்சூன் ஆயில் விலை என்ன?", "ஃபார்ச்சூன் ஆயில்"),
        ("आशीर्वाद आटा का रेट बताओ", "आशीर्वाद आटा"),
    )
    for utterance, expected_query in product_cases:
        decision = route_utterance(utterance)
        assert decision.intent == Intent.PRICE_HISTORY
        assert decision.slots["query"] == expected_query


def test_sarvam_llm_fallback_validates_schema_and_handles_failures() -> None:
    """Verify optional Sarvam LLM fallback returns structured RouteDecision or None safely."""
    from app.agent.llm_extractor import extract_intent_with_sarvam_llm

    live_settings = Settings(demo_mode="false", sarvam_api_key="test-key")
    demo_settings = Settings(demo_mode="true", sarvam_api_key=None)

    # Demo mode never calls external LLM
    assert asyncio.run(extract_intent_with_sarvam_llm("anything", "en-IN", demo_settings)) is None

    # Valid JSON response from Sarvam LLM
    def _ok_llm(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"intent":"customer_balance","customer_name":"Ramesh Kumar","product_query":""}'
                        }
                    }
                ]
            },
        )

    ok_client = httpx.AsyncClient(transport=httpx.MockTransport(_ok_llm))
    decision = asyncio.run(
        extract_intent_with_sarvam_llm("Does Ramesh Kumar still need to give money?", "en-IN", live_settings, client=ok_client)
    )
    assert decision is not None
    assert decision.intent == Intent.CUSTOMER_BALANCE
    assert decision.slots["name"] == "Ramesh Kumar"
    assert decision.source == "sarvam_llm"

    # Malformed or invalid-intent JSON safely returns None
    def _bad_llm(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"intent":"delete_database","customer_name":"x"}'}}]},
        )

    bad_client = httpx.AsyncClient(transport=httpx.MockTransport(_bad_llm))
    assert (
        asyncio.run(extract_intent_with_sarvam_llm("weird phrase", "ta-IN", live_settings, client=bad_client))
        is None
    )


def test_product_lookup_workflow_via_voice_text(monkeypatch) -> None:
    """Verify product lookup intent resolves against /api/v1/products/resolve in Tamil/English."""
    monkeypatch.setenv("DEMO_MODE", "auto")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    get_settings.cache_clear()

    def _mock_api(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/products/resolve":
            return httpx.Response(
                200,
                json={
                    "query": request.url.params.get("q", ""),
                    "decision": "AUTO",
                    "candidates": [
                        {
                            "product_id": "prd_07",
                            "name": "Fortune Sunlite Refined Oil 1 L",
                            "score": 100,
                            "matched_alias": "ஃபார்ச்சூன் ஆயில்",
                        }
                    ],
                },
            )
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "not found"}})

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_api))
    app = create_app(api_client=BusinessApiClient(get_settings(), client=mock_http))
    client = TestClient(app)
    session_id = client.post("/voice/sessions", json={"language": "ta-IN"}).json()["session_id"]

    res = client.post(
        f"/voice/sessions/{session_id}/text",
        json={"text": "ஃபார்ச்சூன் ஆயில் விலை என்ன?", "language": "ta-IN"},
    )
    assert res.status_code == 202
    assert res.json()["intent"] == "price_history"
    history = app.state.event_bus._history[session_id]
    assert any(
        evt["type"] == "assistant_text" and "Fortune Sunlite Refined Oil 1 L" in evt["data"]["text"]
        for evt in history
    )


def test_product_lookup_price_conversational_memory_and_session_isolation(monkeypatch) -> None:
    """Verify product MRP replies, multi-turn follow-ups, clarification selection, and strict session isolation."""
    monkeypatch.setenv("DEMO_MODE", "auto")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    get_settings.cache_clear()

    catalogue = {
        "prd_01": {
            "product_id": "prd_01",
            "name": "Aavin Blue Milk 500 ml",
            "brand": "Aavin",
            "pack_size": "500 ml",
            "unit": "pouch",
            "mrp_paise": 2400,
            "score": 100,
            "matched_alias": "Aavin Blue Milk 500 ml",
        },
        "prd_02": {
            "product_id": "prd_02",
            "name": "Amul Taaza Milk 1 L",
            "brand": "Amul",
            "pack_size": "1 L",
            "unit": "carton",
            "mrp_paise": 7200,
            "score": 100,
            "matched_alias": "Amul Taaza Milk 1 L",
        },
        "prd_03": {
            "product_id": "prd_03",
            "name": "Amul Butter 100 g",
            "brand": "Amul",
            "pack_size": "100 g",
            "unit": "pack",
            "mrp_paise": 6000,
            "score": 100,
            "matched_alias": "Amul Butter 100 g",
        },
    }

    def _mock_api(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/products/resolve":
            q = request.url.params.get("q", "").lower()
            if "aavin" in q or "avin" in q:
                return httpx.Response(200, json={"query": q, "decision": "AUTO", "candidates": [catalogue["prd_01"]]})
            if "amul taaza" in q:
                return httpx.Response(200, json={"query": q, "decision": "AUTO", "candidates": [catalogue["prd_02"]]})
            if "amul" in q:
                return httpx.Response(
                    200,
                    json={"query": q, "decision": "ASK", "candidates": [catalogue["prd_02"], catalogue["prd_03"]]},
                )
            return httpx.Response(200, json={"query": q, "decision": "NO_MATCH", "candidates": []})
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "not found"}})

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_api))
    app = create_app(api_client=BusinessApiClient(get_settings(), client=mock_http))
    client = TestClient(app)

    sid_a = client.post("/voice/sessions", json={"language": "en-IN"}).json()["session_id"]
    sid_b = client.post("/voice/sessions", json={"language": "en-IN"}).json()["session_id"]

    def _last_assistant(sid: str) -> dict[str, object]:
        return [
            evt["data"] for evt in app.state.event_bus._history[sid] if evt["type"] == "assistant_text"
        ][-1]

    # 1. Exact Aavin Blue Milk 500 ml -> ₹24 display + symbol-free TTS speakable
    client.post(f"/voice/sessions/{sid_a}/text", json={"text": "What is the price of Aavin Blue Milk 500 ml?"})
    msg = _last_assistant(sid_a)
    assert msg["text"] == "Aavin Blue Milk 500 ml costs ₹24."
    assert "twenty four rupees" in str(msg["speakable"])

    # 2. Follow-up on same session: price & pack size of active product
    client.post(f"/voice/sessions/{sid_a}/text", json={"text": "Tell me the pack size."})
    assert "500 ml pouch" in str(_last_assistant(sid_a)["text"])

    client.post(f"/voice/sessions/{sid_a}/text", json={"text": "And its price?"})
    assert _last_assistant(sid_a)["text"] == "Aavin Blue Milk 500 ml costs ₹24."

    # 3. Topic switch to ambiguous "What about Amul?" -> asks for clarification
    client.post(f"/voice/sessions/{sid_a}/text", json={"text": "What about Amul?"})
    ambig_text = str(_last_assistant(sid_a)["text"])
    assert "Amul Taaza Milk 1 L" in ambig_text and "Amul Butter 100 g" in ambig_text

    # 4. Clarification selection "The 1 litre one." -> resolves Amul Taaza Milk 1 L (₹72) and updates context
    client.post(f"/voice/sessions/{sid_a}/text", json={"text": "The 1 litre one."})
    assert _last_assistant(sid_a)["text"] == "Amul Taaza Milk 1 L costs ₹72."

    # 5. Follow-up brand reflects the NEW active product (Amul, not Aavin)
    client.post(f"/voice/sessions/{sid_a}/text", json={"text": "And its brand?"})
    assert "Amul" in str(_last_assistant(sid_a)["text"])
    assert "Aavin" not in str(_last_assistant(sid_a)["text"])

    # 6. Unknown product never invents a price
    client.post(f"/voice/sessions/{sid_a}/text", json={"text": "What is the price of Galaxy Biscuit 999 g?"})
    unknown_msg = str(_last_assistant(sid_a)["text"])
    assert "could not find" in unknown_msg.lower()
    assert "₹" not in unknown_msg

    # 7. Session isolation: Session B must NOT see Session A's active product
    client.post(f"/voice/sessions/{sid_b}/text", json={"text": "And its price?"})
    assert "could not find" in str(_last_assistant(sid_b)["text"]).lower()
    client.post(f"/voice/sessions/{sid_b}/text", json={"text": "What is its brand?"})
    assert "could not find" in str(_last_assistant(sid_b)["text"]).lower()

    # 8. Tamil and Hindi follow-ups work on active product
    sid_ta = client.post("/voice/sessions", json={"language": "ta-IN"}).json()["session_id"]
    client.post(f"/voice/sessions/{sid_ta}/text", json={"text": "Aavin Blue Milk 500 ml விலை என்ன?", "language": "ta-IN"})
    assert "₹24" in str(_last_assistant(sid_ta)["text"])
    client.post(f"/voice/sessions/{sid_ta}/text", json={"text": "இதோட விலை என்ன?", "language": "ta-IN"})
    assert "₹24" in str(_last_assistant(sid_ta)["text"])

    sid_hi = client.post("/voice/sessions", json={"language": "hi-IN"}).json()["session_id"]
    client.post(f"/voice/sessions/{sid_hi}/text", json={"text": "Aavin Blue Milk 500 ml का दाम बताओ", "language": "hi-IN"})
    assert "₹24" in str(_last_assistant(sid_hi)["text"])
    client.post(f"/voice/sessions/{sid_hi}/text", json={"text": "इसका ब्रांड क्या है?", "language": "hi-IN"})
    assert "Aavin" in str(_last_assistant(sid_hi)["text"])


def test_quota_error_payload_never_leaks_provider_secrets() -> None:
    payload = pipeline_error_payload(
        "quota_exceeded HTTP 402 api_key=sk-live-secret Credits exhausted"
    )
    assert payload["code"] == "PROVIDER_QUOTA_EXCEEDED"
    assert payload["recoverable"] is False
    assert "sk-live-secret" not in payload["message"]
    assert "api_key" not in payload["message"].lower()
    assert _is_quota_error("TTS Error: Credits exhausted")
    recoverable = pipeline_error_payload("temporary websocket blip")
    assert recoverable["code"] == "VOICE_PIPELINE_ERROR"
    assert recoverable["recoverable"] is True
    fatal = pipeline_error_payload("provider reset the stream", fatal_flag=True)
    assert fatal["code"] == "VOICE_PROVIDER_FATAL"
    assert fatal["recoverable"] is False


def test_live_worker_uses_installed_pipecat_turn_processor() -> None:
    """Exercise settings construction without opening a provider connection."""
    from pipecat.processors.frame_processor import FrameProcessor
    from pipecat.turns.user_turn_strategies import ExternalUserTurnStrategies
    from pipecat.turns.user_turn_processor import UserTurnProcessor

    class FakeTransport:
        def __init__(self) -> None:
            self._input = FrameProcessor(name="test-input")
            self._output = FrameProcessor(name="test-output")

        def input(self) -> FrameProcessor:
            return self._input

        def output(self) -> FrameProcessor:
            return self._output

    async def build_worker() -> None:
        worker, _runner = create_pipecat_worker(
            FakeTransport(),
            Settings(demo_mode="false", sarvam_api_key="test-key"),
            "kn-IN",
        )

        def find_turn_processor(processors: list[object]) -> UserTurnProcessor | None:
            for processor in processors:
                if isinstance(processor, UserTurnProcessor):
                    return processor
                nested = getattr(processor, "_processors", None)
                if isinstance(nested, list):
                    result = find_turn_processor(nested)
                    if result:
                        return result
            return None

        turn_processor = find_turn_processor(worker._pipeline._processors)
        assert turn_processor is not None
        strategies = turn_processor._user_turn_controller.user_turn_strategies
        assert isinstance(strategies, ExternalUserTurnStrategies)

    asyncio.run(build_worker())

