# RETAIVO — Windows PowerShell Setup Guide

This guide provides reproducible setup, startup, verification, and troubleshooting steps for Windows PowerShell. Never place real API keys in tracked files or documentation.

---

## 1. Verified Prerequisites

| Tool | Recommended / Verified Version | Purpose |
| --- | --- | --- |
| Git | `2.40+` | Clone and branch management |
| Docker Desktop | `24+` with Compose v2 (`docker compose`) | One-command 3-service runtime (`web`, `api`, `voice`) |
| Python | `3.12.x` (`>=3.11,<3.14`) | Local API and Voice development |
| `uv` | `0.6+` | Fast Python virtualenvs and lockfile installs |
| Node.js & npm | Node `20+` / npm `10+` | Frontend dev server, Vitest, and Vite production build |

---

## 2. Clone & Environment Configuration

```powershell
git clone <repository-url>
cd retaivo
```

### Zero-key Demo Mode (default)
No `.env` file is required. When `SARVAM_API_KEY` is unset and `DEMO_MODE=auto`, RETAIVO starts cleanly in **DEMO MODE** with seeded SQLite data and typed commands.

### Live Voice Mode (Sarvam AI)
Copy the template file and configure your local key (never commit `.env`):

```powershell
Copy-Item .env.example .env
```

Edit `.env` locally with placeholders replaced:

```env
DEMO_MODE=auto
DEFAULT_LANGUAGE=ta-IN
SARVAM_API_KEY=<your-sarvam-api-key>
SHOP_ID=shop_demo
DATA_DIR=./data
API_BASE_URL=http://api:8000
```

---

## 3. Running with Docker Compose (Recommended)

### Validate Compose configuration
```powershell
docker compose config --quiet
```

### Build and start all services (`web:8080`, `api:8000`, `voice:7860`)
```powershell
docker compose up -d --build
```

### Check container status and logs
```powershell
docker compose ps
docker compose logs --tail=50 api
docker compose logs --tail=50 voice
docker compose logs --tail=50 web
```

### Stop services (preserves `./data/retaivo.db`)
```powershell
docker compose down
```

> **Note:** Never run `docker compose down -v` or delete `./data/retaivo.db` unless you explicitly intend to wipe local SQLite data.

---

## 4. Running Locally Without Docker (PowerShell)

### Backend API (`services/api`, port `8000`)
```powershell
Push-Location services\api
uv sync
$env:DATA_DIR = (Resolve-Path ..\..\data).Path
$env:SAMPLES_DIR = (Resolve-Path ..\..\samples).Path
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
Pop-Location
```

### Voice Service (`services/voice`, port `7860`)
Open a second PowerShell window:
```powershell
Push-Location services\voice
uv sync
$env:API_BASE_URL = "http://127.0.0.1:8000"
$env:SHOP_ID = "shop_demo"
uv run uvicorn app.main:app --host 127.0.0.1 --port 7860
Pop-Location
```

### Frontend PWA (`apps/web`, port `5173`)
Open a third PowerShell window:
```powershell
Push-Location apps\web
npm install
npm run dev
Pop-Location
```

---

## 5. Local URLs & Health Checks

| Mode | URL | Purpose |
| --- | --- | --- |
| Docker Compose | `http://localhost:8080` | Public nginx gateway (SPA + `/api` + `/voice`) |
| Local Vite dev | `http://localhost:5173` | Frontend dev server proxying `/api` and `/voice` |

### Health & Asset Checks (Docker stack on port `8080`)
```powershell
Invoke-RestMethod http://localhost:8080/api/v1/health
Invoke-RestMethod http://localhost:8080/api/v1/config
Invoke-RestMethod http://localhost:8080/voice/health
Invoke-RestMethod "http://localhost:8080/api/v1/suppliers" -Headers @{"X-Shop-Id"="shop_demo"}
Invoke-RestMethod "http://localhost:8080/api/v1/products/resolve?q=Aavin%20Blue%20Milk%20500%20ml" -Headers @{"X-Shop-Id"="shop_demo"}
Invoke-WebRequest http://localhost:8080/pcm16-capture-worklet.js -Method Head
```

Expected:
- `/api/v1/health` → `status: ok`
- `/voice/health` → `status: ok`, `transport: websocket` (when `SARVAM_API_KEY` is set) or `none` (keyless demo mode)
- `/pcm16-capture-worklet.js` → HTTP `200`, `Content-Type: application/javascript`

---

## 6. Running Tests & Builds

```powershell
# API tests (run inside services\api so root .env does not interfere with keyless demo tests)
Push-Location services\api; .\.venv\Scripts\pytest.exe -v; Pop-Location

# Voice tests
Push-Location services\voice; .\.venv\Scripts\pytest.exe -v; Pop-Location

# Frontend unit/integration tests
npm --prefix apps\web test

# Frontend TypeScript check + Vite production bundle
npm --prefix apps\web run build
```

---

## 7. Troubleshooting

- **`Failed to load module script` for `/pcm16-capture-worklet.js`:** Ensure `apps/web/Dockerfile` copies `public/` before `npm run build` and rebuild the web image (`docker compose up -d --build web`).
- **Microphone button disabled:** Select one of the 5 languages first, ensure `/voice/health` reports `demo_mode: false` and `transport: websocket`, and open the app via `http://localhost:8080` (or HTTPS on non-localhost devices).
- **Provider quota error (`PROVIDER_QUOTA_EXCEEDED`):** Sarvam account credits are exhausted; live voice stops cleanly without reconnect loops and typed commands remain usable.
- **Keyless demo tests fail when run from repository root:** `pydantic-settings` reads `.env` from the current working directory. Run pytest from inside `services\api` or `services\voice` as shown in Section 6.
- **PowerShell command chaining error (`&&` not valid):** Use `;` between commands in Windows PowerShell 5.1, or run commands sequentially.
