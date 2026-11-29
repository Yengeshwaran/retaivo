# RETAIVO

RETAIVO is a multilingual, voice-first operations assistant for Indian Kirana
stores. It helps owners query shop records, record receiving activity, reconcile
purchase evidence, and prepare owner-approved supplier discrepancy drafts.

## Round 2 planning status

The current repository is a shared-foundation proposal, not a complete Round 2
stack. The agreed target is SQLite for Round 2, services/api for
deterministic business operations, services/voice for Pipecat, and apps/web for
React. The existing services/ai scaffold and PostgreSQL-only Compose file are
preserved as pre-existing work and have not been renamed, deleted, or repurposed.
See docs/decision-log.md before implementing or changing either.

This repository is a monorepo. The initial foundation includes a React/Vite
frontend area, a FastAPI business API area, and a separate FastAPI AI service.
Live voice, LLM, OCR, and vision provider integrations are intentionally not
implemented yet.

## Architecture

```text
apps/web              React + Vite PWA (M2)
services/api          FastAPI business API + SQLite (M3)
services/voice        Pipecat/Sarvam target voice service (M1)
services/ai           Preserved legacy health scaffold; not the Round 2 voice service
PostgreSQL            Production/Round 3 migration direction
```

The AI service will eventually orchestrate speech and AI providers while calling
the business API for validated operations. It does not own database writes or
business arithmetic.

## Repository structure

```text
apps/web/             Frontend application
services/api/         Business backend
services/ai/          Preserved legacy scaffold
services/voice/       Round 2 voice-service ownership placeholder
contracts/            Shared API, event, and voice-tool contracts
samples/              Synthetic deterministic demo fixtures
data/uploads/         Private uploaded source files (ignored)
data/processed/       Private generated data (ignored)
docs/                 Project documentation
infra/                Infrastructure assets
```

## Prerequisites

- Git
- Docker Desktop with Docker Compose v2
- Python 3.13
- [uv](https://docs.astral.sh/uv/)

## Local setup

1. Switch to the AI/voice branch:

   ```powershell
   git switch feature/ai-voice
   ```

2. Create a local environment file and replace the placeholder database
   password with a development-only value:

   ```powershell
   Copy-Item .env.example .env
   ```

3. Optional: start the preserved legacy PostgreSQL scaffold. This is not the
   Round 2 database and must not be described as the target stack:

   ```powershell
   docker compose up -d db
   ```

## Environment configuration

`.env.example` documents every supported local setting. Copy it to `.env` and
never commit the resulting file. Provider API keys are optional at this stage;
the service does not contact external AI providers yet.

## Docker Compose

The current Compose stack contains PostgreSQL only:

```powershell
docker compose up -d db
docker compose ps
docker compose down
```

## AI service

From `services/ai`, create the locked virtual environment and run the service:

```powershell
uv sync
uv run --env-file ../../.env uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

Check the service from another terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8001/health
```

## Tests

Run the AI service tests from `services/ai`:

```powershell
uv run pytest
```

## Round 2 handoff

Read AGENTS.md, then the contracts in contracts/ before implementation. M1 owns
services/voice/; M2 owns apps/web/; M3 owns services/api/ and integration.
Shared contract changes require discussion and a pull request.

The target API contract is contracts/openapi.yaml; voice events and approved
tools are defined in contracts/ui-events.schema.json and contracts/tools.schema.json.
The fixture-only golden demo is documented in docs/demo-script.md and supported
by the fictional data in samples/.

## Demo mode, data, and limits

The eventual demo mode must run without provider keys, label mock extraction,
and offer typed fallback. The current repository does not yet include the
target web/API/voice runtime, so it does not claim live voice, OCR, import,
reconciliation, or PDF generation.

Imported documents are untrusted input. Preserve original documents, hashes,
source references, and audit records; never present a potential discrepancy or
claim draft as proof of supplier liability. The current and Round 3 boundaries
are recorded in docs/architecture.md, docs/decision-log.md, and
docs/round3-roadmap.md.
