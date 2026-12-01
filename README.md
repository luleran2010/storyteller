# Sustainability Storyteller

Traceable answers and narratives over fractured engineering and sustainability data.

Storyteller reads a company's documents and data tables (EPDs, supplier questionnaires, emails, methodology notes,
test reports, telemetry, facility files) and turns them into answers, customer stories and report text in which
**every number is cited or computed by code**. It knows which source is current and authoritative, flags conflicts,
gaps and implausible values, and checks that each sentence states its numbers in the right frame (period, method,
scope, basis).

The demo company is **Wartsilli Oyj**, a fictional marine engine maker. Its documents live in a separate synthetic
corpus repository (https://github.com/luleran2010/wartsilli-corpus). This repository ships a ready-built workspace for it, so the app runs without the corpus.

## What it does

- **Document catalog and entity index.** Classifies documents by type, version and status (current, superseded,
  expired) and resolves aliases to canonical entities (products, vessels, sites, suppliers, people).
- **Fact table with source rules.** Extracts facts from documents (rules first, local LLM for emails and notes),
  applies the profile's source precedence, and raises data issues for conflicts, implausible values, coverage gaps and
  missing context.
- **Calculation modules with traces.** Scope 1/2 operations, Scope 3 Category 11 use phase and FuelEU Maritime
  (Regulation (EU) 2023/1805, per vessel) are code. Every result is a trace graph of steps back to the cited inputs.
  The LLM never does arithmetic.
- **Answers, chat and narratives.** A question answerer, a consulting chat with tools, and narrative drafting for
  customer, management and report audiences. Each runs citation checks, sentence consistency checks and a claim guard
  against unapproved environmental claims. Narratives go through plan review, draft, review and approval, and export
  to PDF.
- **Projects.** Projects group documents, facts, traces, narratives and conversations. A project can carry its own
  assumptions, which apply only inside that project and never reach company-level figures.
- **Calculation-module generator** (development time). Drafts a spec from a methodology or regulation document,
  generates the module from the reviewed spec, validates it against worked examples and registers it.

## Repository layout

| Path | Contents |
|---|---|
| `src/storyteller/` | Python package: `ingest`, `entities`, `facts`, `store`, `calc`, `tracecalc`, `projects`, `orchestrator`, `writer`, `chat`, `codegen`, `api`, `cli.py` |
| `web/` | Vue 3 + TypeScript + Vite frontend (see [web/README.md](web/README.md)) |
| `config/` | Runtime settings, demo accounts, default writer lexicon. No company data |
| `profiles/wartsilli/` | Company profile: document types, entities, source rules, plausibility ranges, calculation modules, projects, narrative templates |
| `prompts/` | Every LLM prompt as its own Markdown file |
| `workspaces/wartsilli/` | Versioned demo workspace: SQLite stores, embedding and extraction caches, calculation traces |
| `scripts/` | Evaluation harnesses (answers, chat, narratives) |
| `tests/` | pytest suite, including the ported FuelEU tests and generated-module tests |
| `runs/` | Run outputs (ignored); [runs/README.md](runs/README.md) keeps the results table |
| `docs/` | Implementation plan, frontend plan, Penpot prototype plan and screen exports, PDF export of the first Figma prototype |

## Requirements

- Python 3.11+ and [uv](https://docs.astral.sh/uv/)
- Node.js and npm, for the web app
- [Ollama](https://ollama.com/) with `gemma4:12b` and `nomic-embed-text`, for anything that calls a model (chat,
  answers, narrative drafting, ingest). Browsing the demo workspace in the app works without it.
- Optional: the `wartsilli-corpus` repository checked out next to this one (`../wartsilli-corpus`), for re-ingesting
  and for the corpus tests
- Optional: Claude credentials (`ANTHROPIC_API_KEY`), for the calculation-module generator. Without them it falls back
  to a local Ollama model (`--local-model`).

## Quick start

```bash
uv sync                     # add --extra pdf for PDF export
cd web && npm install && cd ..

ollama pull gemma4:12b
ollama pull nomic-embed-text
```

Run the API and the web app in two terminals:

```bash
uv run storyteller serve --port 8000
npm --prefix web run dev            # http://localhost:5173, proxies /api to :8000
```

Sign in with one of the demo accounts in [config/demo_users.yaml](config/demo_users.yaml) (one per role: analyst,
head of sustainability, engineer, sales, auditor, admin; password `demo`).

To work on the frontend without a backend or model, `npm --prefix web run dev:mock` serves recorded fixtures on
http://localhost:5174.

## Command line

```bash
uv run storyteller ingest                        # rebuild catalog, entities, facts, store and project members (needs the corpus)
uv run storyteller ingest --mock                 # same, with fake embeddings and no Ollama
uv run storyteller catalog --status current      # list documents with type and derived status
uv run storyteller entities [ID]                 # list entities, or show one
uv run storyteller project ID                    # list a project's members
uv run storyteller ask "What is the use-phase total for 2025?" [--project ID] [--json]
uv run storyteller suggest-projects              # LLM project suggestions for unassigned documents, to confirm in the app
uv run storyteller serve [--host H] [--port P]   # HTTP API
uv run storyteller codegen spec DOC --module M --name N --version V --scope S --out SPEC.yaml
uv run storyteller codegen build SPEC.yaml [--register]
```

`--workspace` / `-w` selects a workspace other than the default.

## Configuration

[config/settings.yaml](config/settings.yaml) defines the workspaces, the Ollama models and retrieval settings.
Relative paths resolve against the repository root. Environment overrides:

| Variable | Overrides |
|---|---|
| `STORYTELLER_CORPUS_<WORKSPACE>` | corpus folder (default `../wartsilli-corpus/corpus_demo`) |
| `STORYTELLER_PROFILE_<WORKSPACE>` | profile folder (default `profiles/wartsilli`) |
| `STORYTELLER_DATA_<WORKSPACE>` | data directory with stores, caches and traces (default `workspaces/wartsilli`) |
| `OLLAMA_HOST` | Ollama address |

Everything company-specific lives in the profile, so a new company is a new `profiles/<id>/` folder and a new entry
under `workspaces:`. The core package has no company-specific code.

## Tests

```bash
uv run pytest
uv run ruff check
npm --prefix web test               # Vitest unit tests
npm --prefix web run e2e            # Playwright against the mock API
```

Tests marked `corpus` skip themselves when the `wartsilli-corpus` repository is not found. The suite points them at
the full 137-file corpus, while the app reads the smaller demo corpus. One test fails if any runtime module opens the
corpus's answer key (`truth/`) or evaluation files (`eval/`); the system must never read them.

## Evaluation

The harnesses in `scripts/` sit outside the system under test. They send the corpus repository's development
questions, chat scenarios and narrative requests to the system and write runs that are scored in the corpus
repository:

```bash
uv run python scripts/run_eval.py --name <run>
uv run python scripts/run_chat_eval.py --name <run> [--scenarios]
uv run python scripts/run_narratives.py --name <run>
```

[runs/README.md](runs/README.md) records every scored run with its results, the open failures and the validation of
the calculation modules against the methodology notes.

## Prototype

The first version of the prototype was designed in Figma:

- Figma design: [Sustainability Storyteller 1](https://www.figma.com/design/pXaL86C3hiV6YlKzOIzJwW/Sustainability-Storyteller-1?node-id=2-3933&t=RtguEPUZUn5nEPuA-1)
- PDF export: [docs/design/figma-prototype-v1.pdf](docs/design/figma-prototype-v1.pdf)

## Further reading

- [docs/storyteller_implementation_plan.md](docs/storyteller_implementation_plan.md): architecture, component
  specifications, hard rules and roadmap
- [docs/storyteller_frontend_plan.md](docs/storyteller_frontend_plan.md): web app and HTTP API
- [web/README.md](web/README.md): frontend scripts, design audit and known gaps
