# Test results

## Round 2 foundation & skeleton validation

| Check | Result | Scope |
| --- | --- | --- |
| `services/api` pytest (`test_health_and_demo.py`) | Pass: 2 tests | `/health`, `/api/v1/health`, `/api/v1/config`, `DEMO_MODE=auto`, SQLite seed, `409 AMBIGUOUS_CUSTOMER`, integer-paise balance `40000`, `X-Shop-Id` isolation, `<= 50` keyterms |
| `services/voice` pytest (`test_voice_skeleton.py`) | Pass: 3 tests | `/voice/health`, keyless session `transport="none"`, typed fallback SSE events validated against `contracts/ui-events.schema.json`, `PipelineWorker`/`WorkerRunner`/`settings=` config invariants, multilingual router rules |
| `apps/web` Vitest (`format.test.ts`) + Vite build | Pass: 2 tests + production bundle | Integer-paise formatting (`formatPaiseToRupees`) and TypeScript + Vite build |
| Contract & schema validation | Pass: 9 SSE events + OpenAPI 3.1.0 + tools schema | `contracts/openapi.yaml`, `contracts/ui-events.schema.json`, `contracts/tools.schema.json`, `contracts/examples/ui-events.json` |
| `samples/shop_seed.xlsx` generation | Pass: 10 sheets | 35 products, 24 aliases, 4 customers (including 2 Rameshes), 2 suppliers, price history, PO `po_01`, receipt scenario |
| `docker compose up -d --build --wait` | Pass: all 3 services healthy | `web:8080`, `api:8000`, `voice:7860` tested via `http://localhost:8080` with no `.env` and no API keys; `Pipecat 1.14.0` imports verified in container |

## Phase 3 voice verification (2026-11-30)

| Check | Result | Evidence |
| --- | --- | --- |
| Voice service tests | Pass: 9 tests | Typed fallback, SSE envelope, PCM16 serializer and WebSocket control frames, multilingual intent fixtures, and real Pipecat worker construction |
| Python compilation | Pass | `uv run python -m compileall -q app` in `services/voice` |
| Live provider configuration | Pass (construction only) | Pipecat 1.14.0 accepts `SarvamTTSService.Settings(voice=...)`; no network request made |
| Sarvam microphone-to-playback E2E | Blocked | `DEMO_MODE=auto`; no Sarvam STT/TTS key was present. No provider-backed claim is made. |

## Phase 3.1 live-provider readiness (2026-11-30)

| Check | Result | Evidence |
| --- | --- | --- |
| Running voice provider readiness | Blocked | `/voice/health` through the web proxy reports `demo_mode=true`, `transport=none`, and all Sarvam flags false; no credentials were exposed or changed. |
| Actual backend typed balance flow | Pass: 5 languages | Running Compose stack accepted English, Hindi, Tamil, Telugu, and Kannada typed utterances; each emitted a matching transcript language, `customer_balance`, and real seeded API result `balance_paise=40000`. |
| Provider STT, TTS, and browser playback | Blocked | No server-side Sarvam key is present, so the PCM16 live transport is intentionally not advertised. |
| Telugu customer-slot extraction | Pass after fix | Corrected the Telugu `\u0c0e\u0c02\u0c24` stop word and added five-language customer-name regression assertions. |

## Prototype completion, product lookup & conversational memory verification (2026-11-30)

| Check | Result | Evidence |
| --- | --- | --- |
| `services/api` pytest (`test_health_and_demo.py`) | Pass: 6 tests | Health/config, seeded ledger math & tenant isolation, customer normalization/ambiguity, Indic-script customer lookup (Tamil/Hindi/Telugu/Kannada), read-only `/suppliers` & `/products` list endpoints, and product resolver STT variations (`Aavin Blue Milk 500 ml`, `Avin Blue Milk 500 ml`, `Amul Taaza Milk 1 L`, `ASK` ambiguity, `NO_MATCH` unknown, Tamil/Hindi aliases, tenant isolation) |
| `services/voice` pytest (`test_voice_skeleton.py`, `test_pcm16_transport.py`) | Pass: 20 tests | PCM16 framing, quota handling, duplicate WS guard, disconnect runner cancellation & reconnect, 5-language customer & product routing, schema-validated Sarvam LLM fallback, product MRP display (`₹24`, `₹72`) + symbol-free TTS speakable, multi-turn conversational memory, and cross-session isolation (English, Tamil, Hindi) |
| `apps/web` Vitest + production build | Pass: 29 tests + Vite build | Worklet asset/nginx/Dockerfile checks, PCM16 client lifecycle & stop-while-connecting, voice console & stale-callback isolation, live Suppliers & Inventory views, labelled Receiving & Claims demo workflows, and real SSE Activity view |
| Docker Compose stack (`http://localhost:8080`) | Pass | `docker compose config --quiet` exit 0; `/pcm16-capture-worklet.js` HTTP `200` (`application/javascript`); live `/api/v1/suppliers`, `/api/v1/products`, `/api/v1/products/resolve`, 5-language customer & product lookups, live `sarvam-105b-conversations` fallback, and real WebSocket start → duplicate-reject → stop → reconnect verified |
