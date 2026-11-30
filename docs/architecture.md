# RETAIVO Round 2 Architecture

## Service boundaries

| Service | Owner | Port | Responsibility | Must not do |
| --- | --- | --- | --- | --- |
| `services/api` | M3 (Backend) | `8000` (internal) | SQLite (`./data`), seed loader, ledger, customer/product/supplier resolvers, catalogue & supplier list APIs, keyterms | Depend on audio/Pipecat |
| `services/voice` | M1 (Voice/AI) | `7860` (internal) | Pipecat (`PipelineWorker` / `WorkerRunner`), Sarvam STT/TTS/LLM adapters, rule-first router, session-scoped conversational memory, SSE events, typed fallback | Write SQL or calculate money |
| `apps/web` | M2 (Frontend) | `8080` (public nginx) | React 18 + Vite + TS + Tailwind PWA, 5 equal languages, live Suppliers/Inventory/Activity views, labelled Receiving/Claims demo previews, nginx reverse proxy | Call AI providers or calculate money |

The API prefix is `/api/v1` scoped by `X-Shop-Id`. The voice service owns `/voice/*` session lifecycle, audio transport, and SSE UI events. Business arithmetic and state storage live exclusively in `services/api`.

## Round 2 runtime & zero-key demo mode

- Round 2 uses SQLite in `./data/retaivo.db` (mounted into `api` at `/data`), with PostgreSQL 16 preserved in `infra/docker-compose.postgres.yml` as the Round 3 migration path.
- `DEMO_MODE=auto` resolves to `demo_mode=true` whenever `SARVAM_API_KEY` is absent:
  - `apps/web` displays a visible `DEMO MODE` badge.
  - `services/voice` returns `transport="none"` and processes typed commands through the same deterministic intent router + SSE event stream.
  - `services/api` seeds `samples/shop_seed.xlsx` on first start (`reset=False` preserves existing DB rows).
- `apps/web/nginx.conf` exposes one public port (`8080`), serving `/` as static SPA with fallback, `/pcm16-capture-worklet.js` explicitly as `application/javascript` (`try_files $uri =404`), `/api` -> `api:8000`, and `/voice` -> `voice:7860` with `proxy_buffering off`, `proxy_read_timeout 1h`, and WebSocket `Upgrade`/`Connection` headers.

## Pipecat configuration rules (pinned `pipecat-ai[sarvam,websocket]==1.14.0`)

- Use `PipelineWorker` and `WorkerRunner(handle_sigint=False)` (never deprecated `PipelineTask` / `PipelineRunner`).
- Pass provider configuration inside `settings=...`:
  - `SarvamRealtimeSTTService`: `model="saaras:v4"`, `language=None`, `endpointing="vad"`, `stream_type="fast"`, `mode="codemix"`, `sample_rate=16000`, up to 50 keyterms (`<= 64` chars each).
  - `SarvamTTSService`: `model="bulbul:v4-flash"`, `min_buffer_size=30`, `sample_rate=24000`, explicit v4 persona per language.
  - Turn management: `UserTurnProcessor(user_turn_strategies=ExternalUserTurnStrategies())` resolving Sarvam server-side VAD turn proposals, with no competing Silero VAD.

## Multilingual intent routing, product lookup, and session-scoped memory

- **Deterministic rule-first router (`services/voice/app/agent/router.py`):** Handles customer balance queries, product price/brand/pack-size queries, and control commands across English, Tamil, Hindi, Telugu, Kannada, and mixed-language expressions.
- **Schema-validated Sarvam LLM fallback (`services/voice/app/agent/llm_extractor.py`):** Invoked only when deterministic routing returns unmatched `Intent.HELP` and `SARVAM_API_KEY` is configured (`model="sarvam-105b-conversations"`). Outputs are Pydantic-validated (`customer_balance`, `price_history`, `stop`, `repeat`, `help`) and never compute money or write to SQLite.
- **Session-scoped conversational memory (`VoiceSessionState` in `services/voice/app/main.py`):** Tracks `active_product`, `pending_product_candidates`, `active_customer`, `pending_customer_candidates`, and `active_topic` per `session_id` / `shop_id`. Deterministic follow-up resolution handles *"And its price?"*, *"And its brand?"*, *"Tell me the pack size."*, *"The 1 litre one."*, and *"What about Amul?"* while always re-verifying against `services/api` and preventing cross-session leakage.
- **Indic transliteration & entity resolution (`services/api/app/core/translit.py`, `customers.py`, `products.py`):** Transliterates Devanagari, Tamil, Telugu, and Kannada queries into Latin with phonetic folding and unit normalization (`500ml` -> `500 ml`, `1 litre` -> `1 l`) while preserving `409 AMBIGUOUS_CUSTOMER`, `ASK` product clarification, and `X-Shop-Id` tenant isolation.
- **Live DB vs. demo UI boundaries:** `Voice Assistant`, `Suppliers` (`GET /api/v1/suppliers`), `Inventory` (`GET /api/v1/products`), and `Activity` (real SSE feed) use live backend data. `Receiving` and `Claims` on this branch are explicitly labelled client-side demo previews that do not persist transactions.

## Browser voice transport: `retaivo.pcm16.v1`

Live voice uses the standard WebSocket path returned by `POST /voice/sessions`.
The browser offers the `retaivo.pcm16.v1` WebSocket subprotocol; the service
accepts it only for a live session with Sarvam STT and TTS available, then sends
a JSON `ready` control containing the negotiated audio parameters. A client
must wait for that control before starting microphone capture.

| Direction | WebSocket message | Format |
| --- | --- | --- |
| Browser to voice | Binary | Exactly 640 bytes: 320 mono signed 16-bit little-endian PCM samples, 16 kHz, one 20 ms frame |
| Voice to browser | Binary | One Pipecat audio frame per message: mono signed 16-bit little-endian PCM, 24 kHz; each payload has an even byte length and no WAV header |
| Voice to browser | JSON text | `ready`, `tts_start`, `tts_end`, `interruption`, or sanitized `error` control from `contracts/voice-websocket.schema.json` |

There are no client text/control messages in v1. The session is created over
HTTP before WebSocket connect; a normal WebSocket close triggers Pipecat's
`on_client_disconnected` handler, cancels the worker runner, and releases
ownership-tracked `active_websocket_sessions`. Reconnects reuse the same session
cleanly only after the prior pipeline has stopped. Simultaneous duplicate
connections are rejected with `VOICE_SESSION_BUSY` (close `1013`).

## Preserved legacy scaffolds

- `services/ai/` (port `8001`, Python 3.13 `/health` scaffold) and `infra/docker-compose.postgres.yml` are preserved pre-existing artifacts separated from the Round 2 Compose stack.
