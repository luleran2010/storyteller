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

## Known gaps (need backend work)

The screens follow `docs/storyteller_frontend_plan.md` phases F0-F5. These parts are shown disabled or read-only
because the API has no endpoint for them yet:

- response models: the API returns plain dicts, so response types live in `src/api/types.ts` instead of being generated
- profile editing (source rules, plausibility, lexicon, project definitions and rules with preview, create/archive
  project), claim decisions, document upload with job progress, users management
- chat: creating an issue from an answer, model selection, starter questions from the profile
- data issues: keeping an issue open with a status such as "needs supplier contact"
- narratives: templates, entities/length/language in the request, regenerate with instructions, version diff for
  outdated narratives; stored narrative citations have no offsets or uncited list (uncited numbers are not greyed)
- overview: per-quarter figures and trends
- backend bug: `written_start` in chat citation reports can include a leading space (`chat/citations.py` number
  pattern); the frontend re-aligns the number
