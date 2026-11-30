# Voice/AI handoff

**Owner:** Voice/AI. **Owns:** services/voice/. **May edit:** Pipecat, provider
adapters, router, templates, event code, and voice tests. **Must not edit:** API
business rules/database code, frontend implementation, or contracts without review.

The browser transport contract is documented as `retaivo.pcm16.v1` in
`architecture.md` and `contracts/voice-websocket.schema.json`. Verify the
serializer and audio lifecycle against the pinned Pipecat runtime with the
frontend owner. Before keys are available, keep sessions, SSE, and typed text
working so typed input exercises the same deterministic router.

Required tests: intent/slot routing on utterance fixtures, SSE and WebSocket
control-schema validation, PCM16 serializer framing, clarification and
confirmation behaviour, and provider-off demo mode. Done means typed demo mode
works with no keys; voice transport is not done until an actual Sarvam
microphone-to-action-to-playback flow passes on two Docker hosts. Proposed run
command: `uv run uvicorn app.main:app --port 7860`.

## Phase 3 multilingual implementation audit

The pinned runtime is `pipecat-ai==1.14.0`. Its installed Sarvam realtime STT
adapter uses `settings.language=None` to send `language_code=auto`; it uses
`endpointing="vad"` for provider-side turn detection and emits Pipecat
`ProposedUserStartedSpeakingFrame` / `ProposedUserStoppedSpeakingFrame`.
`UserTurnProcessor(ExternalUserTurnStrategies())` resolves those proposals,
performs the interruption, and waits for the resulting transcript. No Silero or
other competing local VAD is configured.

`SarvamTTSService.Settings` takes `voice`, not `voice_id`. The voice service now
uses v4 persona IDs with `bulbul:v4-flash`, `language=<session language>`,
`min_buffer_size=30`, and 24 kHz output. Bare legacy speaker names are not
valid Bulbul v4 Flash persona IDs.

| Selected UI language | Session and TTS language | STT model / language setting | TTS model / configured persona | Package and provider-doc support | Live evidence |
| --- | --- | --- | --- | --- | --- |
| English | `en-IN` | `saaras:v4` / auto detection | `bulbul:v4-flash` / `dev_en_conversational` | Supported | Blocked: no Sarvam key |
| Hindi | `hi-IN` | `saaras:v4` / auto detection | `bulbul:v4-flash` / `aditya_hi_conversational` | Supported | Blocked: no Sarvam key |
| Tamil | `ta-IN` | `saaras:v4` / auto detection | `bulbul:v4-flash` / `gokul_ta_narration` | Supported | Blocked: no Sarvam key |
| Telugu | `te-IN` | `saaras:v4` / auto detection | `bulbul:v4-flash` / `kavitha_te_narration` | Supported | Blocked: no Sarvam key |
| Kannada | `kn-IN` | `saaras:v4` / auto detection | `bulbul:v4-flash` / `shubh_en_narration_gentle` | Supported; Bulbul allows a v4 persona with any supported language | Blocked: no Sarvam key |

Sarvam documents all five BCP-47 codes for both Saaras v4 and Bulbul v4 Flash,
as well as 16 kHz mono realtime STT and 24 kHz Linear16 output. It also
recommends passing a specific STT language when it is known. The repository
rule currently requires `language=None` (automatic detection), which conflicts
with the Phase 3 request that the selected language reach STT. This has not
been silently changed: the team must choose either the existing auto-detect
policy or explicit per-session STT language configuration before claiming the
strict language-propagation requirement is complete.

Provider references: [realtime STT](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/realtime-streaming),
[STT language codes](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/how-to/specify-language-codes),
and [Bulbul v4 Flash](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/best-practices).

## Implemented multilingual routing, conversational memory, and WebSocket lifecycle

- **WebSocket cleanup & reconnection (`services/voice/app/main.py`):** Registers Pipecat `on_client_disconnected` and `on_session_timeout` handlers on `FastAPIWebsocketTransport` to call `runner.cancel(...)` idempotently and release ownership-tracked `active_websocket_sessions` registrations in `finally`. Simultaneous duplicate WebSockets are rejected with `VOICE_SESSION_BUSY` (close `1013`), while normal stop → start reconnects cleanly on the same HTTP session without refreshing the page.
- **Quota error handling:** `TTSLifecycleProcessor` detects upstream billing/quota errors (`402`, `quota_exceeded`, `Credits exhausted`), emits a sanitized non-recoverable `PROVIDER_QUOTA_EXCEEDED` error, marks `session.quota_exhausted = True`, shuts down the pipeline, and keeps typed commands available.
- **Multilingual intent & product resolution:** Deterministic rules support English, Tamil, Hindi, Telugu, Kannada, and codemix queries for customer balances and product prices/brands/pack sizes. Unmatched utterances fall back to schema-validated `sarvam-105b-conversations` when `SARVAM_API_KEY` is configured.
- **Session-scoped conversational memory:** Stored per `VoiceSessionState` (never globally). Resolves clarification replies (*"The 1 litre one."*, *"Anna Nagar"*), attribute follow-ups (*"And its price?"*, *"And its brand?"*, *"Tell me the pack size."*, Tamil *"இதோட விலை என்ன?"*, Hindi *"इसका ब्रांड क्या है?"*), and topic shifts (*"What about Amul?"*) while always fetching authoritative prices/balances from `services/api`.
