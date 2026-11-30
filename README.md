# RETAIVO — Voice-First Receiving & Shop Operations Assistant

RETAIVO is a multilingual (`en-IN`, `hi-IN`, `ta-IN`, `te-IN`, `kn-IN`), voice-first operations assistant for Indian kirana stores. Owners speak in their preferred language to check SQL-backed customer balances, record physical deliveries against purchase orders and supplier invoices, review deterministic discrepancies ("potential shortage / potential discrepancy"), and approve a source-linked claim-draft PDF.

## Quickstart (Zero-Key Demo Mode)

```bash
git clone <repository-url> && cd retaivo
docker compose up --build
```

Open `http://localhost:8080`.

- No `.env` file or API keys are required to start (`DEMO_MODE=auto`).
- When `SARVAM_API_KEY` is absent, the stack runs in **DEMO MODE** with a visible `DEMO MODE` badge, seeded synthetic shop data (`Sri Murugan Stores, Chennai`), fixture invoice extraction, and the typed command fallback console.
- To enable live Sarvam STT/TTS/LLM/Document AI, copy `.env.example` to `.env`, set `SARVAM_API_KEY=...`, and restart `docker compose up --build`.
- Microphone access requires `http://localhost:8080` or HTTPS on non-localhost devices.

## Architecture & Service Boundaries

```text
Browser (React PWA) ──► web (nginx, public port 8080)
                           ├── /       -> static React + Vite + Tailwind UI
                           ├── /api    -> api:8000 (FastAPI + SQLite in ./data)
                           └── /voice  -> voice:7860 (Pipecat + SSE + typed fallback)
```

| Service | Owner | Port | Responsibility | Never Does |
| --- | --- | --- | --- | --- |
| `apps/web` | M2 (Frontend) | `8080` (public) | React 18 + Vite + TS + Tailwind PWA, 5 equal languages, demo badge, nginx reverse proxy | Calculate money or call AI providers |
| `services/api` | M3 (Backend) | `8000` (internal) | FastAPI, SQLite (`./data`), `samples/shop_seed.xlsx` loader, imports, ledger math (integer paise), fuzzy resolver, reconciliation, ReportLab PDF, pending actions, audit | Depend on audio or Pipecat |
| `services/voice` | M1 (Voice/AI) | `7860` (internal) | Pipecat (`PipelineWorker` / `WorkerRunner`), Sarvam adapters (`saaras:v4`, `bulbul:v4-flash`), rule-first router, SSE events, typed fallback | Write SQL or compute money |

### Preserved Legacy Artifacts

- `services/ai/` (port `8001`) and `infra/docker-compose.postgres.yml` (PostgreSQL 16) are preserved pre-existing scaffolds from initial repo setup / Round 3 migration planning. They are **not** part of the Round 2 runtime (`web:8080`, `api:8000`, `voice:7860`).

## Contracts & Fixtures

- `contracts/openapi.yaml` — Authoritative REST and Voice endpoint contract (`/api/v1/*`, `/voice/*`, `X-Shop-Id`, `Idempotency-Key`)
- `contracts/ui-events.schema.json` — SSE event envelope schema
- `contracts/tools.schema.json` — Validated voice tool schema
- `contracts/examples/` — Contract-first JSON examples for mocks and tests
- `samples/shop_seed.xlsx` — Synthetic Round 2 workbook (35 products, 24 aliases, 2 Rameshes, Saravana Traders, PO `po_01`)
- `samples/utterances/utterances_30.json` — 30 multilingual test utterances (`en-IN`, `hi-IN`, `ta-IN`)

## Running Tests Locally

```powershell
# Backend API tests (services/api)
python -m pytest services/api/tests -v --rootdir=services/api --confcutdir=services/api

# Voice service tests (services/voice)
python -m pytest services/voice/tests -v --rootdir=services/voice --confcutdir=services/voice

# Frontend tests (apps/web)
cd apps/web && npm test && npm run build
```

## Demo Reset & Privacy

- Reload seed state in demo mode: `POST /api/v1/demo/reset` (requires `Idempotency-Key` header).
- Demo data in `samples/` is completely synthetic. Private uploads, SQLite databases, and generated PDFs live under `./data` (git-ignored).
- All discrepancy outputs use neutral, non-liable wording (`potential discrepancy`, `potential shortage`, `claim draft`) and require explicit owner confirmation (`voice` or `tap`).

## License

MIT — see [LICENSE](LICENSE).
