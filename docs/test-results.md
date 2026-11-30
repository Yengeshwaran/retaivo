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
