# RETAIVO Web

React/Vite frontend owned by M2. The app uses contract fixtures in MSW mock
mode by default and can switch to live APIs with `VITE_USE_MOCKS=false`.

## Commands

- `npm run dev` — start the local app
- `npm test` — run Vitest unit tests
- `npm run build` — create the production bundle
- `npm run lint` — run Oxlint

Set `VITE_USE_MOCKS=false` to bypass MSW and connect to configured live routes.
