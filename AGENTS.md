# RETAIVO shared engineering rules

Read contracts/ and the applicable guide in docs/ before coding. A contract
change is a reviewed change to the contract and its examples in the same PR.

- Money is integer paise in fields ending _paise; never use floating point.
- Quantities are integers and always carry an explicit unit.
- The LLM never calculates money, decides reconciliation, writes SQL, or writes
  directly to the database.
- Every mutation accepts an Idempotency-Key. Stock, money, and supplier-facing
  mutations require an owner-confirmed pending action.
- Every query and record is scoped by shop_id using X-Shop-Id.
- Every discrepancy retains source provenance: PO, invoice/document location,
  photo, and/or confirmed voice/tap event.
- Use potential discrepancy, potential shortage, and claim draft wording; never
  state supplier fault or liability as fact.
- Provider adapters must have fixture/demo mode and missing keys must not crash
  the typed demo path.
- Pin dependencies, add or update tests with behaviour changes, and run relevant
  tests before requesting review.
- Never commit .env, API keys, credentials, audio secrets, or private uploads.

## Team ownership

- M1 - Voice/AI owns services/voice/: Pipecat, Sarvam adapters, intent routing,
  voice sessions, typed fallback, tools, events, and multilingual voice tests.
- M2 - Frontend owns apps/web/: React/Vite PWA, language and device UX,
  console, import/receiving/reconciliation/claim views, and demo banner.
- M3 - Backend/integration owns services/api/: FastAPI, SQLite, seeds, imports,
  ledgers, resolver, reconciliation, claims/PDF, pending actions, audit, Compose,
  OpenAPI implementation, clean-clone testing, and integration merges.

Do not edit another owner’s implementation folder except through an agreed
integration PR. Shared files (contracts/, docs/, root Compose, and this file)
require team review.

## Git workflow

main is the stable integration branch. M1 works on feature/ai-voice, M2 on
feature/frontend, and M3 on feature/backend. Start work by pulling the latest
approved contracts, use a PR for shared changes, and never commit directly to
main. M3 owns final integration and merges approved PRs.
