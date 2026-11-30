# RETAIVO — Multilingual Voice-First Retail Operations Assistant

**Team:** Ember Strike

RETAIVO is a multilingual, voice-first shop operations assistant built for independent Indian retail (*kirana*) store owners. Store owners manage credit ledgers, product catalogue lookups, supplier records, and delivery checks while hands are busy serving customers. RETAIVO lets owners speak naturally in their preferred Indian language (or use typed fallback commands) while keeping all financial arithmetic and business lookups strictly deterministic in a SQLite-backed FastAPI backend.

---

## Project Objective & Target Users

- **Target users:** Small and mid-sized Indian kirana and grocery store owners operating in multilingual environments.
- **Core objective:** Combine low-latency Indian-language speech recognition and synthesis (Sarvam AI via Pipecat) with a deterministic, tenant-isolated retail backend so that LLMs never fabricate prices, invent customers, or compute money in floating point.

---

## Key Features

### Live Database & Real API Features (SQLite-Backed)
- **Live PCM16 WebSocket voice transport (`retaivo.pcm16.v1`):** Browser `AudioWorklet` captures mono 16 kHz PCM16 (20 ms / 640-byte frames) to Pipecat + Sarvam Saaras v4 realtime STT and plays 24 kHz PCM16 audio streamed from Sarvam Bulbul v4 Flash TTS.
- **Customer balance lookup & ledger math (`GET /api/v1/customers/balance`):** Integer-paise SQL aggregation (`opening + credit_sale - payment`) scoped by `X-Shop-Id`, with Indic-to-Latin transliteration and `409 AMBIGUOUS_CUSTOMER` clarification when multiple customers match (e.g., *Ramesh Kumar* vs. *Ramesh Babu*).
- **Product catalogue & price lookup (`GET /api/v1/products/resolve`, `GET /api/v1/products`):** 35 seeded products and 24 multilingual aliases with unit normalization (`500ml` / `500 ml`, `1 litre` / `1 L`), fuzzy STT-error handling (e.g., *"Avin Blue Milk 500 ml"* → *Aavin Blue Milk 500 ml*, ₹24), ambiguity clarification, and integer-paise MRP formatting.
- **Session-scoped conversational memory:** Remembers the active product/customer and pending clarification options within each isolated voice session to resolve follow-ups (*"And its price?"*, *"And its brand?"*, *"Tell me the pack size."*, *"The 1 litre one."*, *"What about Amul?"*) without leaking context across sessions or overriding database records.
- **Suppliers & Inventory catalogue pages:** Live search over seeded suppliers (`Saravana Traders`, `Kaveri Agencies`) and the 35-item product catalogue (`GET /api/v1/suppliers`, `GET /api/v1/products`), displaying only stored fields (no fabricated contacts or stock quantities).
- **Real-time SSE Activity & Overview feed:** Streams transcripts, balance cards, clarifications, product lookups, and assistant replies over Server-Sent Events (`/voice/sessions/{id}/events`).
- **Zero-key demo readiness (`DEMO_MODE=auto`):** Starts cleanly without API keys, displaying a `DEMO MODE` badge and keeping typed-command workflows functional.

### Explicitly Labelled Client-Side Demo Workflows (Not Persisted)
- **Receiving invoice preview (`Receiving` tab):** Interactive client-side demo workflow to load a prepared sample invoice (aligned with seeded `po_01`) or attach a local file for preview, review line totals and neutral discrepancy flags (*potential shortage*, *potential damage*), and confirm the preview locally. Does **not** run OCR or write to SQLite.
- **Claims draft preview (`Claims` tab):** Interactive client-side generator for neutral supplier claim drafts (e.g., `Saravana Traders`, `Surf Excel 1 kg`, expected vs. received quantities). Does **not** persist or submit real supplier claims.

---

## Supported Languages

| Language | BCP-47 Code | STT (`saaras:v4`) | TTS (`bulbul:v4-flash`) | Deterministic Router & Templates |
| --- | --- | --- | --- | --- |
| English (India) | `en-IN` | Supported (`codemix`) | `dev_en_conversational` | Supported + tested |
| Tamil | `ta-IN` | Supported (`codemix`) | `gokul_ta_narration` | Supported + tested |
| Hindi | `hi-IN` | Supported (`codemix`) | `aditya_hi_conversational` | Supported + tested |
| Telugu | `te-IN` | Supported (`codemix`) | `kavitha_te_narration` | Supported + tested |
| Kannada | `kn-IN` | Supported (`codemix`) | `shubh_en_narration_gentle` | Supported + tested |

---

## Architecture Overview

```text
Browser (React 18 + Vite PWA + AudioWorklet)
   │
   ▼  HTTP / SSE / WebSocket (port 8080)
web (nginx 1.27 reverse proxy)
   ├── /                          -> Static React SPA + /pcm16-capture-worklet.js
   ├── /api/*                     -> api:8000  (FastAPI + SQLAlchemy 2 + SQLite ./data/retaivo.db)
   └── /voice/*                   -> voice:7860 (FastAPI + Pipecat 1.14.0 + Sarvam STT/TTS/LLM + SSE)
```

- **Strict separation of responsibilities:** `services/voice` handles audio streaming, SSE events, deterministic intent routing, session-scoped conversational memory, and schema-validated Sarvam LLM (`sarvam-105b-conversations`) fallback on unmatched utterances. `services/api` is the sole system of record for SQLite reads, integer-paise math, and tenant isolation (`X-Shop-Id`).
- See [docs/architecture.md](docs/architecture.md) and [docs/voice-ai-guide.md](docs/voice-ai-guide.md) for full details.

---

## Technology Stack

- **Frontend (`apps/web`):** React 18, TypeScript, Vite 5, Tailwind CSS, Vitest, Web Audio API (`AudioWorklet`), nginx 1.27
- **Business API (`services/api`):** Python 3.11/3.12, FastAPI 0.115, SQLAlchemy 2, SQLite, RapidFuzz, OpenPyXL, Pytest
- **Voice Orchestrator (`services/voice`):** Python 3.11/3.12, FastAPI 0.115, Pipecat `1.14.0` (`PipelineWorker` / `WorkerRunner`), Sarvam AI (`saaras:v4` STT, `bulbul:v4-flash` TTS, `sarvam-105b-conversations` LLM fallback), HTTPX, Pytest
- **Infrastructure:** Docker Compose (3-container stack on single public port `8080`)

---

## Repository Structure

```text
retaivo/
├── apps/web/                   # React 18 + Vite + TypeScript PWA & nginx proxy config
│   ├── public/                 # Production AudioWorklet (pcm16-capture-worklet.js)
│   └── src/                    # Views (Overview, Voice, Receiving, Inventory, Suppliers, Claims, Activity)
├── services/api/               # FastAPI + SQLite business engine & seed loader
│   ├── app/core/               # Config, SQLAlchemy models, Indic transliteration, error envelopes
│   ├── app/routers/            # Customers, products, suppliers, keyterms, system health/config
│   └── tests/                  # API pytest suite
├── services/voice/             # FastAPI + Pipecat voice service, SSE bus & multilingual router
│   ├── app/agent/              # Intents, deterministic router, conversational memory, LLM fallback, 5 YAML templates
│   └── tests/                  # Voice, PCM16 WebSocket, and conversational memory pytest suite
├── contracts/                  # OpenAPI 3.1 spec, JSON schemas (SSE, WebSocket, tools), examples
├── samples/                    # Synthetic seed workbook (shop_seed.xlsx) & multilingual utterance fixtures
├── docs/                       # Architecture, Windows setup guide (SETUP.md), handoffs, test results
├── docker-compose.yml          # Production/demo 3-service Compose stack
└── .env.example                # Safe placeholder environment variables (never commit .env)
```

*(Preserved legacy scaffolds `services/ai/` and `infra/docker-compose.postgres.yml` are separate from the active Round 2 SQLite runtime.)*

---

## Screenshots

> _Placeholder — add captured UI screenshots before final submission:_
> - `docs/screenshots/overview-voice.png` — Overview dashboard & live multilingual voice console
> - `docs/screenshots/suppliers-inventory.png` — Live SQLite Suppliers & Product Catalogue views
> - `docs/screenshots/receiving-claims-demo.png` — Labelled Receiving & Claims demo previews

---

## Prerequisites

- **Docker Desktop** (recommended for full-stack startup)
- **For local non-Docker development:** Python `3.11`–`3.12`, [`uv`](https://docs.astral.sh/uv/), and Node.js `20+` (`npm`)
- **Optional (for live microphone STT/TTS/LLM):** A Sarvam AI API key configured in a local `.env` file

For detailed step-by-step Windows PowerShell instructions, see [docs/SETUP.md](docs/SETUP.md).

---

## Environment Setup

Copy `.env.example` to `.env` if you want to enable live Sarvam voice (leave `.env` absent to run in zero-key demo mode):

```powershell
Copy-Item .env.example .env
# Edit .env locally and set SARVAM_API_KEY=<your-key> (never commit .env)
```

---

## Docker Setup (Recommended)

```powershell
docker compose up -d --build
```

Open **`http://localhost:8080`** in Chrome/Edge (`localhost` is treated as a secure context for microphone access).

---

## Local Development Setup (Without Docker)

Run each service in its own terminal (see [docs/SETUP.md](docs/SETUP.md) for full environment variables):

```powershell
# 1. Business API (port 8000)
cd services\api
uv sync
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000

# 2. Voice Service (port 7860)
cd services\voice
uv sync
$env:API_BASE_URL="http://127.0.0.1:8000"
uv run uvicorn app.main:app --host 127.0.0.1 --port 7860

# 3. Frontend PWA (port 5173, proxies /api and /voice)
cd apps\web
npm install
npm run dev
```

---

## API Health Checks

```powershell
Invoke-RestMethod http://localhost:8080/api/v1/health
Invoke-RestMethod http://localhost:8080/voice/health
Invoke-WebRequest http://localhost:8080/pcm16-capture-worklet.js -Method Head
```

Verify that `/pcm16-capture-worklet.js` returns `200` with `Content-Type: application/javascript`.

---

## Test Commands

```powershell
# API pytest (run from services/api so root .env does not override demo-mode tests)
Push-Location services\api; .\.venv\Scripts\pytest.exe -v; Pop-Location

# Voice pytest
Push-Location services\voice; .\.venv\Scripts\pytest.exe -v; Pop-Location

# Frontend unit & integration tests + production build
npm --prefix apps\web test
npm --prefix apps\web run build

# Docker Compose configuration validation
docker compose config --quiet
```

---

## Demo Workflows

1. **Multilingual customer balance & ambiguity (Live DB):** Select English, Tamil, or Hindi → ask *"What is Ramesh's outstanding balance?"* (or *"ரமேஷ் பாக்கி எவ்வளவு?"* / *"रमेश का बकाया कितना है?"*) → clarify *Ramesh Kumar* → receive ₹400 balance card from SQLite.
2. **Product price lookup & conversational follow-up (Live DB):** Ask *"What is the price of Aavin Blue Milk 500 ml?"* (→ ₹24) → follow up with *"Tell me the pack size."* → switch with *"What about Amul?"* → clarify *"The 1 litre one."* (→ Amul Taaza Milk 1 L, ₹72) → ask *"And its brand?"* (→ Amul).
3. **Suppliers & Inventory catalogue (Live DB):** Browse `Suppliers` (`Saravana Traders`, `Kaveri Agencies`) and search the 35 seeded products in `Inventory` using English, Tamil, or Hindi aliases.
4. **Receiving & Claims (Labelled Demo Previews):** Load the prepared sample invoice in `Receiving` and generate a neutral claim draft in `Claims` without mutating the database.

---

## Known Limitations

- **Receiving & Claims** are client-side demo previews on this branch; real OCR extraction, receiving persistence, and supplier claim PDF generation live on the separate `feature/backend` PR (pending an incremental SQLite/Alembic schema migration).
- **Inventory** displays product catalogue master data (MRP, brand, pack size, unit, aliases) only — live stock-on-hand quantities are not tracked on this branch.
- **Suppliers** display stored IDs, names, and spoken aliases only — contact details are not stored in the current schema.
- **Conversational memory** is in-memory per active voice session and resets when a session is deleted or the voice container restarts.

---

## Security Notes

- `.env`, `*.db`, `data/*`, `*.key`, and `*.pem` are git-ignored; never commit credentials or private shop uploads.
- All business queries enforce `X-Shop-Id` tenant isolation, and conversational memory is strictly per-session.
- Upstream provider errors (such as Sarvam HTTP 402 quota exhaustion) are sanitized before reaching the browser so API keys and headers are never exposed.

---

## Future Improvements

- Add an incremental Alembic migration to safely merge `feature/backend` (goods receiving, three-way reconciliation, ReportLab Unicode claim PDFs, and idempotent customer ledger mutations) onto existing SQLite databases.
- Persist live stock-on-hand ledger entries and supplier contact metadata.
- Add optional PostgreSQL deployment via `infra/docker-compose.postgres.yml` for multi-shop production hosting.

## License

MIT — see [LICENSE](LICENSE).
