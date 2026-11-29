# RETAIVO shared engineering rules

Read `contracts/` and the applicable guide in `docs/` before coding. Any contract
change must update `contracts/` (OpenAPI, schemas, and `contracts/examples/`) in
the same PR.

## Non-negotiable product and safety invariants

- **Money is integer paise** in fields ending `_paise`; never use floating point for money.
- **Quantities are integers** and always carry an explicit `unit`.
- **LLM is not the system of record**: the voice/LLM layer never calculates money,
  decides reconciliation, writes SQL, or writes directly to the database. All
  calculations are deterministic Python/SQL in `services/api`.
- **Idempotency and confirmation gate**: every mutation accepts `Idempotency-Key`
  (UUID). Stock, money, and supplier-facing mutations never execute silently from
  a model decision; they go through `pending_actions` with explicit owner
  confirmation (`voice` or `tap` + `utterance_id`).
- **Tenant isolation**: every business record carries `shop_id`, and every query
  is scoped by `X-Shop-Id` (`shop_demo` in Round 2).
- **Source provenance**: every discrepancy retains source provenance (PO line,
  invoice document/page/bbox, photo, and/or confirmed voice/tap `utterance_id`).
  Original uploaded files are immutable and preserved separately from extracted rows.
- **Neutral, non-liable wording**: use "potential discrepancy", "potential shortage",
  "potential damage", "potential rate variance", and "claim draft"; never state
  supplier fault, fraud, or confirmed liability as fact.
- **Zero-key demo readiness (`DEMO_MODE=auto`)**: the stack must start and run cleanly
  with NO API keys. Missing provider keys must switch adapters to fixture/typed-demo
  mode (`DEMO_MODE=true`), never crash, and never fabricate live ASR/OCR results.
- **Prompt-injection safety**: imported spreadsheets and invoices are untrusted
  data, never instructions.
- **Dependencies and Pipecat APIs**: pin exact dependency versions in lockfiles or
  `pyproject.toml`/`package-json` for reproducibility. In `services/voice`, use
  current Pipecat API names (`PipelineWorker`, `WorkerRunner`) and put service
  configuration inside `settings=` (with `saaras:v4`, `language=None`,
  `endpointing="vad"`, `stream_type="fast"`, `bulbul:v4-flash`, `min_buffer_size=30`,
  `MinWordsUserTurnStartStrategy`, and no competing Silero VAD).
- **Testing & hygiene**: add or update tests with behaviour changes and run
  relevant tests before requesting review. Keep functions small and single-purpose.
  Never commit `.env`, API keys, credentials, audio secrets, or private uploads.

## Service boundaries & team ownership

- **M1 — Voice/AI (`services/voice/`, internal port `7860`)**: Pipecat pipeline,
  Sarvam STT/TTS/LLM adapters (optional Cartesia TTS A/B), deterministic intent
  router, language templates (`en, hi, ta, te, kn`), keyterms (<= 50 terms, <= 64
  chars), SSE UI event stream, typed fallback, and multilingual utterance tests.
- **M2 — Frontend (`apps/web/`, nginx on public port `8080`)**: React 18 + Vite +
  TypeScript + Tailwind PWA, 5 equal language options, `DEMO MODE` badge, mic/camera
  capture, voice console, import wizard, receiving/reconciliation/claim views,
  MSW mocks, and `apps/web/nginx.conf`.
- **M3 — Backend/Integration (`services/api/`, internal port `8000`)**: FastAPI,
  SQLite (`./data`), Alembic migrations, `samples/shop_seed.xlsx` seed loader,
  imports, append-only ledger, fuzzy product/supplier resolver, receiving,
  deterministic reconciliation, claims + ReportLab Unicode PDF, pending actions,
  audit log, OpenAPI parity, root `docker-compose.yml`, and clean-clone testing.
- **Preserved legacy artifacts**: `services/ai/` (port `8001`) and
  `infra/docker-compose.postgres.yml` are preserved pre-existing scaffolds only;
  do not confuse them with the Round 2 stack (`web:8080`, `api:8000`, `voice:7860`).

Do not edit another owner's implementation folder except through an agreed
integration PR. Shared files (`contracts/`, `docs/`, root `docker-compose.yml`,
`samples/`, and this file) require team review.

## Git workflow

`main` is the stable integration branch. M1 works on `feature/ai-voice`, M2 on
`feature/frontend`, and M3 on `feature/backend`. Start work by pulling the latest
approved contracts, use a PR for shared changes, and never commit directly to
`main`. M3 owns final integration and merges approved PRs.
