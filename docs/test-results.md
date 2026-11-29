# Test results

## Existing scaffold validation - current audit

| Check | Result | Scope |
| --- | --- | --- |
| uv run pytest in services/ai | Pass: 1 test | Existing AI health scaffold |
| AI /health temporary start/request/stop | Pass | Existing AI health scaffold |
| docker compose config with validation-only password | Pass | Current PostgreSQL-only Compose |
| Contract YAML/JSON parse | Pass | Proposed OpenAPI and JSON schemas/examples |
| git diff --check | Pass | Shared-foundation changes |
| OpenAPI structural validation | Pass | openapi-spec-validator on contracts/openapi.yaml |
| UI event schema | Pass: 9 event examples | Every required SSE event type |
| Tool schema | Pass | Approved voice-tool envelope |
| OpenAPI workflow examples | Pass: 9 examples | Schema-backed request/response fixtures |
| Seed workbook | Pass | XLSX sheets and ambiguity/discrepancy fixture cells read back |
| Fixture syntax | Pass | YAML, JSON, and SVG parse |
| Credential-pattern scan | Pass | No API-key/private-key patterns; .env absent |

The spreadsheet authoring runtime created a workbook in memory but failed while
exporting in this environment. The bundled Python XLSX writer generated the
fixture as the documented fallback; its saved workbook content was read back.

The target Round 2 web/API/voice stack does not exist yet and has not been
started or claimed working. Next: contract/schema checks, owner tests, then a
clean-clone target Compose test.
