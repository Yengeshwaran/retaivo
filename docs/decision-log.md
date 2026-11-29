# Decision log

| ID | Status | Decision / issue | Owner / next gate |
| --- | --- | --- | --- |
| D-001 | Agreed; source conflict reconciled | Round 2 uses SQLite in ./data; PostgreSQL is a production/Round 3 migration target. | M3: implement in a dedicated Compose migration PR |
| D-002 | Agreed | services/api owns writes, arithmetic, provenance, and PDFs. | M3: implement against contracts |
| D-003 | Agreed | services/voice owns orchestration; it never calculates or writes SQL. | M1: create after compatibility test |
| D-004 | Agreed | Use /api/v1, X-Shop-Id, prefixed IDs, paise, and idempotency. | All: review contracts before coding |
| D-005 | Unresolved; source conflict | WebSocket versus SmallWebRTC. Source of Truth favors SmallWebRTC; playbook favors a Docker spike and likely WebSocket. | Voice + Frontend: two-host Docker spike |
| D-006 | Unresolved | Existing Python 3.13 conflicts with playbook Python 3.11. | Voice/AI: pin and test Pipecat combination |
| D-007 | Migration required | Existing services/ai and PostgreSQL Compose are preserved legacy scaffolds. | Do not rename/replace without reviewed migration PR and clean-clone validation |

No proposed architecture in this file changes the current runtime by itself.
