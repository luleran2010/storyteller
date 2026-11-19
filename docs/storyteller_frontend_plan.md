# Sustainability Storyteller: frontend plan

Version 2, 2026-11-16. Written for the session that implements the web application. It builds on
`storyteller_implementation_plan.md` version 2 (the backend plan, referred to as **BP**); section numbers like
"BP 5.5" point there. Read BP sections 0-5 first.

**Changes from version 1** (from `claude/storyteller_plan_change_proposal.md`, decisions of 2026-11-16):

- **Projects** (full option): project switcher, project filter and membership chips on every list, a Projects
  screen with members, rule editor and project assumptions (new 3.8), project endpoints in the API (BP 5.9).
- **Project assumptions** are shown and labelled wherever they are used, and never in company-level figures
  (hard rule 6).
- **Sentence checks** (full option): qualifier tooltips on every number, flagged sentences in chat and narratives,
  claim kinds and plan flags in the content plan review, and a soft approval gate (override with a reason)
  (BP 5.10).
- **Review decisions of 2026-11-16** (section 10): screens are prototyped in Penpot with the Labyrinth UI free
  kit before implementation (7, F0a); demo login with seeded accounts, as simple as possible (6); PDF export
  only (3.5); English only (7); the project switcher remembers the last project per user (4.3).

File names: in the claude.ai project this document is `claude/storyteller_frontend_plan_v2.md` and the backend
plan is `claude/storyteller_implementation_plan_v2.md`. In the repository they are
`docs/storyteller_frontend_plan.md` and `docs/storyteller_implementation_plan.md`.

---

## 0. Scope

**In scope:** a web application that companies use to work with the Storyteller system:

- review documents and data issues,
- inspect calculations and their traces,
- generate, review and approve narratives,
- consult the system in a chat (BP 5.8, ported from Kompass),
- organise work in projects (BP 5.9).

Also in scope: the HTTP API layer (`storyteller/api/`) that the frontend talks to.

**Out of scope:**

- the knowledge layer, calculation modules and agents themselves (BP),
- the synthetic data (`wartsilli-corpus`).

The frontend never computes or rewrites numbers. It displays values from the API together with their citations.
It never runs the sentence checks itself either: it renders the backend's consistency report.

**Hard rules (in addition to BP section 0)**

1. **Every number on screen is clickable back to its evidence**: a trace step, a resolved fact, or a document
   location. A number without evidence is shown greyed out, with an "untraced" badge. It is never shown as
   plain text.
2. **Status is always visible.** Superseded, expired, stale, conflicting, what-if and project-assumption data are
   labelled wherever they appear, not only on a details page.
3. **Humans decide, the system records.** Overrides (for example "use this EPD value"), approvals, rejections,
   project membership changes, project assumptions and sentence-flag overrides are explicit actions. Each one has
   a reason field and an audit entry. The UI never silently changes a resolved fact.
4. **Company-agnostic.** No Wartsilli names, colours or labels in code. Branding, terminology, segment names,
   document types and project kinds come from the company profile (`GET /api/profile`).
5. **Runs on-premise.** Data and models stay local (BP rule 3). No external fonts, CDNs or analytics. Every
   asset is bundled.
6. **The project scope is always visible.** When a project is selected, the top bar says so on every screen.
   Company-level figures (overview headline cards, annual report narratives) are never computed in a project scope
   and never show project-assumption values (BP rule 6). A project view that shows a company-level number labels it
   "company level".

---

## 1. Users and what they need

| Role | Typical person (Wartsilli) | Main tasks | Main screens |
|---|---|---|---|
| Sustainability analyst | Anna Virtanen | Prepare figures, resolve conflicts, write report text | Data issues, Calculations, Narratives, Chat |
| Head of sustainability | Heidi Nieminen | Approve narratives and claims, see headline status | Overview, Narratives (approve), Claims |
| Engineer / R&D | Petri Salo | Check that test data is used correctly, ask "what if" | Chat, Calculations, Documents |
| Sales / tender team | Jussi Koskinen | Customer statements and tender answers with safe claims; tender projects and their assumptions | Projects, Narratives (customer), Chat, Claims |
| Auditor (read-only) | external | Follow any reported number down to the source | Calculations, trace graph, audit log |
| Admin | IT / project | Users, workspace, company profile, models | Settings |

Roles map to permissions (section 6), not to separate apps.

---

## 2. Information architecture

```mermaid
flowchart LR
    TOP[["Top bar: project switcher<br/>(All / one project)"]]
    NAV["Sidebar"] --> OV["Overview"]
    NAV --> PRJ["Projects"]
    NAV --> DOC["Documents"]
    NAV --> ISS["Data issues"]
    NAV --> CALC["Calculations"]
    NAV --> NAR["Narratives"]
    NAV --> CHAT["Chat"]
    NAV --> CLM["Claims"]
    NAV --> SET["Settings"]
    EP[["Evidence panel<br/>(opens from any number,<br/>on every screen)"]]
    TOP -. "?project=" .-> DOC
    TOP -.-> ISS
    TOP -.-> CALC
    TOP -.-> NAR
    TOP -.-> CHAT
    OV -.-> EP
    CALC -.-> EP
    NAR -.-> EP
    CHAT -.-> EP
    ISS -.-> EP
    PRJ -.-> EP
```

Two shared elements tie the screens together:

- the **evidence panel**, a right-hand side panel as in Kompass, which opens when any number, citation or status
  badge is clicked (section 4.1);
- the **project switcher** in the top bar, which sets the project scope for every list and for new chats and
  narratives (section 4.3).

---

## 3. Screens

### 3.1 Overview

- **Headline cards** (always company level, hard rule 6):
  - Category 11 total, Category 1 total, Scope 1 and Scope 2 for the reporting year.
  - Each card shows the value (clickable), the method version (for example "methodology v3"), the trend against
    the previous quarter, and a `stale` badge if an input changed.
  - With a project selected, the cards stay company-level and carry a "company level" label; the project's own
    figures are on its project page (3.8).
- **Data health:**
  - Number of open conflicts, plausibility flags, coverage gaps, expired sources and narratives with sentence flags.
  - Each count links to the filtered list. With a project selected, the counts are restricted to the project.
- **Recent activity:** approvals, overrides, sentence-flag overrides, new documents, project changes, narratives
  waiting for approval.
- **Quarter view:** year-to-date figures per quarter. It marks where the method changed (Q2 to Q3, v2 to v3), so
  the version trap is visible.

### 3.2 Documents

- **Catalog table** (BP 5.2):
  - Columns: title, type, date, version, status (current / superseded / expired, plus `status_reason`), linked
    entities and projects.
  - Filters: type, status, entity, folder, project (also set by the switcher).
  - With a project selected: project members first; non-members are hidden by default, with a toggle "show shared
    documents" (matches the backend's boost mode, BP 5.3).
- **Document view:**
  - The rendered text (Markdown/EML), or the table preview for CSV/XLSX.
  - Extracted facts are highlighted in the text. Clicking one opens it in the evidence panel. Facts that set a
    project assumption are highlighted with the `project assumption` badge.
  - A banner says when a newer version exists ("Superseded by …, open current").
  - **Membership chips** for its projects, with origin (rule / derived / manual / suggested) and reason in a
    tooltip; "Add to project" and "Remove from project" through `AuditButton`. Suggested memberships show
    "Confirm" and "Reject".
- **Upload:**
  - Drag and drop files into the workspace corpus. With a project selected, the upload offers "add to <project>".
  - Ingestion progress is shown per step: catalog, entities, projects, facts, store.
  - Afterwards: "new conflicts found: 2", "matched projects: T1".
- No editing of documents. They are sources.

### 3.3 Data issues (review queue)

This is the human-in-the-loop part of BP 5.4.

| Issue type | Example (Wartsilli corpus) | Actions |
|---|---|---|
| Conflict | Supplier E: EPD 2.10 vs questionnaire 2.45 tCO2e/t | Accept rule winner, choose another value, mark "needs supplier contact" |
| Plausibility | Questionnaire value 2,100 "tCO2e/t" (probable kg/t) | Accept diagnosis (convert), reject value |
| Coverage gap | V20 Riga Courier: telemetry 9 of 12 months | Acknowledge, attach explanation, request data (3.10) |
| Expired / superseded source in use | 2021 EPD referenced in a draft | Replace with current, keep with justification |
| Unapproved claim in a draft | "lowest lifecycle emissions in class" (rejected C03) | Remove, request claim review |
| Conflict within a project | Two T1 documents state different running hours | Accept rule winner, choose another value (project scope) |

- A difference between a project assumption and the company-level value is **not** an issue (BP 5.4); it is shown
  on the project page.
- The list is grouped by entity and sorted by impact: how many headline traces depend on the fact (BP 4c
  `calc_inputs`). Filter by project (also set by the switcher).
- The detail view shows all competing values side by side, each with its evidence (quote, document, date,
  status), the applied source rule and its note, and the affected calculations.
- An action creates an **override** (`POST /api/facts/{key}/override`) with a mandatory reason. Dependent traces
  become `stale`. A "recompute now" button is offered.

### 3.4 Calculations

- **Trace list** (BP 4c `calc_results`): module, headline value, unit, period, module version, scenario
  (reported / what-if), project (empty = company level), status (current / stale), created, run.
  Filters: module, status, scenario, project.
- **Trace view:**
  - **Explanation** tab: the readable path from the headline down to the inputs (`trace.explain()`), each step
    with value, formula, reference, evidence and qualifiers.
  - **Graph** tab: interactive trace graph. Phase F2 embeds `tracecalc.graph.to_html` in an iframe, as Kompass
    does with `/graph`. A native component (Cytoscape.js) can replace it later if needed.
  - **Inputs** tab: every input with its evidence, basis and rejected alternatives. Superseded alternatives are
    shown struck through. Inputs from a project assumption carry the `project assumption` badge and show the
    company-level value they replace.
  - **Compare** tab: choose another trace of the same module (for example v2 vs v3, before vs after an override,
    or **project scope vs company level**). Changes per step come from the API. The browser never calculates them.
- **What-if:**
  - Choose a module and override one or more inputs (for example the container load factor), optionally in a
    project scope.
  - The backend runs it (`POST /api/calc/run`) and stores it as a separate trace labelled "what-if". It is
    never mixed into reported totals.
- **Membership chips** for the trace's projects (derived, with reason).
- Export: trace JSON, HTML graph, CSV of steps (with qualifier columns).

### 3.5 Narratives

The workflow follows BP 5.7.

1. **Request:**
   - Audience (customer / report / management), topic, entities (for example W-32DF and NordShip), project
     (default: the switcher's project; "none" for company-level texts such as the annual report), length and
     language.
   - Templates come from the profile, for example "Category 11 paragraph for the annual report" or "Customer
     statement on engine efficiency". A template may fix the scope (the annual report template is always company
     level).
2. **Content plan review:**
   - The proposed claims are listed, each with its **kind** (value / comparison / change / trend / share), its
     bound facts or trace steps, and their qualifiers (period, method, basis, project).
   - Plan-level sentence-check flags (BP 5.10 C1, C2, C4) are shown on the claim, with the message, before any
     prose is written; for example "compares v2 and v3 values". The user can rebind, remove or keep the claim
     (keeping it means the writer must disclose the difference).
   - The user can remove claims, reorder them, or add one from the evidence panel ("use this value").
   - Unapproved claims are blocked, with the claim register's reason.
3. **Draft:**
   - The prose with clickable numbers (the same `CitedText` component as the chat).
   - Sentences that still have flags after the backend's repair round are marked (4.2), with the check message.
   - A side list of all sources used, and a warnings box (stale inputs, assumptions, project assumptions, synthetic
     sources, open sentence flags).
4. **Review and approve:**
   - Comments per paragraph, request changes (regenerate with instructions), approve.
   - **Soft gate:** if sentence flags remain, "Approve" opens a dialog listing each flag. Each flag needs an
     override reason; approval is recorded with the overrides (`consistency_overrides`) in the audit log.
   - Approval freezes the narrative together with the trace ids it uses and its consistency report.
5. **Export:**
   - PDF only for now (decision 10-3). Other formats (DOCX, Markdown) can be added later in the backend export.
   - An optional appendix lists the sources, calculation steps and project assumptions used, so auditors can follow
     any number. Overridden sentence flags are listed in the appendix when the export is for review.
- **Narrative list** with status: draft, in review, approved, outdated, and a "flags" column (open / overridden).
  "Outdated" means an approved narrative's traces became stale. It is shown with a "regenerate" action and a diff.
  Filter by project.

### 3.6 Chat (consulting)

The chat is ported from the Kompass page (`kompass/static/index.html`) and its interaction model. Backend:
BP 5.8.

- **Conversation list:**
  - Left column: the user's conversations, with title, date, project chip and pinned items.
  - New chat, in the switcher's project scope. Conversations are stored per user (BP 5.8 persistence), not only in
    the browser. Filter by project.
- **Message stream:**
  - Server-sent events from `POST /api/chat`.
  - Event types as in Kompass: `text`, `thinking`, `progress`, `tool_call`, `tool_result`, `facts`, `repair`,
    `done`, `error`.
  - Text is shown as it arrives. `{{F3}}` references show a placeholder chip until the `facts` event resolves
    them.
- **Tool activity line:**
  - Collapsible, for example "Looked up 2 calculations, read 1 document".
  - Hidden by default, open for engineers and auditors (user preference).
  - A `repair` event shows as "Checking numbers and sentences…" in the activity line.
- **Citations:**
  - Every number in the final answer (`done.text` with markers) is a clickable chip that opens the evidence
    panel. The chip tooltip shows its qualifiers (4.2).
  - Document citations open the document view at the location.
  - If `done.citation_ok` is false, the uncited numbers are shown greyed out, with a note "not verified against a
    source".
  - If `done.consistency_ok` is false, the flagged sentences are marked (4.2), with the check message.
- **Focus:**
  - A selector above the input: "Ask about…" any trace, document, entity, narrative or project.
  - Also set automatically when the chat is opened from another screen ("Ask about this calculation" button on
    the trace view, document view, issue detail, narrative draft and project page).
  - Sent as `focus` with the message. A project focus sets the conversation's project scope and is shown as a chip
    above the input.
- **Suggestions:**
  - Starter questions from the profile, plus context-specific ones for the focus object, for example "Where does
    this number come from?", "What changes with methodology v2?", "What does this mean for the customer's
    FuelEU balance?", "Which assumptions differ in this project?".
- **Hand-offs:**
  - "Turn this answer into a narrative" (pre-fills the narrative request with the cited facts and the project).
  - "Open as issue" (when the user disagrees with a value, this creates a review item with the conversation
    link).
- **Model selector:** only for admins or in development mode, as in Kompass `/api/models`.
- **Feedback:** thumbs up/down with an optional comment, stored with the message for evaluation. A flagged sentence
  has its own "flag is wrong" feedback, used to tune the lexicon.

### 3.7 Claims

- Claim register view: id, text, status (approved / pending / rejected), reason, owner, and where it is used
  (narratives, drafts, chat answers), with projects.
- Approve and reject are limited to the head of sustainability role. The reason and evidence are mandatory.
- Search by text, so sales can check a phrase before using it.

### 3.8 Projects

- **Project list:** name, kind, period, status (active / archived), counts of members by kind, open issues,
  stale traces, narratives in review, number of project assumptions. Filter by kind and status.
- **Project page** (an overview restricted to one project):
  - **Summary:** description, period, kind, headline figures computed in project scope (each labelled "project
    scope", with a link to the company-level figure).
  - **Members** tab: grouped by kind (documents, entities, facts, calculations, narratives, conversations, issues,
    claims). Each row shows origin and reason. Actions: add, remove (stored as an exclusion), confirm or reject
    suggestions. Every action uses `AuditButton`.
  - **Assumptions** tab: each project assumption with its value, unit, source (document passage or manual
    reason), the company-level value it replaces, and the calculations that use it. Actions: add a manual
    assumption (only for attributes the profile allows, BP 5.4 `project_override`), edit, remove; each change
    marks dependent project traces stale and offers "recompute now".
  - **Rules** tab: the membership rules (paths, entities, document types, assumption sources) in a structured
    form, with a **preview** of matching members before saving ("12 documents would be added, 1 removed").
  - **Activity:** audit entries for this project.
  - "Ask about this project" opens the chat with a project focus; "New narrative" opens the request with the
    project set.
- **Create project:** name, kind (from the profile's list, free text allowed), period, initial rules with preview.
  Implemented as the New project dialog on the All-projects overview: id (suggested from the name), aliases, entity
  rules (any linked document, or only documents mainly about the entity), path globs, shared document types and
  assumption sources; the preview (`POST /api/projects/preview`) lists the documents and entities the rules give.
  `POST /api/projects` appends the project to the profile's `projects.yaml` (comments kept, the entry says who created
  it), writes it to the catalog with its rule members and derived memberships, and is audited (`project.create`).
  Assumption sources take effect at the next ingest.
- **Archive project:** archived projects are hidden from the switcher and stay readable.

### 3.9 Settings

- **Workspace:** company name, reporting date, language, logo and colour (branding only).
- **Company profile editor** (BP profile YAML):
  - Structured forms for source rules (precedence lists, `project_override` per attribute), plausibility ranges,
    entity aliases (merge and split), document type rules, segment names and project kinds.
  - **Writer lexicon** (BP 5.10): direction words, hedges, achievement verbs, disclosure phrases, period and method
    patterns. Each change runs the backend's consistency fixtures and shows recall and precision before saving.
  - Each change is validated by the backend and versioned. Changes that affect resolved facts show their impact
    before saving ("3 facts would change winner").
- **Calculation modules:** the list with version, reference document and validation report (`VALIDATION.md`
  from BP 6.1 D). The code generator review screen (spec and open questions) is a later phase (F6).
- **Models:** local chat and embedding model names (Ollama), read-only for non-admins. There is no cloud model
  option (BP decision 9.2-5).
- **Users and roles.**
- **Audit log:** every override, approval, sentence-flag override, project and membership change, project
  assumption change, profile change and upload, with who, when, what, why and links. Filterable and exportable
  (CSV).

### 3.10 Data requests

Asking someone for a value a calculation needs and the facts do not have.

- **Input check:** the Run a calculation dialog lists the inputs a run would use (`POST /api/calc/check`, nothing is
  calculated): found inputs with their value and source document, missing ones and optional missing ones. Run waits
  until every required input has a value.
- **Where it would come from:** for a missing input, the document types that state it (profile `fields` and
  extraction rules, in source-rule precedence) and who could be asked: the author of the entity's document that does
  not state it, else the people who write that kind of document, the supplier or customer the value is about, and in
  a project scope the project's customers. Inferred only; spreadsheets have no author, so some inputs have no
  suggestion.
- **Request:** to an app user, a person or organisation from the documents, or a typed name, with a message and an
  optional date (`POST /api/requests`). A demo user is linked to the person they are in the documents
  (`config/demo_users.yaml` `person`), so a request to that person is asked of them. Storyteller sends nothing: for
  someone without a login the user copies the message.
- **Requests page:** Asked of me · Asked by me · All, by status and project scope. A request closes by itself when its
  value arrives (a manual value, or a new document and re-ingest) and records where the value came from; an answered
  request offers to run its calculation. The requester (or an analyst or head) may cancel one, with a reason. Every
  step is audited (`request.create`, `request.answered`, `request.cancel`).
- Later: answering in the app (the person asked enters the value), document upload, owners configured per attribute
  or document type, requests from data issues ("needs supplier contact", "request data").

---

## 4. Shared components

### 4.1 Evidence panel

Opened from any clickable value. It shows, depending on the target:

| Target | Content |
|---|---|
| Trace step (`{{trace_id::step_id}}`) | Label, value, unit, kind, **qualifiers** (period, method, scope, basis, entity, project), formula, reference (article or methodology section), evidence list (source, locator, status, date, quote), alternatives with rejection reasons, depends-on and used-by steps (clickable), "open graph", "ask in chat" |
| Resolved fact (`{{fact:key}}`) | Winning value with evidence and qualifiers, competing values, applied rule, override history, dependent traces |
| Project assumption (`{{fact:project/key}}`) | Project value with its source and reason, the company-level value it replaces, dependent project traces, link to the project's Assumptions tab |
| Document location (`[path#locator]`) | Document title, status, date, projects, the quoted passage highlighted, "open document" |
| Change between traces (`{{a>b::step}}`) | Both values and the change, with both sets of qualifiers side by side (differences highlighted, e.g. v2 vs v3), with links to both traces |
| Sentence flag | The sentence, the check (C1-C6), the message, the facts involved with their qualifiers, and the override (if any) with its reason |

The panel keeps a back-stack, so a user can walk headline → input → document and return.

### 4.2 `CitedText`

Renders text that contains citation markers (Kompass marker grammar, extended in BP 5.8) and the backend's
consistency report:

- `{{trace_id::step_id}}`, `{{a>b::step_id}}`, `{{a>b::step_id%}}`, `{{fact:key}}`, `{{fact:project/key}}`,
  `[path#locator]`.
- The value written before a marker becomes the chip text. The marker itself is never shown.
- Chip colour shows the evidence status: current, assumption, project assumption, what-if, stale, or unverified
  (from the citation report). What-if and project-assumption chips also carry an inline text label, not colour
  alone.
- **Chip tooltip** shows the qualifiers: period, method, basis, and project if set.
- **Sentence flags:** sentences listed in the consistency report (`{start, end, check, message}`) get a dotted
  underline and an issue icon; the tooltip gives the check message; clicking opens the flag in the evidence panel.
  Overridden flags are shown with a muted icon and the override reason.
- Used in chat answers, narrative drafts and exported HTML.

The marker grammar and the consistency report format live in **one** shared definition, tested against the
backend checker's examples. A mismatch between how the backend checks citations and sentences and how the
frontend renders them would mean a number or sentence is shown as checked without having been checked.

### 4.3 Others

- `ProjectSwitcher` (top bar: "All" or one active project; stored in the URL as `?project=`, so links keep the
  scope; recent projects first; remembers the last project per user across sessions, but a `?project=` in the URL
  always wins, decision 10-7)
- `ProjectChip` (project name; origin and reason in the tooltip for memberships)
- `StatusBadge` (current / superseded / expired / stale / conflict / what-if / project assumption / company level /
  synthetic)
- `QualifierList` (period, method, scope, basis, project; used in tooltips, evidence panel and plan review)
- `EntityChip` (canonical id plus alias tooltip)
- `ValueCell` (number formatting by locale with unit; never re-rounds beyond the value the API sends)
- `DiffView` (narrative versions, trace comparisons)
- `AuditButton` (every action with a mandatory reason)
- `RulePreview` (shows what a project rule or profile change would add, remove or change before saving)
- `JobProgress` (ingestion, recompute and narrative generation through SSE)

---

## 5. API contract (`storyteller/api/`, FastAPI)

The frontend uses only these endpoints. The OpenAPI schema is generated from pydantic models, and the TypeScript
client is generated from it (`openapi-typescript`). Types are never written by hand.

| Area | Endpoints |
|---|---|
| Session | `GET /api/me`, `POST /api/auth/login`, `POST /api/auth/logout` |
| Workspace | `GET /api/profile`, `PUT /api/profile/{section}` (validate, then preview impact, then save; the `writer_lexicon` section returns fixture recall/precision in the preview), `GET /api/profile/history` |
| Overview | `GET /api/overview?project` (headline cards are always company level with trace ids; health counts and activity follow the project) |
| Projects | `GET /api/projects?kind&status`, `POST /api/projects`, `GET /api/projects/{id}` (summary, counts, project-scope headline figures), `PUT /api/projects/{id}` (rules, with `?preview=true` for the member diff), `POST /api/projects/{id}/archive`, `GET /api/projects/{id}/members?kind&origin`, `POST /api/projects/{id}/members` (add, with reason), `DELETE /api/projects/{id}/members/{kind}/{object_id}` (exclusion, with reason), `POST /api/projects/{id}/members/{kind}/{object_id}/confirm` (suggestion), `GET /api/projects/{id}/assumptions`, `POST /api/projects/{id}/assumptions`, `PUT/DELETE /api/projects/{id}/assumptions/{key}` |
| Documents | `GET /api/documents?type&status&entity&project&shared`, `GET /api/documents/{id}` (content, facts, status, projects), `POST /api/documents` (upload, optional `project`), `GET /api/jobs/{id}/events` (SSE progress) |
| Entities | `GET /api/entities?type&q&project`, `GET /api/entities/{id}` (aliases, linked documents, facts, traces, projects) |
| Facts and issues | `GET /api/issues?type&status&entity&project`, `GET /api/issues/{id}`, `GET /api/facts/{key}?project`, `POST /api/facts/{key}/override`, `POST /api/issues/{id}/resolve` |
| Calculations | `GET /api/calcs?module&status&scenario&project`, `GET /api/calcs/{trace_id}` (trace JSON with qualifiers), `GET /api/calcs/{trace_id}/explain`, `GET /api/calcs/{trace_id}/graph` (HTML), `GET /api/calcs/compare?a&b`, `POST /api/calc/run` (what-if, optional `project`), `POST /api/calcs/recompute` |
| Evidence | `GET /api/evidence?marker=` (one endpoint that resolves any marker, including project assumptions and sentence flags, to evidence panel content) |
| Narratives | `GET/POST /api/narratives` (`project` optional), `POST /api/narratives/{id}/plan`, `PUT /api/narratives/{id}/plan` (returns plan-level flags), `POST /api/narratives/{id}/draft` (SSE; final event carries the consistency report), `POST /api/narratives/{id}/comments`, `POST /api/narratives/{id}/approve` (body: `consistency_overrides: [{flag_id, reason}]`; 409 problem JSON listing open flags if any flag lacks an override), `GET /api/narratives/{id}/export?format=pdf` |
| Chat | `GET /api/conversations?project`, `POST /api/conversations` (`project` optional), `GET /api/conversations/{id}`, `DELETE /api/conversations/{id}`, `POST /api/chat` (`{conversation_id, message, focus?}`, SSE, Kompass events; `done` carries `citation_ok` (Kompass `ok`, renamed), `consistency_ok`, `consistency`), `POST /api/chat/feedback` (also flag feedback: `{message_id, flag_id, kind: "flag_wrong"}`), `GET /api/models` |
| Claims | `GET /api/claims`, `POST /api/claims/{id}/decision` |
| Audit | `GET /api/audit?actor&type&project&from&to`, `GET /api/audit/export` |

- **Consistency report format** (shared with BP 5.10):
  `{ok: bool, flags: [{id, start, end, check: "C1".."C6", message, facts: [marker], override?: {reason, user, at}}]}`.
  Offsets are character offsets in the marker-resolved text that the frontend renders. `id` is the `flag_id` used
  in approval overrides and flag feedback.
- **Sentence-flag marker** for the evidence endpoint: `flag:<message_id|narrative_id>/<flag_id>`
  (`GET /api/evidence?marker=flag:...`).
- **Streaming:** use `fetch` with a readable stream for POST endpoints, because `EventSource` only supports GET.
  Kompass already does this. Reconnect is not needed for chat. Job progress (GET) uses `EventSource`.
- **Errors:** RFC 7807 problem JSON. Shown as toasts or inline, never silently swallowed.
- **Concurrency:** one active answer per conversation (Kompass `session.lock`). The UI disables the input while
  a turn runs, and offers "stop", which aborts the fetch and makes the backend close the generator.

---

## 6. Security and multi-company use

- **Workspace = one company:** its own corpus folder, profile, SQLite stores, traces, projects and conversations.
  - One installation can host several workspaces (for example `wartsilli` and a second test company). Most real
    deployments will be one company on-premise.
  - Every API path is scoped to the current workspace on the server side. Projects are inside a workspace; they
    are not a security boundary (everyone in the workspace can read every project).
- **Authentication (demo, as simple as possible, decision 10-2):**
  - Seeded demo accounts, one per role (analyst, head, engineer, sales, auditor, admin), defined in
    `config/demo_users.yaml` with simple passwords. The login page lists them, so a presenter can switch role in
    one click to show the permissions.
  - The session is an httpOnly, `SameSite=Strict` cookie. No sign-up, password reset or user management screens.
  - Company single sign-on (OIDC, e.g. Microsoft Entra ID) is only needed for a real pilot and is out of scope for
    the demo.
- **Permissions:**

  | Action | analyst | head | engineer | sales | auditor | admin |
  |---|---|---|---|---|---|---|
  | Read everything in workspace | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
  | Upload documents | ✓ | ✓ | ✓ |  |  | ✓ |
  | Override facts, resolve issues | ✓ | ✓ |  |  |  |  |
  | Create and edit projects, change memberships | ✓ | ✓ | ✓ | ✓ |  | ✓ |
  | Set project assumptions | ✓ | ✓ |  | ✓ |  |  |
  | Create narratives, chat | ✓ | ✓ | ✓ | ✓ | chat only |  |
  | Approve narratives (incl. sentence-flag overrides), decide claims |  | ✓ |  |  |  |  |
  | Edit profile (incl. writer lexicon), users, models |  |  |  |  |  | ✓ |

- **No secrets in the frontend.** All models run locally on the server; no API keys are needed.
- Uploaded files are stored as received and never executed. Size and type limits apply.

---

## 7. Technology

| Concern | Choice | Why |
|---|---|---|
| Framework | **Vue 3 + TypeScript + Vite** | Familiar to the project owner; small bundle; good for on-prem |
| State / data | Pinia (UI state, current project), TanStack Query for Vue (server data, caching, invalidation after overrides and project changes) | Overrides and project assumption changes invalidate traces and issues in one place |
| Routing | Vue Router | One route per screen; evidence panel state (`?ev=<marker>`) and project scope (`?project=<id>`) in the URL query, so links can be shared |
| Prototype design | **Penpot**, starting from the [Labyrinth UI free kit](https://penpot.app/penpothub/libraries-templates/labyrinth-ui-free-kit) (decision 10-1) | Screens are designed and reviewed before code (F0a); the kit's design tokens (colours, type, spacing) are exported and become the app's theme tokens. Licence checked 2026-11-16 (free kit, commercial use allowed); the dark palette was designed in the prototype. **F0a output:** Penpot file "Storyteller prototype" ([view on penpot.app](https://design.penpot.app/?screen=viewer&file-id=b8fd086c-7289-8061-8008-f4a3915bb8b4&page-id=3f92a386-fa5a-8003-8008-f4645541b89e&section=interactions&index=0&share-id=f4d75811-1f32-4240-93c8-3e06a00867b2), View mode; pick a flow from the flow list), tokens in `docs/design/tokens.json` (move to `storyteller/web/src/theme/tokens.json` in F0), screen PNGs in `docs/design/prototype/light/` and `dark/`, build notes in `docs/storyteller_penpot_prototype_plan.md` |
| UI components | PrimeVue in unstyled mode, styled with the tokens from the Penpot prototype (proposed); Naive UI as fallback | Data tables with filter and sort, tree, splitter; unstyled mode lets the app follow the prototype instead of a library's default look |
| Charts | ECharts (bundled) | Quarter trends, coverage timelines |
| Trace graph | iframe of `tracecalc.graph.to_html` (F2); optional Cytoscape.js later | Reuse what exists |
| Markdown | markdown-it plus DOMPurify | Rendering documents and answers safely |
| Export | Backend (WeasyPrint, PDF only for now) | One implementation for UI and API users |
| i18n | English only (decision 10-5); UI strings kept in one file so a translation can be added later | Demo audience works in English |
| Tests | Vitest (components, marker parser, consistency report rendering), Playwright (end-to-end against a mock API that replays recorded SSE streams) | Deterministic tests without a model |
| Packaging | Docker Compose: `api` (FastAPI + uvicorn), `web` (nginx serving the built app, proxy `/api`), `ollama` | One command to run on-prem |

Design direction: calm, dense, document-like (tables and text, not decorative cards). Light and dark themes, as
in Kompass. WCAG 2.1 AA contrast. Full keyboard navigation for tables and the evidence panel. Status is never
shown by colour alone (badge plus icon plus text); sentence flags use an underline style plus an icon, never colour
alone.

Repository: `storyteller/web/` inside the backend repository (one repository, one version). The API package is
`storyteller/src/storyteller/api/`.

---

## 8. Phased roadmap

The phases depend on the backend phases (BP section 8). The **mock API** (fixtures recorded from the Wartsilli
corpus) lets frontend work start before the backend phases are finished.

| Phase | Work | Needs backend | Acceptance |
|---|---|---|---|
| **F0a. Prototype** (1.5-2 days) | Penpot file from the Labyrinth UI kit: layout and top bar with project switcher, chat with citation chips and a flagged sentence, evidence panel, trace view, narrative plan review and approval dialog, project page; light and dark; export design tokens | none | Prototype reviewed by the Demola team; tokens exported as JSON for F0 |
| **F0. Skeleton** (1 day) | Vite app, routing, layout, theme tokens from the F0a export, `ProjectSwitcher` shell with `?project=` in the URL, generated API client, mock API with fixtures, Playwright setup | none | App runs against mock and real API; CI builds and tests |
| **F1. Chat** (2.5-3 days) | Port Kompass page: conversation list with project chips and filter, SSE stream, `CitedText` with qualifier tooltips and sentence flags, evidence panel (trace steps, sentence flags), focus (incl. project), suggestions, feedback (incl. "flag is wrong"); demo login with seeded role accounts | BP phase 8 minimal (chat over stored traces); the consistency report in `done` arrives with BP phase 5, so sentence flags are built and tested against the mock API until then | A user asks Q06 and clicks every number down to the FAT report and methodology note; uncited numbers greyed out; a recorded stream with a sentence flag renders the underline and message |
| **F2. Calculations, documents, projects basics** (3-3.5 days) | Trace list and view (explanation with qualifiers, graph iframe, inputs with project-assumption badges, compare incl. project vs company, which shows real differences only once project assumptions exist in BP phase 4), document catalog and view with project filter and membership chips, add/remove membership, status badges, "ask in chat" hand-offs | BP phases 2-3 | Auditor walk-through: Scope 1/2 total down to the six facility files without leaving the app; switching to T1 filters documents and calculations and keeps the scope in shared links |
| **F3. Data issues** (2-3 days) | Review queue with project filter, competing values view, overrides with reasons, stale propagation, recompute, audit log | BP phase 4 | All planted conflicts in the corpus appear as issues; an override marks dependent traces stale and the overview updates |
| **F4. Narratives** (3.5-4 days) | Request with project, content plan review with claim kinds, qualifiers and plan flags, streaming draft with sentence flags, comments, soft approval gate with per-flag override, PDF export with appendix, outdated detection | BP phase 5 | Customer statement for W-32DF / NordShip approved and exported as PDF with a source appendix; a rejected claim cannot be added; approving a draft with a planted v2/v3 comparison requires an override reason, which appears in the audit log |
| **F5. Overview, projects, claims, settings** (3.5-4 days) | Overview cards (company level) and health per project; Projects screen (list, project page with members, assumptions, rules with preview, activity, create, archive); claim register; profile editor with impact preview, `project_override` per attribute and writer lexicon with fixture results; users and roles; upload with job progress and project | BP phases 2-5 | New company workspace set up from an empty profile without touching code; a project assumption added for T1 marks T1 traces stale and leaves the overview headline cards unchanged |
| **F6. Codegen review** (2 days, later) | Spec review UI for BP section 6: quantities, formulas, open questions, validation report, approve module | BP phase 6 | A reviewer answers open questions and registers the generated module from the UI |
| **F7. Project suggestions** (0.5 day, optional) | Confirm/reject suggested memberships on the document view and the project Members tab | BP phase 9 | Suggested memberships are not used for filtering until confirmed |

Chat comes first. It is the most visible feature for the Demola presentation, and it already works in Kompass,
so it is the fastest path to a demo on the Wartsilli corpus.

---

## 9. Testing and evaluation

- **Unit:** the marker parser and `CitedText` are tested against the backend checker's examples (shared fixture
  file in the repository); consistency report rendering is tested against `tests/fixtures/consistency/` (BP 5.10,
  same file as the backend); number formatting; permission guards; `ProjectSwitcher` URL round-trip.
- **End-to-end** (Playwright, mock API):
  - the chat stream with a repair event and one remaining sentence flag,
  - clicking a citation down three levels,
  - override with reason and the stale badge appearing,
  - narrative approval with a sentence-flag override, and export,
  - switching to a project: lists filter, the overview headline cards stay company level and labelled,
  - adding a project assumption: project traces become stale, company traces do not,
  - removing a derived member: it stays removed after a mocked recompute,
  - role restrictions (sales cannot approve; auditors cannot change memberships).
- **Real-model smoke test** (manual, before demos): the 13 dev questions asked in the chat UI; every final answer
  has `citation_ok = true` or visibly greyed-out unverified numbers, and every remaining sentence flag is visible.
- **Usability:** a 30-minute task test with 3-5 people (Demola team members, ideally someone from the company):
  "find where the reported Category 11 total comes from", "resolve the Supplier E conflict", "prepare a
  customer statement for the T1 tender with its own running hours", "find out why a sentence is flagged". Note
  time and errors.

---

## 10. Decisions to confirm

1. ~~UI component library~~ **Decided 2026-11-16:** screens are prototyped in Penpot from the Labyrinth UI free
   kit (F0a). Open detail: confirm PrimeVue (unstyled) as the implementation library once the prototype exists.
2. ~~Authentication~~ **Decided 2026-11-16:** as simple as possible for the demo: seeded accounts per role, no SSO
   (section 6).
3. ~~Export formats~~ **Decided 2026-11-16:** PDF only for now.
4. Whether auditors get their own read-only accounts or exported trace packages. **Deferred** (decide later).
5. ~~Interface languages~~ **Decided 2026-11-16:** English only.
6. ~~Projects and sentence checks: minimal or full; approval gate~~ **Decided 2026-11-16:** full options; soft gate
   (override with a reason).
7. ~~Project switcher memory~~ **Decided 2026-11-16:** yes, it remembers the last project per user; the URL always
   wins.
