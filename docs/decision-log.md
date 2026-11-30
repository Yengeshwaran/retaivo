# Decision log

| ID | Status | Decision / issue | Owner / resolution |
| --- | --- | --- | --- |
| D-001 | Resolved | Round 2 uses SQLite in `./data` via root `docker-compose.yml`; PostgreSQL is separated to `infra/docker-compose.postgres.yml` for Round 3. | M3 |
| D-002 | Agreed | `services/api` (port 8000) owns writes, integer-paise arithmetic, provenance, pending actions, and PDFs. | M3 |
| D-003 | Agreed | `services/voice` (port 7860) owns Pipecat orchestration, SSE events, and typed fallback; never writes SQL or computes money. | M1 |
| D-004 | Agreed | `/api/v1`, `X-Shop-Id`, prefixed IDs, integer paise, and `Idempotency-Key` enforced across contracts and services. | All |
| D-005 | Pending spike | `services/voice` defaults `transport_mode` to `websocket` for local Docker portability per Playbook Section 4; SmallWebRTC remains selectable after the two-host Docker spike. | M1 + M2 |
| D-006 | Resolved | Round 2 `services/api` and `services/voice` Dockerfiles target Python 3.11-slim with pinned versions (`pipecat-ai[sarvam,websocket]==1.14.0`); legacy `services/ai` retains Python 3.13 untouched. | M1 + M3 |
| D-007 | Resolved | Legacy `services/ai` and PostgreSQL Compose are preserved cleanly in `services/ai/` and `infra/docker-compose.postgres.yml` without interfering with `web:8080`, `api:8000`, `voice:7860`. | All |
