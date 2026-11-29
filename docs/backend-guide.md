# Backend handoff

**Owner:** Backend/business engine. **Owns:** services/api/. **May edit:** API
code, SQLite seed/data access, API tests, and API documentation. **Must not
edit:** voice routing, frontend implementation, or contracts without review.

First task: create a FastAPI app with /health, /config, a SQLite seed, the
standard error envelope, X-Shop-Id isolation, and idempotency storage. Then
implement customer balance and its ambiguity response.

Required tests: ledger arithmetic, tenant isolation, duplicate-name ambiguity,
idempotency replay/mismatch, and reconciliation as a pure integer calculation.
Done means API tests pass in demo mode, with no provider key and no floating
point money. Proposed run command: uv run uvicorn app.main:app --port 8000.
