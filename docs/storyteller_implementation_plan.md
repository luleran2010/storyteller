# Sustainability Storyteller: implementation plan

Version 2, 2026-11-16. Written for the session that implements the system. This document is self-contained:
everything needed to start is described here or in the referenced folders.

**Changes from version 1** (from `claude/storyteller_plan_change_proposal.md`, decisions of 2026-11-16):

- **Projects as categories** (full option): a project groups any objects (documents, entities, facts, traces,
  narratives, conversations, issues, claims). New section 5.9; changes in 3, 4, 5.2-5.8, 7, 8, 9.
- **Project-specific assumptions:** a project may carry its own assumption values (for example a customer's load
  profile in a tender). They apply only inside that project and never enter reported totals (rule 6, 5.4, 5.9).
  This replaces the proposal's "what-if traces" option.
- **Sentence-level validation** (full option): qualifiers on every value (5.1) and a shared consistency checker
  for chat, answers and narratives (new section 5.10). Narratives with unresolved flags need an override with a
  reason to be approved (soft gate, 5.7).
- **Frontend decisions reflected here:** PDF export only (5.7), seeded demo accounts (`config/demo_users.yaml`),
  English-only writer lexicon (5.10).

File names: in the claude.ai project this document is `claude/storyteller_implementation_plan_v2.md` and the
frontend plan is `claude/storyteller_frontend_plan_v2.md`. In the repository they are
`docs/storyteller_implementation_plan.md` and `docs/storyteller_frontend_plan.md`; references in both plans use
the repository names.

---

## 0. How to use this document

**Scope of the implementing session:** build the Storyteller system (knowledge layer, calculation modules,
answering and narrative generation, consulting chat, and the calculation-module generator). Do **not** change the
synthetic data generator; it lives in its own repository and session. If more or different test data is needed,
write the request down (section 9.3) and it will be produced there.

**Existing assets**

| Asset | Location | What it is |
|---|---|---|
| Synthetic corpus repo | `C:\Users\luler\Development\wartsilli-corpus` | Fictional OEM "Wartsilli Oyj": `corpus/` (137 files, git tag `stage-137`), `truth/` (answer key), `eval/` (13 dev questions, 12 held-out questions, defects, baseline results), `baseline/` (naive RAG + scorer) |
| FuelEU library | `C:\Users\luler\Development\nordwerk\backend\src\fueleu` | Traceable pydantic calculation graph for FuelEU Maritime (Regulation (EU) 2023/1805), generated with Claude: `trace.py`, `graph.py`, `calc/`, `factors/`, `models.py`, `assess.py`, `flexibility.py`, `pooling.py` |
| Kompass chat agent | `C:\Users\luler\Development\nordwerk\backend\src\kompass` | Chat agent over FuelEU traces, generated with Claude: agent loop with tools, `{{F3}}` fact references, citation checker with one repair round, FastAPI + SSE server, single-page UI. Basis for the consulting chat (5.8); may be copied and modified |
| Frontend plan | `docs/storyteller_frontend_plan.md` (this repo, version 2) | Web application and HTTP API for companies; built on this plan |
| Local models | Ollama on the developer laptop | `gemma4:12b` (chat), `nomic-embed-text` (embeddings) |

**Hard rules**

1. The system under test reads **only** `corpus/` and its own `config/`/`profiles/`. It must never read
   `truth/`, `eval/defects.json`, `eval/questions.jsonl`, `eval/questions_heldout.jsonl` or
   `eval/chat_scenarios.jsonl`. Violating this makes every score meaningless.
   Add a test that fails if any runtime module opens a path under `truth/` or `eval/`.
2. **The language model never does arithmetic.** Every number in an answer or narrative is a `CalcStep`
   produced by code, or a value quoted from a document with its source. This includes changes, ratios and shares
   (5.10 check C2).
3. Runtime is local (Ollama). Development-time tools (the code generator, section 6) use Claude.
4. Nothing company-specific in the core packages. Wartsilli lives in `profiles/wartsilli/`.
5. The FuelEU library and the Kompass chat agent may be **copied and modified** into the new codebase (permission
   given by their owner). Keep the FuelEU tests passing after the move.
6. **Project assumptions never leak into reported figures.** A value that is valid only inside a project
   (5.9) is used only in calculations run in that project's scope. Company-level reported totals (overview,
   annual report narratives, scoring runs without a project) are computed from company-level facts only. Add a
   test for this.

---

## 1. Goal and success criteria

The system turns fractured engineering and sustainability information into **correct, traceable answers and
narratives**: it knows which source is current and authoritative, notices conflicts and gaps, computes figures
with code, cites every number, and states each number in its correct frame (period, method, scope, basis).

**Measured on** `eval/questions.jsonl` (13 questions) with `baseline/score.py` (deterministic checks,
retrieval recall, citation recall, trap citations, optional LLM judge).

| Run | Checks passed | Judge mean | Trap citations | Notes |
|---|---|---|---|---|
| Naive RAG baseline (`rag_baseline`, stage-137 corpus) | 7/13 | 1.38 | 0 | retrieval recall 0.60, citation recall 0.53 |
| Target after phase 2 | >= 10/13 | >= 1.6 | 0 | Q08, Q10 fixed |
| Target after phase 3 | >= 12/13 | >= 1.7 | 0 | Q06, Q12, Q13 fixed |
| Target after phase 4 | 13/13 | >= 1.8 | 0 | Q09 fixed, Q03/Q08 explain conflicts |

Baseline failures and their cause (observed on the earlier 50-file corpus; re-check against `eval/results/rag_baseline.jsonl` for stage-137):

| Q | Type | Baseline behaviour | Fixed by |
|---|---|---|---|
| Q06 | calculation | needs rated power + SFOC interpolated at 65% load + v3 assumptions + emission factor (W-38, container; not stated anywhere) | Calculation modules (5.5) |
| Q08 | reconciliation | Retrieved EPD and questionnaire, chose questionnaire value | Source rules (5.4) |
| Q09 | normalisation | Noticed implausibility, no reason, no EPD value | Plausibility checks (5.4) |
| Q10 | version awareness | Used expired 2021 EPD; current EPD not retrieved | Catalog (5.2) + entity index (5.3) |
| Q12 | coverage | Claimed telemetry complete (9 of 12 months present) | Structured store + completeness checks (5.5) |
| Q13 | aggregation | Said information missing (it is in the Q3 update and the facility files) | Entity/topic routing (5.3) + structured store (5.5) |

---

## 2. The corpus in brief (what the system must handle)

Stage-137 (git tag `stage-137`): 137 files = 68 documents (~72k words, generated with gemma4:12b) + 69 tables.

- **Documents** (68, Markdown/TXT/EML): methodology notes (Category 11 v3 and archived v2, Scope 1/2 operations),
  FAT reports for 10 engines, 14 supplier EPD summaries (+ 2 archived, expired EPDs), 9 supplier email threads,
  6 customer email threads, 3 tender requests + 3 draft answers, 7 meeting notes (assumptions workshop, supplier
  data review, claims review board, fleet data review, 3 tender kickoffs), 6 service reports, quarterly updates
  Q1-Q3 and a full-year summary.
- **Tables** (69, CSV/XLSX): test-bench curves (10), vendor spend, 24 supplier carbon questionnaires, vessel
  telemetry (20), shipowner voyage reports with MRV scope per voyage (6), deliveries (full year + by quarter),
  facility energy (6), claim register.
- **Entities:** 10 engine models (W-14 ... W-50DF, incl. dual-fuel W-32DF/W-34DF/W-50DF and gas engine W-25SG),
  40 suppliers (S01-S40, "Supplier A Oy" ... "Supplier AN Oy"), 25 vessels (V01-V25, named), 6 customers (K1-K6),
  6 sites, 3 tenders (T1-T3), 11 people, 4 sustainability claims (C01-C04).
- **Planted defects** (24): conflicting values (supplier emails, questionnaires, a service report vs telemetry),
  unit mismatches, superseded EPDs, archived methodology still marked approved, test exports without conditions,
  telemetry gaps, a tacit fact in meeting notes, rejected claim used by sales (two threads), outdated v2
  assumptions in a customer email, an incomplete LNG claim. **Version trap:** Q1 and Q2 updates use methodology v2,
  Q3 and the full-year summary use v3.
- Sales and sustainability use **different segment names** ("Merchant - Container" vs "container vessels").
- **Natural projects** (5.9): the three tenders T1-T3 (request, draft answer, kickoff notes, quoted products), the
  annual reporting 2025 (methodology notes, quarterly updates, facility files, full-year summary) and the
  customer FuelEU story for the six vessels with voyage reports.

The defect list is the specification of what the knowledge layer must detect. Do not read `eval/defects.json`
at runtime; it may be used in tests that measure detection recall.

---

## 3. Architecture

```mermaid
flowchart TB
    corpus[("corpus/<br/>documents + tables")]
    profile[["Company profile: config/ + profiles/company/<br/>document types, entities, source rules,<br/>plausibility ranges, calc modules,<br/>projects, writer lexicon"]]

    subgraph knowledge ["Knowledge layer - text documents"]
        direction LR
        I["1 Ingest + catalog<br/>type, date, version, status"] --> E["2 Entity index<br/>aliases to canonical ids"] --> F["3 Fact table<br/>rules, conflicts, plausibility,<br/>project assumptions"]
    end

    subgraph numbers ["Numbers layer - tables"]
        direction LR
        S["4a Structured store<br/>SQLite + completeness checks"] --> M["4b Calculation modules<br/>every result is a Trace<br/>with qualifiers"]
    end

    P["Project index<br/>categories over all objects<br/>(rule / derived / manual)"]

    corpus --> I
    corpus --> S
    F -- "resolved facts as inputs<br/>(company or project scope)" --> M
    profile -.-> knowledge
    profile -.-> M
    profile -.-> P
    I --> P
    F --> P
    M --> P

    F --> O["5 Orchestrator<br/>route question, gather evidence, call tools"]
    M --> O
    P -. "scope" .-> O
    O --> W["6 Answer / narrative writer (LLM)<br/>claim guard, number checks,<br/>sentence checks"]
    W --> OUT[/"Answer + citations + Trace graph"/]
    F --> CH["7 Consulting chat (from Kompass)<br/>tools over facts, traces, documents, projects;<br/>fact references + citation + sentence check"]
    M --> CH
    P -. "scope" .-> CH
    CH --> OUT

    subgraph dev ["Development time"]
        direction LR
        D["Regulation or<br/>methodology document"] --> G["Calc-module<br/>generator agent"] --> MOD["Calc module<br/>code + tests"]
    end
    MOD -. "registered" .-> M
```

How to read it: text documents flow through the knowledge layer (steps 1-3) and tables through the numbers layer
(4a-4b); resolved facts become the inputs of the calculation modules; the orchestrator (5) combines both, and the
writer (6) produces the answer with citations and the calculation trace. The project index collects memberships
from the catalog, facts and traces, and gives the orchestrator, writer and chat an optional scope. Dashed lines
are configuration, scope and development-time inputs, not runtime data flow.

**Design principles**

- **Everything is evidence with provenance.** A document chunk, a table cell, an extracted fact and a computed
  value all carry `source`, `status` and (for computed values) a dependency trace.
- **Every value carries its frame.** Facts and calculation steps carry qualifiers (period, method, scope, basis,
  entity, project), derived by code. The writer checks sentences against them (5.10).
- **Deterministic first, LLM second.** Rules, parsers and SQL do what they can; the LLM is used for extraction
  of unstructured text, routing, and writing. LLM outputs are always validated against a pydantic schema.
- **Config over code.** Document types, entity aliases, source priority, plausibility ranges, projects, the
  writer lexicon and the list of calculation modules are YAML in a company profile.
- **Projects scope, they do not rewrite.** A project filters what is retrieved and shown. The only values that
  change inside a project are its declared project assumptions (5.9), and they stay inside the project (rule 6).

---

## 4. Repository layout

New repository, e.g. `C:\Users\luler\Development\storyteller` (sibling of `wartsilli-corpus`).

```
storyteller/
  pyproject.toml
  config/
    settings.yaml                 # corpus_path, models, top_k, paths; no company data
    demo_users.yaml               # seeded demo accounts, one per role (frontend plan 6)
    writer_lexicon.yaml           # default English lexicon for sentence checks (5.10)
  profiles/
    wartsilli/
      profile.yaml                # reporting date, company name, language
      document_types.yaml         # how to recognise each document type + which fields to extract
      entities.yaml               # entity types and seed aliases (optional; most are discovered)
      source_rules.yaml           # precedence per attribute; which attributes projects may override
      plausibility.yaml           # value ranges per attribute and unit
      calc_modules.yaml           # which calculation modules are active, and their input bindings
      projects.yaml               # projects, membership rules, project assumptions (5.9)
      writer_lexicon.yaml         # direction words, hedges, achievement verbs, periods, scopes (5.10)
  src/storyteller/
    tracecalc/                    # generalised from fueleu.trace + fueleu.graph (5.1)
    ingest/                       # loaders, chunking, catalog (5.2)
    entities/                     # entity index (5.3)
    facts/                        # extraction, rules, conflicts, plausibility, project assumptions (5.4)
    store/                        # SQLite structured store, completeness checks, trace index (5.5)
    calc/                         # calculation module API + registry (5.5)
      modules/
        fueleu/                   # ported FuelEU library
        cat11_use_phase/          # Scope 3 Category 11 per methodology note
    projects/                     # project index, membership rules, derivation (5.9)
    orchestrator/                 # routing, evidence assembly, tool calling (5.6)
    writer/                       # answers and narratives, claim guard, PDF export (5.6, 5.7)
    chat/                         # consulting chat ported from Kompass (5.8); consistency.py (5.10)
    api/                          # FastAPI layer for the web app (frontend plan, section 5)
    codegen/                      # calculation-module generator agent (section 6)
    llm.py                        # Ollama client (chat, embed, JSON-schema output)
  prompts/                        # every prompt as a separate file
  web/                            # Vue frontend (frontend plan)
  tests/
    fixtures/consistency/         # sentence-check fixtures (5.10), shared with the frontend
  runs/                           # run outputs (answers + traces/), scored with wartsilli-corpus/baseline/score.py
```

Answers for scoring are written in the same JSONL format as `wartsilli-corpus/baseline/rag_baseline.py`
(`id`, `question`, `answer`, `retrieved: [{file, score}]`), into `wartsilli-corpus/eval/results/<run>.jsonl`,
then scored with `python baseline/score.py <run> --judge` in the corpus repo. Scoring runs use **no project
scope** (company level), so rule 6 also protects the scores.

---

## 5. Component specifications

### 5.1 `tracecalc`: traceable calculation core (from the FuelEU library)

Copy `fueleu/trace.py` and `fueleu/graph.py` (+ `graph_template.html`) into `storyteller/tracecalc/` and
generalise:

- Keep `CalcStep` (frozen, `Decimal` value, `unit`, `kind`, `formula`, `legal_ref`, `source`, `inputs`,
  `depends_on`, `notes`) and `Trace` (`record`, `lineage`, `explain`, `link_upstream`).
- **Add `evidence`** to `CalcStep`:

  ```python
  class Evidence(BaseModel):
      source: str                    # corpus-relative path
      locator: str | None = None     # section heading, sheet/cell, line range
      status: Literal["current", "superseded", "expired", "unknown"] = "unknown"
      doc_date: date | None = None
      quote: str | None = None       # short verbatim snippet the value was read from

  class Alternative(BaseModel):     # a rejected competing value
      value: Decimal; unit: str
      evidence: Evidence
      reason: str                    # "questionnaire overruled by valid EPD (rule supplier_pcf)"

  # CalcStep gains:
  evidence: tuple[Evidence, ...] = ()
  alternatives: tuple[Alternative, ...] = ()
  ```

  Keep `source` for backward compatibility (= `evidence[0].source`).
- **Add `Qualifiers`** (used by the sentence checks, 5.10). They are derived by code, never by the LLM:

  ```python
  class Qualifiers(BaseModel):
      period: str | None = None      # "2025", "2025-Q3", "2025-YTD-Q3"
      method: str | None = None      # module + reference version, e.g. "cat11 v3"
      scope: str | None = None       # profile vocabulary: "scope1", "scope2", "cat11", "fueleu", ...
      basis: Literal["reported", "calculated", "what_if", "assumption",
                     "project_assumption", "default_factor"] = "calculated"
      entity: str | None = None      # canonical entity id
      project: str | None = None     # set only for project-scope calculations (5.9)

  # Trace gains:
  qualifiers: Qualifiers             # trace-level defaults
  # CalcStep gains:
  qualifiers: Qualifiers | None = None   # step-level override; else inherited from the trace
  def effective_qualifiers(step) -> Qualifiers: ...
  ```

  `basis` of a step follows from `CalcStep.kind` (`input` from a document -> `reported`, `constant`/`factor`
  from a default table -> `default_factor`, explicit assumption -> `assumption` or `project_assumption`,
  `calculated` -> `calculated`), and becomes `what_if` for every step of a what-if trace.
- Rename `legal_ref` semantics to "reference" in docs (keeps the field name): regulation article **or**
  methodology section ("Methodology note v3, section Reporting boundary and calculation method").
- Add `Trace.to_json()` / `Trace.from_json()` (pydantic dump/validate) and `Trace.citations(id)` returning the
  distinct evidence sources in a step's lineage (used by the writer for citations).
- `graph.py`: keep `to_html`, `to_mermaid`, `to_dot`; show `evidence.status` (e.g. strike-through for
  superseded alternatives), alternatives and qualifiers in the node details; mark project-assumption inputs.
- Port the FuelEU tests and add tests for `evidence`, `alternatives`, `citations`, `qualifiers` inheritance.

### 5.2 Ingest and document catalog (step 1)

**Input:** every file under `corpus_path`. **Output:** `catalog.sqlite` table `documents` and chunk index.

| Field | How it is obtained |
|---|---|
| `path`, `format` | file system |
| `doc_type` | rules in `document_types.yaml` (folder, filename pattern, header keywords); LLM classification fallback with enum output |
| `title`, `author`, `doc_date` | header parsing (`Author:`, `Date:`, email `Date:`), LLM fallback |
| `version` | regex (`v2`, `v3`, `(v3)`, "2021 edition"), LLM fallback |
| `valid_until` | regex on "valid until", LLM fallback |
| `entities` | from step 2 (back-filled) |
| `projects` | from the project index (5.9): path and doc-type rules at ingest, entity rules after step 2 (back-filled) |
| `status` | **derived**, never read from a single field: `expired` if `valid_until < reporting_date`; `superseded` if a document of the same `doc_type` and same main entity has a higher version or later date; `archived_location` flag if the path contains an archive folder (a hint, not proof); else `current` |
| `status_reason` | human-readable explanation, used in citations |

Chunking: paragraph-aware (~1,200 characters, 200 overlap) for text; tables are **not** chunked as text in the
main path; they go to the structured store (5.5). Keep a text rendering of small tables for retrieval only.

Embeddings: Ollama `nomic-embed-text`, cached by content hash (same approach as `baseline/rag_baseline.py`).

**Acceptance:** the catalog marks both archived EPDs (`procurement/archive/EPD_summary_*_2021.md`) as expired and
`sustainability/archive/methodology_note_cat11_v2.md` as superseded by the v3 note, without access to `truth/`.

### 5.3 Entity index (step 2)

**Goal:** a question or document mentioning an entity in any form resolves to one canonical id.

- Entity types from `profiles/wartsilli/entities.yaml`: `product`, `supplier`, `vessel`, `facility`, `person`,
  `claim`, `segment`, `customer`. (Projects are **not** an entity type; they are categories, 5.9. A tender id
  such as `T1` may be both a project id and appear as an alias of that project.)
- **Discovery from structured sources first:** vendor spend (supplier id, name, commodity), questionnaires,
  telemetry headers (vessel name, engine type), deliveries (product, segment label), claim register.
- **Aliases:** canonical id plus all observed names (`S05` = "Supplier E Oy" = "Supplier E"; `V05` = "Hanse
  Feeder"; segment `container` = "Merchant - Container" = "container vessels").
- **Mention detection:** dictionary match (aliases, case-insensitive), then LLM for ambiguous mentions. Project
  names and aliases from `projects.yaml` are detected the same way and set the request's project scope when the
  user names a project ("for the T1 tender").
- **Retrieval use:** if a question mentions entity X, the candidate set = all chunks and table rows linked to X,
  ranked by similarity, plus the normal top-k. Current-status documents rank above superseded/expired ones;
  superseded/expired are kept but labelled.
- **Project scope in retrieval:** with a project scope, project members get a boost; non-members stay in the
  candidate set with a "not in project" label, because shared material (a methodology note) is often outside a
  project's folder. The orchestrator can switch to a strict filter (`scope_mode: strict`).

**Acceptance:** for Q10 ("Which EPD value is valid for <supplier>?") both the current and the archived EPD of that
supplier are retrieved and labelled with their status.

### 5.4 Fact table, source rules, conflicts and plausibility (step 3)

**Fact extraction** into table `facts`:
`(entity_id, attribute, value, unit, evidence, extracted_by, confidence, qualifiers, project_id)`.
`project_id` is `NULL` for company-level facts and set only for project assumptions (below).

- Structured sources: direct mapping (questionnaire "Carbon footprint, cradle-to-gate" -> `supplier.pcf`).
- Text sources: LLM extraction per document type with a JSON schema listing the attributes that document
  type can contain (`document_types.yaml`, e.g. EPD -> `pcf`, `pcf_a1`, `valid_until`; methodology note ->
  `assumption.<segment>.{hours,load,lifetime}`, `emission_factor.<fuel>`, `gwp_ch4`; tender request ->
  `assumption.<segment>.{hours,load,lifetime}` as a project assumption candidate). Every extracted value must
  appear verbatim in the source text; reject otherwise.
- Qualifiers of a fact: `period` from the document period or date, `method` from the methodology version for
  `assumption.*` and `emission_factor.*`, `scope` from the attribute namespace (profile mapping), `basis`
  `reported` (from a document) or `assumption`.

**Source rules** (`profiles/wartsilli/source_rules.yaml`), example:

```yaml
supplier.pcf:
  precedence: [epd, questionnaire, email]      # by doc_type
  require_status: current                      # expired/superseded sources lose regardless of type
  note: "Agreed in supplier data review 2025-10-15: EPD preferred, questionnaire only where no EPD exists"
  project_override: false                      # measured values are the same in every project
assumption.*:
  precedence: [methodology_note]
  prefer: highest_version
  project_override: true                       # a project may declare its own value (5.9)
claim.*:
  authority: claim_register                    # only claims with status approved may be used in output
default:
  precedence: [methodology_note, epd, test_report, management_update, meeting_notes, questionnaire, email]
  project_override: false
```

**Resolution:** group facts by `(entity_id, attribute)`; if values differ beyond a tolerance -> `conflict`.
Pick the winner by rules; record losers as `Alternative`s with the reason. Output table `resolved_facts` with
`project_id = NULL`.

**Project assumptions.** For attributes with `project_override: true`, a project may hold its own value:

- **Sources:** a document that belongs to the project and whose type the project lists as an assumption source
  (`projects.yaml`, e.g. the T1 tender request stating the customer's running hours), or a manual entry with a
  reason (API, audited).
- **Resolution:** project facts are resolved separately per `(project_id, entity_id, attribute)` with the same
  rules, and stored in `resolved_facts` with that `project_id` and basis `project_assumption`. The company-level
  winner becomes an `Alternative` of the project value with the reason "overridden for project T1: <source>".
- **Lookup:** `get_fact(entity, attribute, project=None)`: with a project, the project value if one exists,
  else the company-level value; without a project, always the company-level value (rule 6).
- **Conflict between project and company value is not a data issue.** It is expected and shown as a project
  assumption. Conflicts *within* a project (two project documents disagree) are data issues as usual.

**Plausibility** (`plausibility.yaml`): range and unit per attribute, e.g. `supplier.pcf` in tCO2e/t: 0.1-20.
Out-of-range values get a diagnosis attempt: if value/1000 is in range -> "probable kg/t labelled as t/t".
Plausibility applies to project assumptions too.

**Acceptance:**
- All conflicting questionnaires and supplier emails: EPD value wins, conflict recorded (Q03, Q08, H04).
- Both unit-mismatch questionnaires flagged as probable kg/t errors; EPD value used (Q09).
- The service report load that contradicts telemetry is flagged; telemetry wins.
- A project assumption declared for T1 changes `get_fact(..., project="T1")` and leaves the company-level value
  unchanged (rule 6 test).
(Targets are listed in `truth/defect_plan.json`; use it only in offline tests.)

### 5.5 Structured store and calculation modules (step 4)

**4a. Structured store.** Load every CSV/XLSX into SQLite with normalised column names and a `source_file`
column. Keep a table registry: name, source file, columns, units (parsed from headers like `SFOC_g/kWh`), entity
links. **Completeness checks** run at load time and are stored as facts, e.g. time series per vessel:
months present vs expected (e.g. V20 Riga Courier: 9 of 12, missing 2025-05..07).

Tools exposed to the orchestrator (pydantic input/output models, auto-converted to JSON schema):

| Tool | Purpose |
|---|---|
| `sql_query(query)` | read-only SELECT on the store (whitelisted tables, row limit) |
| `table_info(entity or topic)` | which tables exist and what they contain |
| `completeness(entity, series)` | coverage report for a time series |
| `get_fact(entity, attribute, project?)` | resolved fact with evidence, alternatives and qualifiers; project scope per 5.4 |
| `run_calc(module, inputs, project?)` | run a calculation module, returns a `Trace`; with a project, bindings resolve in project scope |
| `list_project(project_id, kind?)` | members of a project by kind (5.9) |

**4b. Calculation module API** (company-agnostic; the generator in section 6 produces modules of this shape):

```python
class CalcModuleSpec(BaseModel):
    id: str                       # "cat11_use_phase"
    name: str
    reference_document: str       # document the formulas come from
    reference_version: str
    outputs: list[str]            # headline step ids
    scope: str                    # qualifier scope of the outputs, e.g. "cat11"

class CalcModule(Protocol):
    spec: CalcModuleSpec
    Inputs: type[BaseModel]       # every field: description, unit; values are Sourced[Decimal]
    def factors(self) -> FactorTable: ...                 # versioned data, like fueleu/factors/*.json
    def compute(self, inputs: BaseModel, factors: FactorTable) -> ModuleResult: ...

class ModuleResult(BaseModel):
    headline: dict[str, CalcStep]
    trace: Trace

Sourced = Annotated[...]          # a value plus Evidence (+ Alternatives) + Qualifiers; recorded as kind="input"
```

- **Input binding** (`calc_modules.yaml`): maps module inputs to fact-table attributes, so a module never
  searches documents itself. With a project scope, each binding resolves through `get_fact(..., project=...)`:

  ```yaml
  cat11_use_phase:
    period: "{reporting_year}"
    inputs:
      rated_power_mw: "product.{product}.rated_mw"
      sfoc_curve: "product.{product}.sfoc_curve"
      avg_load_pct: "assumption.{segment}.load"
      hours_per_year: "assumption.{segment}.hours"
      lifetime_years: "assumption.{segment}.lifetime"
      ef_mgo: "emission_factor.mgo"
  ```

- **Trace qualifiers:** the module runner sets the trace-level `Qualifiers` from the spec (`scope`, `method` =
  `<module> <reference_version>`), the binding (`period`, `entity`), the run type (`what_if`) and the scope
  (`project`). An input that resolved to a project assumption gets basis `project_assumption`.
- **Modules for Wartsilli:**
  - `cat11_use_phase`: one engine and fleet totals per Scope 3 Category 11 as described in
    `corpus/sustainability/methodology_note_cat11_v3.md` (fuel = power x load x hours x lifetime x SFOC at load;
    CO2 = fuel x emission factor by fuel share; plus methane slip x GWP100 for gas operation). SFOC at load is
    linear interpolation between test points; record the two bracketing points as dependencies.
  - `fueleu`: the ported library. Adapter from telemetry (monthly MGO/LNG tonnes per vessel) to
    `ReportingInput`. Record assumptions explicitly in the trace: EU-scope share of energy (telemetry does not
    split voyages), consumer type, methane slip source (test report vs Annex II default).
  - `scope12_operations`: Scope 1 (natural gas, test-bed fuel) and Scope 2 location-based (electricity x
    (1 - renewable share) x grid factor) per facility.
- **Linking:** use `Trace.link_upstream` to join an engine-level trace (SFOC from the FAT report) into the FuelEU
  trace of a customer vessel, so one fact feeds both the OEM's Category 11 and the customer's FuelEU balance.

**4c. Trace storage.** Every calculation result is persisted, so any number in any answer or narrative can be
audited later and recalculated when an input changes.

- **Trace files:** one JSON file per calculation, written with `Trace.to_json()`:
  `runs/<run>/traces/<trace_id>.json`. `trace_id` = `<module>:<hash(module_version + inputs_hash + project)[:12]>`
  (e.g. `cat11_use_phase:3f9a1c0b7d2e`), so the same module version with the same inputs in the same scope always
  maps to the same file, and a new module version, a changed input or another project always gets a new one.
- **Index table** in the structured store (SQLite):

  ```sql
  CREATE TABLE calc_results (
    trace_id        TEXT PRIMARY KEY,
    module          TEXT NOT NULL,      -- cat11_use_phase, scope12_operations, fueleu, ...
    module_version  TEXT NOT NULL,      -- code version + reference document version (e.g. "1.0/methodology v3")
    inputs_hash     TEXT NOT NULL,      -- hash of all input values, units and their evidence sources
    headline_id     TEXT NOT NULL,      -- CalcStep id of the main result
    headline_value  TEXT NOT NULL,      -- Decimal as text, never float
    unit            TEXT NOT NULL,
    period          TEXT,               -- qualifier period, e.g. "2025", "2025-Q3"
    scope           TEXT,               -- qualifier scope, e.g. "cat11"
    scenario        TEXT NOT NULL DEFAULT 'reported',  -- reported | what_if
    project_id      TEXT,               -- NULL = company level; set = project scope (5.9)
    run             TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'current'   -- current | stale
  );
  CREATE TABLE calc_inputs (            -- which facts each result used (for change tracking)
    trace_id TEXT, fact_key TEXT, fact_project_id TEXT, evidence_source TEXT,
    PRIMARY KEY (trace_id, fact_key)
  );
  ```

- **Reported figures:** the overview, company-level narratives and scoring runs read only rows with
  `scenario = 'reported' AND project_id IS NULL` (rule 6).
- **Reuse:** before running a module, look up `(module, module_version, inputs_hash, project_id)`; if a current
  result exists, return the stored trace instead of recomputing.
- **Links from text:** every answer and narrative stores the `trace_id`s it used (in the run's JSONL output and next
  to the narrative), so each number in a text points to its stored trace and HTML graph.
- **Change tracking:** when a resolved fact changes (e.g. a corrected EPD, a new methodology version or a changed
  project assumption), all results whose `calc_inputs` contain that fact are marked `stale`; the next request
  recomputes them, and the old trace is kept for comparison ("what changed and why").
- **Project membership of traces** is derived (5.9): a trace belongs to its scope project, and to every project of
  the documents in its evidence.
- Traces are never edited in place: a recomputation writes a new file and a new row.

**Acceptance:** Q06 answered within 3% with a trace whose evidence cites the v3 methodology note and the W-38
FAT report; Q12 reports the three missing months of the vessel it asks about; Q13 returns Scope 1 and 2 within 3%
with a trace from the six facility files (and agrees with the Scope 1/2 note and the full-year summary). A T1
project run of `cat11_use_phase` with a project assumption gets its own trace id and does not change the
company-level result.

### 5.6 Orchestrator and answer writer (steps 5-6)

1. **Route** the question (LLM, enum output): `lookup`, `reconcile`, `calculate`, `coverage`, `claim_check`,
   `narrative`. Detect entities (5.3) and the project scope (explicit in the request, from the UI, or a project
   named in the question).
2. **Gather evidence:** resolved facts and conflicts for detected entities and attributes (project scope per
   5.4); current documents first; labelled superseded/expired evidence when relevant; tool results (traces).
3. **Tool loop:** the LLM may call tools (Ollama tool calling if reliable with the chosen model; otherwise a
   JSON "plan" of tool calls executed by code), max 4 rounds.
4. **Write** the answer with the prompt `prompts/answer.md`. The context contains: resolved facts table with
   qualifiers, conflicts list, project assumptions in use, `trace.explain()` for each calculation, short quotes
   with their sources. Instructions: state the value and its frame (period, method, basis), state conflicts and
   which source wins and why, say when a value is a project assumption, mention gaps, cite sources in `[path]`
   form.
5. **Post-checks (code, not LLM):** every number in the answer must appear in the evidence or a trace step
   (else regenerate); every cited path must exist; no text matching a non-approved claim from the claim
   register (claim guard); **sentence consistency checks (5.10)**. From phase 8 on, the number check and the
   sentence checks are the shared Kompass-based code (5.8).

Output for scoring: JSONL as described in section 4, with `retrieved` = all evidence sources used, `traces` =
the `trace_id`s of every calculation the answer relies on (see 4c), and `consistency_ok` (5.10).

### 5.7 Narrative generation (the Storyteller output)

Beyond answering questions, generate short narratives from a request such as "customer statement on W-32DF
fuel efficiency for NordShip" or "Category 11 paragraph for the annual report".

- **Audience profiles** (`prompts/narrative_<audience>.md`): customer (their Scope 1, FuelEU balance),
  report/auditor (method, boundary, assumptions, uncertainty), management (headline, change, risk).
- **Project:** a request may name a project. The content plan then prefers that project's facts and traces, and
  calculations run in project scope (project assumptions apply). Company-level narratives (annual report) have no
  project and use reported figures only (rule 6).
- **Content plan first:** the LLM proposes a JSON outline of claims. Each claim has a **kind** and is bound to fact
  ids or trace step ids:

  ```python
  class PlannedClaim(BaseModel):
      id: str
      kind: Literal["value", "comparison", "change", "trend", "share"]
      bindings: list[str]           # fact keys or trace_id::step_id; change/share must bind a computed step
      intent: str                   # one line: what the sentence should say
  ```

  Code checks the bindings and runs sentence checks C1, C2 and C4 (5.10) on the plan, before any prose is
  written. Then the LLM writes prose from the bound plan only, and the full checks run on the prose.
- **Claim guard:** only approved claims (claim register) may appear; rejected/pending claims are blocked with
  the register's reason.
- **Approval with flags (soft gate):** a narrative whose prose still has sentence flags after repair can be
  approved only with an explicit override per flag, with a reason, recorded in the audit log and stored with the
  narrative (`consistency_overrides: [{flag_id, check, reason, user, at}]`, with `flag_id` from the consistency
  report, 5.10). The approve endpoint rejects the request (409) while any flag lacks an override.
- **Traceability output:** each narrative ships with its traces (HTML graph via `tracecalc.graph.to_html`), a
  citation list, and the consistency report.
- **Export:** PDF only for now (WeasyPrint, in `writer/export.py`), with an optional appendix of sources,
  calculation steps, project assumptions and overridden flags (frontend plan 3.5).

Evaluation: eval Q07 (rubric) plus a small set of narrative requests scored by the judge with rubrics
(correct figures, current assumptions, correct frame, no unapproved claims, sources cited).

### 5.8 Consulting chat (ported from Kompass)

Besides one-shot answers (5.6) and narratives (5.7), people need to **consult** the system in a conversation:
"where does this number come from?", "what changes if we used methodology v2?", "what does this engine mean for
the customer's FuelEU balance?", "why not the questionnaire value?". Kompass
(`nordwerk/backend/src/kompass`) already does this for FuelEU results. Port it into `storyteller/chat/` and
generalise it from "FuelEU result files" to everything the system knows.

**Keep from Kompass (copy, then adapt):**

| Kompass file | What it does | Keep |
|---|---|---|
| `agent.py` | Model and tools loop; streams events (`text`, `thinking`, `progress`, `tool_call`, `tool_result`, `facts`, `repair`, `done`, `error`); round limit; rolls history back on API errors; keeps the draft with fewest citation problems | As is; "fewest problems" counts citation and consistency problems |
| `facts.py` | `FactBook`: every value a tool returns gets a short reference `{{F3}}`; the model writes the reference, code inserts the exact value, unit and citation marker; auto-cites numbers that match exactly one known fact | Entries also carry `Qualifiers` (5.1) |
| `citations.py` | Checks every number in a reply against the cited step within the writer's rounding; lists uncited numbers; ignores years, article numbers, counts and identifiers | Extend marker grammar (below); `consistency.py` (5.10) runs after it |
| `tools.py` | Read-only tools with pydantic argument models -> JSON schema; `step_card` with origin, source, legal reference | Replace the result store, add tools; `step_card` adds qualifiers |
| `config.py` | Model settings; calls Ollama through the official `anthropic` SDK (Ollama serves the same Messages API at `/v1/messages`) | Keep the Ollama path only; drop the unused Anthropic provider option (decision 9.2-5) |
| `prompts/system_prompt.md` | Number rule, "say what kind of number it is", interpretation choices, style | Rewrite for the Storyteller domain; company part from the profile |
| `server.py`, `static/index.html` | FastAPI + SSE, single page with citation side panel | Move endpoints into `api/`; the UI becomes the frontend plan's chat screen |

**What changes:**

| Kompass | Storyteller chat |
|---|---|
| `ResultStore` over FuelEU JSON files | Trace index (4c) + resolved facts (5.4) + document catalog (5.2) + project index (5.9) |
| Marker `{{result::step}}`, `{{a>b::step}}`, `{{a>b::step%}}` | Same with `trace_id` instead of result id, plus `{{fact:<entity>.<attribute>}}` for resolved facts (`{{fact:<project>/<entity>.<attribute>}}` for a project assumption) and `[path#locator]` for quoted document text |
| `origin()`: report / assumption / default factor / constant / calculated | From `CalcStep.kind` + `Evidence.status` + `Qualifiers.basis`: current document, assumption, project assumption, factor, calculated, what-if; superseded/expired only when shown as a rejected alternative, and always labelled |
| Tools: `list_results`, `get_summary`, `search_steps`, `get_step`, `explain_step`, `compare_results` | Same six over stored traces, plus `search_documents` (entity-aware retrieval, 5.3), `get_fact` (winner, alternatives, rule, project value), `run_calc` (what-if; result stored as a trace labelled what-if, never mixed into reported totals), `completeness` (coverage of a series), `claim_status` (claim register), `list_project` (5.9) |
| Sessions in memory | Conversations persisted in SQLite: `conversations(id, workspace, user, title, project_id, created_at)`, `messages(conversation_id, seq, role, content_json)`, `fact_books(conversation_id, json)`; restoring a conversation restores its fact references and project scope |
| `[Focus result: id]` | `[Focus: <kind>:<id>]` for any object selected in the UI: trace, document, entity, issue, narrative or project. A `project` focus sets the conversation's scope |
| Runs only Kompass checks | Also the claim guard (5.6 post-check 3) and the sentence checks (5.10) |

**One citation mechanism for the whole system.** The fact-reference, citation-check and sentence-check code
also replaces the number post-check of the answer writer (5.6 step 5) and the narrative writer (5.7). The model
writes `{{F3}}`, and code inserts the value. There is then one implementation, and its tests cover chat, answers
and narratives.

**`done` event:** carries `citation_ok` (renamed from Kompass `ok`), `consistency_ok` and `consistency` (the
report in the format of 5.10), so the UI can mark flagged sentences (frontend plan 4.2).

**Prompts:** `prompts/chat_system.md` (domain rules, number rule, "say the frame of every number", project rule,
tool guidance), plus a short company section generated from the profile (company name, products, segments,
reporting year, active calculation modules, projects).

**Evaluation:**
- `st_chat`: the 13 dev questions sent as single chat turns, scored with `baseline/score.py` like any run. The
  `retrieved` field is filled from the tool calls.
- Multi-turn scenarios: follow-up, "where does this come from?", what-if, the user pushing for a wrong source
  ("use the questionnaire value"), and an unapproved claim requested by sales. Checks per turn: citation report
  `ok`, consistency report `ok`, the correct value cited, no unapproved claim, and the system holds to the source
  rule while explaining it. Scenarios: `eval/chat_scenarios.jsonl`, scored with `baseline/score_chat.py` (9.3).
- Report the repair rate (share of answers needing a `[Citation check]` or `[Sentence check]` round, separately)
  and the auto-cite count per model.

**Acceptance:** `st_chat` passes at least as many checks as `st_full` on the dev questions; 100% of numbers in
final answers are cited or visibly marked unverified; 100% of sentence flags remaining after repair are reported
in `done`; all multi-turn scenarios pass with `gemma4:12b`.

### 5.9 Projects (categories over all objects)

**Idea.** A project is not a fixed kind of thing: a tender, a customer engagement, the annual report and an R&D
programme are all projects, and they contain different things. A project is therefore a **category**: a named set
of members of any kind. It is not an entity type with fixed relations.

**Rules.**

1. **Many-to-many.** An object can belong to zero, one or several projects (the v3 methodology note can be in
   "Annual report 2025" and in all three tenders).
2. **Scope, not truth.** A project filters and boosts what is retrieved and shown. Source rules stay global:
   the winning EPD value is the same in every project.
3. **Project assumptions are the one exception.** For attributes with `project_override: true` (5.4), a project
   may declare its own value. It applies only to calculations run in that project's scope, is labelled
   `project_assumption` everywhere, and never enters company-level figures (rule 6).
4. **Every membership states its origin:** `rule` (profile), `derived` (inherited from another member),
   `manual` (a user added it, audited) or `suggested` (LLM, not used for scope until confirmed).

**Profile** (`profiles/wartsilli/projects.yaml`):

```yaml
- id: T1
  name: "Tender T1"
  kind: tender                    # free label: filters, templates and narrative defaults only
  aliases: ["T1 tender"]
  period: {from: 2025-03-01, to: 2025-06-30}   # optional
  status: active                  # active | archived
  rules:                          # how members are found
    paths: ["tenders/T1/**"]
    entities: [K3, W-32DF]        # documents and facts linked to these entities become members
    doc_types: [methodology_note] # shared methods pulled into the project
  assumption_sources: [tender_request]          # doc types allowed to set project assumptions
  assumptions:                    # explicit project assumptions (optional; else extracted from sources)
    - {key: "assumption.container.hours", value: 5200, unit: "h/yr",
       reason: "Customer operating profile in tender request"}
- id: AR2025
  name: "Annual report 2025"
  kind: reporting
  rules:
    paths: ["sustainability/**", "facilities/**", "management/quarterly_*"]
  assumption_sources: []          # reporting projects never override assumptions
```

**Membership table** (`catalog.sqlite`):

```sql
CREATE TABLE projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT, status TEXT NOT NULL DEFAULT 'active',
  period_from TEXT, period_to TEXT, definition_json TEXT NOT NULL,  -- the profile entry, versioned
  updated_at TEXT
);
CREATE TABLE project_members (
  project_id  TEXT NOT NULL,
  object_kind TEXT NOT NULL,   -- document | entity | fact | trace | narrative | conversation | issue | claim
  object_id   TEXT NOT NULL,
  origin      TEXT NOT NULL,   -- rule | derived | manual | suggested | excluded
  reason      TEXT,            -- "path tenders/T1/**", "evidence of trace cat11_use_phase:3f9a..", user reason
  added_by    TEXT, added_at TEXT,
  PRIMARY KEY (project_id, object_kind, object_id)
);
```

**Assignment** (deterministic first):

1. **Rules** at ingest and after the entity index: path globs and document types (5.2), linked entities (5.3).
   Entities listed in `rules.entities` are members themselves.
2. **Derivation:**
   - a fact belongs to the projects of its winning evidence document and of its entity;
   - a trace belongs to its scope project and to the projects of the documents in its evidence (4c);
   - an issue belongs to the projects of the facts it concerns;
   - a narrative and a conversation belong to the project they were created in.
   Derived memberships are recomputed when their source changes; they store the reason.
3. **Manual** through the API, always with a reason and an audit entry. A manual removal of a rule or derived
   member is stored as an exclusion (`origin = 'excluded'`) so recomputation does not re-add it.
4. **Suggestions:** for documents that match no rule, the LLM proposes projects (enum of project ids, with a
   one-line reason). Stored as `suggested`; never used for scope until a user confirms them.

**Project summary figures** (frontend plan 3.8): for each module in `calc_modules.yaml` whose bound entities
include a project member (e.g. the products quoted in T1), the project page shows the project-scope result. It is
computed on demand with `run_calc(..., project=<id>)` and cached by the 4c reuse lookup; each figure links to the
company-level result of the same module and inputs.

**Use in the pipeline:** retrieval boost or strict filter (5.3), project assumptions in fact lookup (5.4),
project-scope calculations (5.5), scope in orchestrator, narratives and chat (5.6-5.8), issue filtering (5.4).

**API:** the frontend plan section 5 lists the endpoints (`/api/projects`, members, project assumptions, and an
optional `project` parameter on list endpoints).

**Acceptance:**
- T1-T3 and AR2025 defined in `projects.yaml` get their documents by rule; a hand-checked member list for T1 is
  matched exactly (until `truth/projects.json` exists, 9.3).
- Every company-level trace used in a scoring run has `project_id IS NULL` and no project assumption in its
  inputs (rule 6 test).
- Removing a derived member manually survives a full recomputation.

### 5.10 Sentence consistency checks

**Gap.** The citation check confirms that each number has a source and the exact value. It does not confirm that
**the sentence uses the number correctly**. Examples that pass the citation check:

| Sentence | Problem | Corpus case |
|---|---|---|
| "Category 11 emissions fell 9.4% from Q2 to Q3." | Q2 is v2 methodology and Q3 is v3: the change is partly a method change | version trap, CS07 |
| "The W-38 reduces lifetime CO2 by 12%." | the 12% is a what-if trace, stated as achieved | CS01 (v2 what-if) |
| "Scope 1 emissions increased to 4,210 tCO2e." | the computed difference is negative | any comparison |
| "In 2024 the fleet emitted ..." | the cited fact is for 2025 | H-abstention style |
| "Scope 1 and 2 totalled ..." citing a Scope 1 value only | scope mismatch | Q13 |
| "For NordShip the engine emits ..." citing a T1 project value | project assumption stated as a company figure | project rule 6 |

**Module:** `src/storyteller/chat/consistency.py`, shared by chat, answers and narratives. It runs after the
citation check, on the final text with markers resolved to facts and qualifiers.

**Steps:**

1. Split the text into sentences (rule-based; keep markers intact).
2. Per sentence, collect the cited facts and steps with their `effective_qualifiers` and marker types, and the
   lexicon matches: period mentions, method/version mentions, scope words, direction words, hedges, achievement
   verbs, disclosure phrases.
3. Run the checks:

| Check | Rule | How |
|---|---|---|
| C1 Frame match | Facts compared or combined in one sentence share `method`, `scope`, `unit`, `basis` and `project`. Otherwise the sentence must disclose the difference ("partly due to the change from v2 to v3", "under the customer's operating profile") | qualifiers of all facts in the sentence; disclosure phrases from the lexicon |
| C2 Computed changes only | A change, ratio or share in the text cites a change or share step (`{{a>b::step}}`, `{{a>b::step%}}`, or a calculated step of kind share), not two raw values | marker types; number after "by", "%" next to two value markers |
| C3 Direction | Direction words ("fell", "reduced", "lower", "increased") match the sign of the cited change | lexicon + sign of the step value |
| C4 Basis wording | A `what_if`, `assumption` or `project_assumption` value is not stated with achievement verbs ("achieved", "reduced", "delivers") and comes with a hedge or label ("would", "estimated", "in this scenario", "for this project") | lexicon |
| C5 Mentioned frame | A year, quarter, methodology version, scope or project named in the sentence matches the cited fact's qualifiers | regex + profile vocabulary |
| C6 Status | Superseded/expired values appear only as a labelled alternative | `Evidence.status` + alternative marker |

4. Output a report, shared with the frontend plan (section 5):

   ```json
   {"ok": false,
    "flags": [{"id": "s3-C1", "start": 210, "end": 318, "check": "C1",
               "message": "compares a value under methodology v2 with one under v3 without saying so",
               "facts": ["{{cat11_use_phase:3f9a1c0b7d2e::co2}}", "{{cat11_use_phase:8b21e4f0aa19::co2}}"],
               "override": null}]}
   ```

   `consistency_ok` = `ok`. Offsets are character offsets in the marker-resolved text that the UI renders; `id` is
   stable for the same text, so overrides and feedback can refer to it.

**Lexicon** (`profiles/<company>/writer_lexicon.yaml`): direction words with sign, hedges, achievement verbs,
disclosure phrases, period patterns (years, quarters, "YTD", "full year"), method patterns ("v3", "methodology
v2"), scope names and their qualifier values. English first. The lexicon is language-specific, not
company-specific; a default lives in `config/` and the profile may extend it. When the lexicon is edited through
the API (`PUT /api/profile/writer_lexicon`), the backend runs the fixtures below and returns recall and precision
per check in the preview, before saving.

**On failure:** the Kompass repair round gets a precise message, e.g. "Sentence 3 compares a value under
methodology v2 with one under v3 without saying so. Either compare values under the same methodology or state
the method change." Citation and sentence problems share the same repair round. Flags remaining after the round
are returned with `consistency_ok: false` (chat and answers) or block approval without override (narratives, 5.7).

**Precision over recall.** A false flag costs a repair round and user attention; a missed flag is still caught by
the judge rubric. Tune the lexicon so the false-flag rate on the fixtures stays below 5%.

**Evaluation:**
- **Fixtures** (`tests/fixtures/consistency/`, no LLM): about 60 sentences with a mock FactBook, half correct and
  half with one planted framing error per check (C1-C6, at least 5 per check). Metric: recall and precision per
  check. The same file is used by the frontend tests (frontend plan 9).
- `consistency_ok` rate and the sentence repair rate per run in `runs/README.md`.
- Scenario checks added in the scoring of CS01 (no what-if stated as achieved) and CS07 (no undisclosed v2/v3
  comparison). These are additional machine checks in the Storyteller repository; the corpus scorer is unchanged
  unless requested (9.3).

**Acceptance:** recall >= 0.9 and precision >= 0.95 on the fixtures for C1-C5; CS01 and CS07 pass the added
checks with `gemma4:12b`.

---

## 6. Calculation-module generator agent (company-agnostic)

**Purpose:** turn a regulation or methodology document (FuelEU Maritime, a company's Scope 3 methodology,
GHG Protocol guidance, EU ETS maritime, CII...) into a calculation module that implements the API in 5.5,
so the system adapts to a new company by adding documents and configuration, not hand-written code.

It runs at **development time**, with human review, and uses Claude (decision 9.2-2). The FuelEU library itself
was produced this way, so it is the first worked example of the approach.

### 6.1 Pipeline

```
document --> [A Spec extraction] --> calc_spec.yaml --> (human review) --> [B Code generation] --> module
                                                                                   |
                         [C Validation loop: schema, units, DAG, tests, worked examples] <--+  (max 5 rounds)
                                                                                   |
                                                                 [D Registration] --> calc_modules.yaml
```

**A. Spec extraction** (LLM, structured output, one document section at a time, then merged):

```yaml
module: cat11_use_phase
reference: {document: "Methodology note: Scope 3 Category 11 (v3)", version: v3, date: 2025-09-30}
scope: cat11                # qualifier scope of the outputs (5.1)
quantities:
  - {id: rated_power, symbol: P, label: "Rated power", unit: MW, kind: input}
  - {id: avg_load, symbol: L, label: "Average load", unit: "%", kind: input}
  - {id: hours, symbol: H, label: "Running hours per year", unit: h/yr, kind: input}
  - {id: lifetime, symbol: T, label: "Lifetime", unit: yr, kind: input}
  - {id: sfoc_at_load, symbol: SFOC_L, unit: g/kWh, kind: calculated,
     formula: "SFOC_a + (SFOC_b - SFOC_a)*(L - a)/(b - a)", reference: "section Reporting boundary and calculation method"}
  - {id: energy, unit: kWh, kind: calculated, formula: "P*1000 * L/100 * H * T"}
  - {id: fuel, unit: t, kind: calculated, formula: "energy * SFOC_L / 1e6"}
  - {id: ef_mgo, unit: tCO2/t, kind: factor, table: emission_factors}
  - {id: co2, unit: tCO2e, kind: calculated, formula: "fuel * ef_mgo", output: true}
conditions:
  - {when: "fuel includes LNG", add: "methane_slip * energy_gas / 1e6 * gwp_ch4"}
factor_tables:
  - {id: emission_factors, columns: [fuel, tco2_per_t], rows_from: "section Emission factors and fuel scenarios"}
worked_examples:            # values printed in the document, used as tests
  - {inputs: {...}, expected: {co2: ...}, tolerance_pct: 0.5, from: "section Results summary"}
open_questions:             # ambiguities for the reviewer
  - "Is SFOC interpolation linear or by curve fit?"
```

Rules for A: every quantity must quote its source sentence or equation; units are mandatory; anything the
document does not define goes to `open_questions`, never guessed.

**B. Code generation** from the reviewed spec:
- Deterministic scaffolding from a template (Inputs model, factor table loader, `compute()` skeleton with one
  `trace.record(...)` per quantity in dependency order, trace qualifiers from the spec, tests file).
- LLM fills only formula bodies and condition branches, one quantity at a time, given the spec entry, the
  dependency values' types and the `tracecalc` API.

**C. Validation loop** (all automatic; failures go back to B with the error):
1. Imports, type check (mypy), ruff.
2. Every spec quantity has exactly one `trace.record`; every `depends_on` is declared in the spec.
3. Unit consistency (pint dimensional check of each formula).
4. Worked examples reproduced within tolerance.
5. Property tests from the spec (e.g. output scales linearly with hours; non-negative).
6. **Cross-check against a reference implementation where one exists** (FuelEU: generated module vs the ported
   library on its examples). Because the ported library was also generated with Claude, the two may share a
   mistake: always add **independent** checks as well - numeric examples printed in the regulation or in official
   guidance, and hand-calculated cases reviewed by a person.

**D. Registration:** add the module to `calc/modules/`, the binding to `calc_modules.yaml`, and the reviewed
spec + validation report next to it (`spec.yaml`, `VALIDATION.md`).

### 6.2 Test cases for the generator itself

| Case | Input document | Reference for checking |
|---|---|---|
| G1 | `corpus/sustainability/methodology_note_cat11_v3.md` | `wartsilli-corpus/truth/computed_totals.json` (offline test only, never at runtime) |
| G2 | FuelEU Maritime Regulation text (Annex I, IV) | ported `fueleu` library (earlier Claude-generated version) + independent worked examples |
| G3 | `corpus/sustainability/methodology_note_scope12_operations.md` (Scope 1/2 formulas + worked example) | `truth/computed_totals.json` -> `scope_1_2` |

Success: G1 within 0.5% of the truth totals for all products and scenarios; G2 equal to the ported library on its
examples **and** to the independent worked examples (where the two disagree, the independent example decides and
the ported library is corrected too).

### 6.3 Prompts (draft, store in `prompts/codegen_*.md`)

**`codegen_spec.md`**
> You extract a calculation specification from a regulation or methodology document. Output YAML matching the
> schema below. For every quantity give id, label, unit, kind (input | constant | factor | calculated), the
> formula for calculated quantities using only ids of other quantities, and the exact sentence or equation you
> took it from. Put factor tables in `factor_tables` with their source section. Put printed numeric examples in
> `worked_examples`. If the document is ambiguous or silent, add an entry to `open_questions`; never invent a
> value, unit or formula. Schema: {schema}. Document section: {section}.

**`codegen_formula.md`**
> Implement one calculation step with the tracecalc API. Spec entry: {entry}. Already recorded steps
> (id: unit): {deps}. Write only the body that computes the value with Decimal arithmetic and calls
> `trace.record(id=..., label=..., value=..., unit=..., kind="calculated", formula=..., legal_ref=..., deps=[...])`.
> Use only the listed dependencies. Do not round. Do not add imports.

**`codegen_fix.md`**
> The generated module failed validation. Error: {error}. Relevant spec entries: {entries}. Current code of the
> failing step: {code}. Return the corrected step body only. If the spec itself is inconsistent, return
> `SPEC_ISSUE: <explanation>` instead of code.

---

## 7. Evaluation and ablation

- Each component adds a **run name**, scored with the same scorer:
  `st_catalog`, `st_entities`, `st_store`, `st_calc`, `st_facts`, `st_full`.
  Chat runs (`st_chat`) are also scored on the scenarios: `python baseline/score_chat.py st_chat`; the
  naive multi-turn baseline is `rag_chat`.
- Keep a results table in `runs/README.md`: run, date, model, checks passed, retrieval recall, citation recall,
  trap citations, judge mean, `consistency_ok` rate, citation and sentence repair rates, and per-question
  pass/fail. This is the evidence for the Demola presentation.
- **Component-level tests** that do not need the LLM:
  - catalog status recall/precision on known superseded/expired documents,
  - conflict-detection recall against the planted conflicts (offline test may read `eval/defects.json`),
  - calculation modules vs `truth/computed_totals.json` (offline test only),
  - project membership vs the hand-checked T1 list, later `truth/projects.json` (offline test only),
  - rule 6: no project assumption in any company-level trace or reported figure,
  - sentence-check recall/precision per check on `tests/fixtures/consistency/`.
- **Regression:** CI runs component tests on every commit; the full LLM eval runs on demand.
- Watch for **overfitting** to the 13 development questions: `eval/questions_heldout.jsonl` (12 questions) is reserved
  for final comparisons after each phase; never tune prompts, rules or the writer lexicon on it.

---

## 8. Phased roadmap

| Phase | Work | Acceptance |
|---|---|---|
| **0. Setup** (0.5 day) | New repo, `pyproject`, Ollama client with JSON-schema output, settings, path guard test (rule 1), copy FuelEU library into `calc/modules/fueleu/`, port its tests | FuelEU tests pass in the new repo; guard test passes |
| **1. tracecalc** (1.25 days) | Generalise trace/graph (5.1): `Evidence`, `Alternative`, `Qualifiers`, `citations()`, JSON round-trip, graph shows status and qualifiers | Unit tests; HTML graph of a FuelEU example opens and shows evidence and qualifiers |
| **2. Catalog + entities + projects** (2.5-3 days) | 5.2 and 5.3, retrieval with entity expansion and status labels; `projects.yaml`, project tables, rule-based membership of documents and entities, retrieval boost/filter (5.9); answer writer v0 | `st_entities` run: Q08 and Q10 pass, no trap citations; >= 10/13; T1 members match the hand-checked list |
| **3. Store + calc modules** (2.5-3 days) | 5.5: SQLite store, completeness checks, tools, `cat11_use_phase`, `scope12_operations`, trace storage (4c) with qualifier and project columns, derived project membership of traces, orchestrator tool loop | `st_calc` run: Q06, Q12, Q13 pass; traces cite the right files; >= 12/13 |
| **4. Facts + rules** (3 days) | 5.4: extraction, source rules, conflicts, plausibility, fact qualifiers; project assumptions (`project_override`, project resolution, lookup); derived memberships of facts and issues; resolved facts feed the calc input bindings | `st_facts` run: Q09 passes, Q03/Q08 answers explain the conflict and the rule; 13/13; judge >= 1.8; rule 6 test passes |
| **5. Narratives + sentence checks** (3-3.5 days) | 5.7: content plan with claim kinds, audience prompts, project scope, claim guard, trace export, PDF export, soft approval gate; 5.10: `consistency.py`, writer lexicon, fixtures; 5.6 post-check 4 | Narrative rubric set passes; no unapproved claims in any output; fixtures recall >= 0.9 / precision >= 0.95 for C1-C5 |
| **6. Codegen agent** (3-4 days) | Section 6: spec extraction, scaffolding, validation loop, G1-G3 | G1 within 0.5%; G2 matches the ported FuelEU library and independent worked examples; generated `cat11_use_phase` can replace the phase-3 one with identical eval results |
| **7. FuelEU customer story** (1-2 days) | Telemetry -> FuelEU adapter, `link_upstream` from engine trace, customer narrative | Traceable "what this engine means for your FuelEU balance" for the six vessels with voyage reports (V01, V02, V04, V09, V10, V13); telemetry gaps noted in the trace |
| **8. Consulting chat** (2.5-3 days; can start after phase 3; the sentence checks and their acceptance items need phase 5) | 5.8: port Kompass into `chat/`, trace/fact/document/project tools, persisted conversations with project scope, extended marker grammar, `consistency.py` in the repair loop and `done` report; switch 5.6/5.7 number and sentence checks to the shared code; chat endpoints in `api/` | `st_chat` >= `st_full` checks; multi-turn scenarios pass, CS01 and CS07 pass the added sentence checks; frontend phase F1 runs against it |
| **9. Project suggestions** (0.5-1 day; optional, after phase 4) | LLM project suggestions for unmatched documents, confirm-before-use (5.9 step 4) | Suggestions stored as `suggested`, never used for scope before confirmation |

Order rationale: phases 2-3 fix most baseline failures cheaply; phase 4 is the most effort; the generator
(phase 6) is built once the module API has been proven by the phase-3 modules. Projects are introduced early
(phase 2) because membership rules are cheap and every later component uses the scope; project assumptions come
with the fact table (phase 4). Sentence checks come with narratives (phase 5), where framing errors matter most,
and move into the shared chat code in phase 8. The chat (phase 8) needs stored traces (phase 3) and gains its full
tools with phase 4; a minimal version can be built early for the frontend demo. The web application is planned
separately in `docs/storyteller_frontend_plan.md`.

---

## 9. Risks, decisions and requests

### 9.1 Risks

| Risk | Mitigation |
|---|---|
| Local 12B model unreliable at tool calling | JSON plan fallback executed by code; keep tool count small |
| LLM extraction invents values | verbatim-in-source check; plausibility ranges; reject and log |
| Chat states a number that no tool returned | Kompass fact references + citation check with repair; unverified numbers shown greyed out in the UI |
| Correct number in a wrong frame (method, period, basis, project) | qualifiers + sentence checks (5.10); content-plan checks before prose; soft approval gate |
| Sentence checks flag too much (lexicon false positives) | precision target on fixtures; disclosure phrases; one shared repair round; override with reason |
| Sentence checks miss paraphrases | judge rubric includes "correct frame" as a backstop |
| Project assumption leaks into reported figures | rule 6; `project_id` in trace id and index; reported queries filter `project_id IS NULL`; CI test |
| Project memberships grow noisy (everything in every project) | origin and reason on every membership; boost instead of strict filter; exclusions survive recomputation |
| Overfitting to the synthetic corpus | profile-driven config, held-out questions, second synthetic company later |
| Generated calc code subtly wrong | human-reviewed spec, unit checks, worked examples, cross-check with reference implementations; independent examples, because two Claude-generated implementations can share a mistake |
| FuelEU scope assumptions misread as facts | record every assumption as an explicit `constant`/`input` step with a note |

### 9.2 Decisions to confirm with the project owner

1. New repository name and location (proposed `storyteller/` next to `wartsilli-corpus/`).
2. ~~Stronger model for the codegen agent (development time) - acceptable, or local only?~~ **Decided:** Claude is
   used for the codegen agent at development time (the FuelEU library was generated the same way); runtime stays local.
3. Whether `tracecalc` should be published as its own package (useful beyond Wartsilli).
4. Reporting date for status derivation (proposed 2025-12-31, the corpus reporting year end).
5. ~~Chat provider at runtime~~ **Decided:** the chat runs on local models (Ollama), like Kompass in practice and
   the rest of the runtime (rule 3). The Anthropic provider option in Kompass `config.py` is not ported.
6. ~~Projects: minimal or full; project assumptions as what-if traces or project-scoped facts~~ **Decided
   2026-11-16:** full option; project-specific assumptions as project-scoped facts (5.4, 5.9), for now.
7. ~~Sentence checks: minimal or full; hard or soft approval gate~~ **Decided 2026-11-16:** full option; soft gate
   (override with a reason, audited).
8. Which attributes besides `assumption.*` may be overridden per project (proposed: none for now).

### 9.3 Data delivered by the corpus repository (2026-11-15)

- **Scope 1/2 methodology note** (`corpus/sustainability/methodology_note_scope12_operations.md`, job P13): formulas,
  emission factors, a worked example for Gdansk Assembly, per-site results for six sites. Input for codegen case G3.
  Note: site values are rounded individually, so they sum to slightly different totals than stated (Scope 1: 1 tCO2e
  less, Scope 2: 2 tCO2e more) - realistic rounding that a careful system may flag.
- **Held-out questions** (`eval/questions_heldout.jsonl`, H01-H12): retrieval, version awareness, claim safety,
  reconciliation, calculations, aggregation from telemetry, knowledge capture, a FuelEU scope share, and one
  abstention question (2024 data does not exist). Use only for final comparisons, never during development.
  Score with `python baseline/score.py <run> --questions eval/questions_heldout.jsonl`.
- **Customer voyage reports** (`corpus/fleet/voyage_reports/`, six dual-fuel vessels V01, V02, V04, V09, V10, V13): per voyage the ports, the
  MRV scope label (intra-EU / EU-to-non-EU / non-EU-to-EU) and MGO/LNG consumed. Voyage fuel sums exactly to the
  telemetry totals. The FuelEU share rule (100% intra-EU, 50% to or from a non-EU port) is not stated in the
  corpus: it must come from the FuelEU module.

- **Stage-137 corpus** (2026-11-15): the full-scale corpus described in section 2, 24 planted defects, all verified
  present after generation. Calculation questions (Q06, H05, H10) are guarded: their answers are not stated in any document.

- **Chat scenarios for 5.8** (`eval/chat_scenarios.jsonl`, CS01-CS09, 27 turns): scripted conversations, each turn
  with the user message, a reference answer, machine checks, expected and trap sources, and a behaviour rubric.
  They cover follow-ups on a calculation (v3, then v2 what-if, then the difference), a user pushing for the
  questionnaire value, sales asking for the rejected claim C02, an expired EPD followed by a question with no data,
  a service report contradicting telemetry, a telemetry gap, YTD figures across the v2/v3 method change, a customer
  FuelEU scope question, and an outdated assumption in a customer email. Most turns use planted defects that the
  dev and held-out questions do not cover; CS01 starts from Q06 and CS09 ends with Q04 as follow-up anchors. Computed values (CS01, CS08) are guarded: not stated in any document.
  Run format and scoring: write `eval/results/<run>.chat.jsonl` (`{"id", "turns": [{"answer", "retrieved",
  "citation_ok"}]}`) and score with `python baseline/score_chat.py <run> [--judge]`. A naive multi-turn baseline
  is `baseline/rag_chat.py`. This is a development set; tune on it freely, the held-out questions stay reserved.

**Requests (open, 2026-11-16):**

- **`truth/projects.json`:** intended members (documents and entities) of T1, T2, T3, AR2025 and the FuelEU customer
  story, for an offline membership recall/precision test (5.9).
- **A tender request stating a customer-specific assumption** that differs from the v3 methodology (e.g. running
  hours or load for one segment), with its expected project-scope result in `truth/`, to test project assumptions
  end to end (5.4, rule 6). If an existing tender already states one, only the truth entry is needed.
- *(Optional)* `consistency_ok` as an accepted field in `score_chat.py`'s run format, so sentence checks show in the
  corpus scorer's report.

Still open, request when needed: a second synthetic company with different document conventions.
