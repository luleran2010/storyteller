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

## Design

The screens follow the Penpot file "Storyteller prototype" (boards S1a–S8b on page "03 Screens", components on
"02 Components"). `DESIGN_AUDIT.md` compares every board with the app and records how each difference was resolved.
`node scripts/capture-screens.mjs <dir>` (with `npm run dev:mock` running) captures every designed state at 1440 × 900
as a screenshot and a structural outline, for checking a screen against its board.

## Navigation and guidance

- The sidebar groups the pages by workflow stage (Sources · Calculate · Publish · Ask) with counters of waiting work in
  the current project scope; `[` or the button at its foot collapses it (automatic below 1100 px).
- Search doubles as a quick switcher: Ctrl+K or `/`. `?` opens the help drawer; `g` then a letter goes to a page.
- List filters live in the URL (`useUrlFilters`); coming back from a detail page restores the list's filters and scroll.
- Each page shows a one-time tip (dismissable; "Show page tips again" in the help drawer); the Overview has a
  role-aware Getting started checklist. The text for all of it is in `src/lib/guide.ts`.

## Known gaps (need backend work)

The screens follow `docs/storyteller_frontend_plan.md` phases F0-F5 and the Penpot design. These parts are built but
shown disabled, read-only or derived from other endpoints, because the API has no endpoint for them yet:

- top bar: global search (matches pages, actions, recent items and the cached document, calculation and entity lists in
  the browser instead) and help content (page guides, workflow, glossary and shortcuts live in `src/lib/guide.ts`)
- profile editing (source rules, plausibility, lexicon, project definitions and rules with preview, create/archive
  project), claim owners and attached evidence, document upload with job progress,
  users management
- chat: creating an issue from an answer, model selection, starter questions from the profile
- documents: project memberships are read per project (one members request per active project)
- data issues: keeping an issue open with a status such as "needs supplier contact"
- narratives: languages other than the profile's (requests are English only), regenerate with instructions, version counter and
  repair count, comments anchored to a paragraph, a source appendix
  in the PDF export, version diff for outdated narratives; stored narrative citations have no offsets or uncited list
  (uncited numbers are not greyed)
- projects: owner and description
- overview: per-quarter figures and trends
- answers stored before the citation offset fix can carry a `written_start` one character early; the frontend
  re-aligns the number
