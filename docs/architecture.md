# RETAIVO Round 2 Architecture

## Service boundaries

| Service | Owner | Port | Responsibility | Must not do |
| --- | --- | --- | --- | --- |
| `services/api` | M3 (Backend) | `8000` (internal) | SQLite (`./data`), seed loader, imports, ledger, resolver, reconciliation, claims/PDF, pending actions, audit | Depend on audio/Pipecat |
| `services/voice` | M1 (Voice/AI) | `7860` (internal) | Pipecat (`PipelineWorker` / `WorkerRunner`), Sarvam STT/TTS/LLM adapters, rule-first router, SSE events, typed fallback | Write SQL or calculate money |
| `apps/web` | M2 (Frontend) | `8080` (public nginx) | React 18 + Vite + TS + Tailwind PWA, 5 equal languages, demo badge, nginx reverse proxy | Call AI providers or calculate money |

The API prefix is `/api/v1` scoped by `X-Shop-Id`. The voice service owns `/voice/*` session lifecycle, audio transport, and SSE UI events. Business arithmetic and state mutations live exclusively in `services/api`.

## Round 2 runtime & zero-key demo mode

- Round 2 uses SQLite in `./data/retaivo.db` (mounted into `api` at `/data`), with PostgreSQL 16 preserved in `infra/docker-compose.postgres.yml` as the Round 3 migration path.
- `DEMO_MODE=auto` resolves to `demo_mode=true` whenever `SARVAM_API_KEY` is absent:
  - `apps/web` displays a visible `DEMO MODE` badge.
  - `services/voice` returns `transport="none"` and processes typed commands through the same deterministic intent router + SSE event stream.
  - `services/api` seeds `samples/shop_seed.xlsx` on first start and uses cached invoice fixtures.
- `apps/web/nginx.conf` exposes one public port (`8080`), serving `/` as static SPA with fallback, `/api` -> `api:8000`, and `/voice` -> `voice:7860` with `proxy_buffering off`, `proxy_read_timeout 1h`, and WebSocket `Upgrade`/`Connection` headers.

## Pipecat configuration rules (pinned `pipecat-ai[sarvam,websocket]==1.14.0`)

- Use `PipelineWorker` and `WorkerRunner` (never deprecated `PipelineTask` / `PipelineRunner`).
- Pass provider configuration inside `settings=...`:
  - `SarvamRealtimeSTTService`: `model="saaras:v4"`, `language=None`, `endpointing="vad"`, `stream_type="fast"`, `sample_rate=16000`, up to 50 keyterms (`<= 64` chars each).
  - `SarvamTTSService`: `model="bulbul:v4-flash"`, `min_buffer_size=30`, `sample_rate=24000`, explicit v4 voice per language.
  - Turn management: `MinWordsUserTurnStartStrategy(min_words=2, use_interim=True)` with no competing Silero VAD.

## Preserved legacy scaffolds

- `services/ai/` (port `8001`, Python 3.13 `/health` scaffold) and `infra/docker-compose.postgres.yml` are preserved pre-existing artifacts separated from the Round 2 Compose stack.
