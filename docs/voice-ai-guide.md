# Voice/AI handoff

**Owner:** Voice/AI. **Owns:** services/voice/. **May edit:** Pipecat, provider
adapters, router, templates, event code, and voice tests. **Must not edit:** API
business rules/database code, frontend implementation, or contracts without review.

First task: complete the Docker transport spike with the frontend owner, then
write the winning transport and exact pinned Pipecat version in architecture.md.
Before keys are available, implement sessions, SSE, and typed text so typed
input exercises the same router.

Required tests: intent/slot routing on utterance fixtures, event-schema
validation, clarification and confirmation behaviour, and provider-off demo
mode. Done means typed demo mode works with no keys; voice transport is not done
until it passes on two Docker hosts. Proposed run command:
uv run uvicorn app.main:app --port 7860.
