# Round 2 target architecture proposal

## Service boundaries

| Service | Owner | Responsibility | Must not do |
| --- | --- | --- | --- |
| services/api | Backend | SQLite, imports, ledger, reconciliation, claims, PDFs, audit | Depend on audio/Pipecat |
| services/voice | Voice/AI | Pipecat transport, STT/TTS, routing, SSE, typed fallback | Write SQL or calculate money |
| apps/web | Frontend | React UI, mic/camera, typed fallback, SSE rendering | Call providers or calculate values |

The API prefix is /api/v1. The voice service owns voice session lifecycle and
events. Business values and mutations are supplied only by services/api.

## Round 2 runtime

Round 2 uses SQLite in ./data with a migration path to PostgreSQL later. Demo
mode works without keys: typed voice commands use the same router, document
extraction returns a fixture, and the UI labels demo mode visibly.

The target gateway routes / to web, /api to API, and /voice to voice; SSE proxy
buffering must be disabled. Choose Pipecat WebSocket or SmallWebRTC only after
a two-machine Docker transport spike. Typed fallback ships regardless.

## Current-state conflicts - deliberately not changed

1. The existing Compose file starts PostgreSQL only; it is a legacy compatibility
   scaffold, not the Round 2 database decision. The target requires a reviewed
   migration to SQLite and later web/API/voice services.
2. services/ai is an uncommitted FastAPI health scaffold using Python 3.13 and
   /health. It is structurally reusable but does not meet the services/voice
   contract (/voice/health, Pipecat, events, demo mode). Do not rename it.
3. The playbook specifies Python 3.11 for Pipecat while the existing AI scaffold
   specifies Python 3.13. Pin a tested Pipecat/Python combination before migration.

## Source-document conflicts - pending team decision

The Product Source of Truth lists PostgreSQL as the technical database choice
and presents SmallWebRTC as the preferred browser audio transport. The Round 2
Build Playbook and this requested foundation instead use SQLite for the
prototype and recommend a Docker transport spike, with WebSocket as the likely
fallback. This repository records those differences; it does not settle them
by changing the runtime. The team must approve D-001 and D-005 before the
target Compose implementation.

## Migration gate

Approve the decision log, preserve the AI scaffold history, run the transport
spike, and demonstrate typed demo mode with no keys before a runtime migration.

## Existing scaffold migration plan

Do not rename services/ai automatically. M1 first tests the chosen Pipecat and
Sarvam versions against Python 3.11 and Python 3.13, then records the supported
combination. If the team chooses to reuse code, migrate only reusable modules
from services/ai/app into a new services/voice/app package and change the
health surface from /health to /voice/health. Update services/ai/pyproject.toml
or create the new services/voice/pyproject.toml only after that compatibility
test; preserve the old lockfile until migration review is complete.

M3 replaces the root docker-compose.yml only in a dedicated infrastructure PR.
That PR must swap the PostgreSQL-only service for the documented SQLite data
volume plus web, API, and voice services, add health checks, and prove a
keyless clean-clone start. .env.example already distinguishes the target
DEMO_MODE settings from retained PostgreSQL/Round 3 variables.

## Transport experiment D-005

The Product Source of Truth prefers Pipecat SmallWebRTC for browser-to-server
audio. The Build Playbook recommends trying WebSocket first because it is more
portable in a local Docker demo, then trying SmallWebRTC across two machines.
WebSocket trades lower setup risk for audio framing and potentially higher
latency. SmallWebRTC can offer lower-latency media but needs signalling and can
need STUN/TURN outside localhost.

M1 and M2 must run the same echo/reply skeleton in Docker on two machines. Test
one spoken sentence, a streamed reply, reconnect, and typed fallback with no
provider keys. Choose exactly one transport only if it passes both hosts without
manual network changes; otherwise ship typed fallback and document the failure.
