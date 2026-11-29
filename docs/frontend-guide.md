# Frontend handoff

**Owner:** Frontend. **Owns:** apps/web/. **May edit:** UI code, mocks based on
contracts/examples/, and frontend documentation. **Must not edit:** services/api,
services/voice, or contracts without team agreement.

First task: create the React/Vite shell against mocks with five equal language
choices, a visible typed-command fallback, and a demo-mode badge. Use the SSE
schema for the voice console and render ambiguity, confirmation, provenance,
and error states.

Required tests: formatter tests for paise, SSE reconnect/card rendering, and a
mocked golden-path smoke test at 390 px. Done means the golden path is clickable
with contract fixtures and no provider key. Do not claim the app runs until the
scaffold exists.
