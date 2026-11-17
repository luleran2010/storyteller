# Storyteller web app

Vue 3 + TypeScript + Vite frontend for the Storyteller API (`docs/storyteller_frontend_plan.md`).

```bash
npm install
npm run dev          # http://localhost:5173, proxies /api to `uv run storyteller serve` on :8000
npm run dev:mock     # http://localhost:5174, recorded fixtures and SSE streams, no backend or model needed
npm test             # unit tests (Vitest)
npm run e2e          # end-to-end tests (Playwright, against the mock API, uses installed Edge)
npm run build        # type check and production build into dist/
```

- `src/theme/tokens.json` is the Penpot token export (F0a); `npm run tokens` turns it into `src/theme/tokens.css`.
- `src/api/schema.d.ts` is generated with `npm run api:types` from the running API's OpenAPI schema.
  Responses are still untyped dicts in the API, so `src/api/types.ts` holds their shapes until the backend
  declares response models.
- `mock/fixtures/` is recorded with `node scripts/record-fixtures.mjs` against a running API;
  `mock/streams/*.sse` are recorded chat and draft streams (`<name>.match.txt` lists the keywords that select one).
- Demo accounts come from `config/demo_users.yaml` (password `demo`).
