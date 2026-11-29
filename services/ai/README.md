# RETAIVO AI Service

This FastAPI service is the integration boundary for RETAIVO's future voice,
LLM, and vision capabilities. The initial implementation deliberately exposes
only a health endpoint and environment-driven configuration; it makes no
external provider calls.

## Run locally

From this directory:

```powershell
uv sync
uv run --env-file ../../.env uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

Then request `GET http://127.0.0.1:8001/health`.

## Test

```powershell
uv run pytest
```
