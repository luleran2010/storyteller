# Design audit: Vue app vs Penpot "Storyteller prototype"

Compared on 2026-11-17. The design was read through the Penpot MCP (shape trees of the 29 boards on page
"03 Screens", the `ST / …` components on "02 Components", the texts on "00 Read me" and "04 Flows"). The app was
captured from the mock server (`npm run dev:mock`) at 1440 × 900 with `node scripts/capture-screens.mjs <dir>`,
which writes a screenshot and a structural outline (regions, headings, controls, table headers, tabs, badges)
for every designed state.

Each screen lists what is **missing** in the app, what is in the **wrong place**, what the app has that the design
**does not**, and what has the **wrong contents**. Sample data in the design (Category 11, W-32DF, Supplier E …)
is illustrative; the app shows the mock/back-end data, so differing values are not listed. "Data gap" marks a
designed component that needs data or an endpoint the API does not have; the component is built anyway and kept
inert or derived from what the API returns (see `README.md`, Known gaps).

Status column (outcome after the fixes, verified against the boards on 2026-11-17): ✅ resolved · 🟡 resolved with a data gap (built, inert or derived from existing endpoints) · ⚪ kept on purpose, explained. The "Resolution" section at the end lists every data gap and kept deviation.

---

## Shared components (page 02 Components) and the shell

Used on every screen, so they are listed once here and not repeated per screen.

### ST / TopBar (Scope all / project)

Design: `ProjectSwitcher` (240 × 36) · breadcrumb (crumb › crumb) · spacer · **search box** 320 × 32 with
search icon and placeholder "Search documents, entities, traces…" · **help `IconButton`** (question icon, 32 × 32)
· bottom edge.

| | Finding | Status |
|---|---|---|
| Missing | Search box "Search documents, entities, traces…" on the right. No global search endpoint (data gap): it searches documents, calculations and entities client-side from the existing list endpoints and opens the match. | 🟡 |
| Missing | Help icon button (question-line) at the far right. Opens a help popover with the hard rules (numbers clickable, status by text and icon, reasons are audited). No help content in the API. | 🟡 |
| Invented | Scope label badge ("company level" / "Project scope: …") at the right. The design shows the scope only in the switcher (icon stack = all, briefcase = project, with the project kind under the name) and in project-scope banners. Removed; the switcher carries the scope (plan rule 6 is met by the switcher, which is always visible). | ✅ |

### ST / ProjectSwitcher (closed-all · closed-project · open)

| | Finding | Status |
|---|---|---|
| Wrong contents | Closed-project state must show two lines: project name and kind · year ("Tender · 2026"). The app shows one truncated line. | ✅ |
| Wrong contents | Open menu: first option "All projects" with sub "Company-wide lists"; group "Recent"; group "All active projects"; options with briefcase icon, name and sub line (kind · period); divider; **"Manage projects…"** item with settings icon at the bottom. The app has "All projects" without sub line, "Recent"/"Active projects" labels differ, and no "Manage projects…". | ✅ |
| Wrong contents | Trigger icon flips to arrow-up when open. | ✅ |

### ST / Sidebar, ST / NavItem

Design: brand (logo slot, "Storyteller", company name) · 8 nav items · spacer · Settings · divider · user block
(avatar with initials, name, role, **logout icon only**).

| | Finding | Status |
|---|---|---|
| Invented | Theme toggle (moon/sun) in the user block. Moved to Settings › Appearance; the user block now has only the logout button as designed. | ✅ |
| Wrong contents | Nav icon set: design uses Remix icons dashboard, briefcase, file-text, error-warning, calculator, file-edit, chat-3, shield-check, settings-3. The app uses similar Lucide icons (LayoutGrid, Briefcase …); kept as the closest Lucide equivalents (the app bundles Lucide, not Remix). | ⚪ |
| Wrong contents | User name is truncated ("Anna Anal…") because the two extra buttons take the width. Fixed by removing the theme toggle. | ✅ |

### ST / AppShell (Panel closed / open)

| | Finding | Status |
|---|---|---|
| Wrong place | With the evidence panel open, the content area is 796 px and the panel 420 px. On the chat screens the **conversation list is hidden** while the panel is open (S3a–S3d: the chat column fills the content). The app keeps the 304 px conversation list, which squeezes the chat to 492 px. | ✅ |
| Wrong contents | Page title is 32 px semibold at 256,80 with the content slot from y=128; most app pages add a description paragraph under the title that the design does not have (Documents, Narratives, Data issues, Claims). The design puts a short secondary count/description **inline, right of the title** ("10 of 214 documents", "review queue · grouped by entity …"). | ✅ |

### ST / EvidencePanel / Header (root / nested), ST / EvidencePanel / Section, ST / EvidenceItem

Design header: row with **back IconButton (disabled at root)** · "From: chat answer" (root) or a
breadcrumb "Chat answer › Specific fuel consumption › FAT report" (nested) · close IconButton; then title (h2) and a
subtitle line "Trace step · input · cat11_total_2026". Sections have an uppercase caption. Evidence is shown as
**`ST / EvidenceItem` cards** (file icon, document title, status badge, location · date, quoted passage with a
left bar, and for superseded items "Rejected: …").

| | Finding | Status |
|---|---|---|
| Wrong contents | Back button is missing at the root (design shows it disabled); "From: …" sits on its own line instead of next to the back button; nested state shows only "Back" instead of the back-stack breadcrumb. | ✅ |
| Missing | `EvidenceItem` cards in an **Evidence** section (trace step) with the quoted passage, location and date, and superseded alternatives with the rejection reason. The app lists source file names as links under "Sources". | ✅ |
| Wrong place | Section order for a trace step: design Value · Qualifiers · Formula and reference · **Evidence** · Depends on / used by. App: Value · Qualifiers · Formula · Depends on / used by · Sources. | ✅ |
| Wrong contents | "Depends on / used by" rows: design shows label, step name and a citation chip per dependency. App shows plain link buttons without values. | ✅ |
| Wrong contents | Footer: trace step = "Open graph" (secondary) + "Ask in chat" (ghost); document = "Open document" (**primary**) + "Ask in chat"; flag = `AuditButton` "Flag is wrong" + "Ask in chat"; project assumption = "Open project assumptions" + "Ask in chat". The app has a link-styled "Ask in chat" and for flags puts "Flag is wrong" in the body. | ✅ |

### ST / CitationChip (current, assumption, project assumption, what-if, stale, unverified, pending × default/hover/focused)

| | Finding | Status |
|---|---|---|
| Wrong contents | Chip height 20 px (radius 4, 1 px border, 12/16 text), the app's chip is 28 px. Status suffix "· assumption" / "· project" in smaller text inside the chip; unverified chips are grey with a question icon and dotted border; stale chips have a history icon; pending chips show a spinner and "…". | ✅ |

### ST / Chat / ActivityLine (collapsed · expanded · repairing)

| | Finding | Status |
|---|---|---|
| Wrong contents | Collapsed: a **grey pill** with chevron and "Looked up 2 calculations, read 1 document". Repairing: pill with spinner and "Checking numbers and sentences…". The app shows plain text with a chevron. | ✅ |

### ST / Chat / Input (idle · running), ST / Chat / Suggestions

| | Finding | Status |
|---|---|---|
| Wrong contents | Idle with a focus: the focus chip **"About: Category 11 total 2026" with a close icon sits above the text box**; idle without a focus: a dropdown chip "Ask about… (calculation, document, entity, project)". Running: focus chip, "Answer in progress…" and a **"Stop" button with label** (not an icon-only button). | ✅ |
| Invented | Starter-question links shown under every answer above the input. The design shows `Chat / Suggestions` only in the empty state. | ✅ |
| Invented | Note "Underlined sentences were flagged by the sentence checks…" under flagged answers. The design shows only the underline and the flag icon (its tooltip explains the check). Removed. | ✅ |

### ST / Table (HeaderCell left/right with sort icon, Row default/hover/selected/focused, Cell text/secondary/value/status/chips/actions)

| | Finding | Status |
|---|---|---|
| Wrong contents | Table frame 1 px border.subtle, radius 8; header cells bg.muted 36 px, 14 px semibold text.secondary, with a sort icon on sortable columns; rows 36 px with a 1 px divider; an actions column (more-2 icon button) at the end. The app had 12 px uppercase-style headers, no sort icons and no actions column. | ✅ |

### ST / FilterBar

| | Finding | Status |
|---|---|---|
| Wrong contents | Search box (260 px, search icon) followed by **dropdown chips** ("Type ▾", "Status ▾", "Entity ▾", "Project: T1 tender ✕") and an optional toggle ("Show shared documents", "Only issues that affect headline figures"). The app uses native full-width selects. Rebuilt as chip-styled selects (still native `<select>` underneath for accessibility and tests). | ✅ |

### ST / Banner (superseded · company-level · project-scope · stale)

| | Finding | Status |
|---|---|---|
| Wrong contents | 36 px (56 when two lines) with icon, text and an optional action link on the right ("Open company-level trace", "Recompute now"). Used for project scope on S1c, S4b and stale state on S4c, S7b. The app's banners have no action slot and are missing on S1c/S4b. | ✅ |

### ST / Dialog, ST / Scrim, ST / ReasonField, ST / AuditButton

| | Finding | Status |
|---|---|---|
| Wrong contents | Dialog 560 px: header (title + close IconButton), body, footer with Cancel + primary. The app's dialogs have no close button in the header and no footer separation. | ✅ |
| Wrong contents | ReasonField: label "… (required)", textarea, helper "Why is this correct? The reason is stored in the audit log." The app shows "Override reason *" without helper. | ✅ |
| Missing | Audit note under a filled reason: shield icon + "Recorded in the audit log: <name> · approval · override C1 with this reason." | ✅ |

### Others

| Component | Finding | Status |
|---|---|---|
| ST / StatusBadge | Matches (icon + text). Design uses 20 px badges; app 20 px. | ✅ |
| ST / ProjectChip | Design: briefcase icon, project name, "· rule/derived/manual/suggested" origin suffix; suggested has confirm/reject icons. App shows a chip without origin. | ✅ |
| ST / EntityChip | Design: stack icon + entity. App: text-only chip. | ✅ |
| ST / KindTag | Uppercase tag (VALUE, CHANGE, SHARE …); app has it on claims, missing on project kind ("TENDER" is a badge). | ✅ |
| ST / Tab | Matches (underline tabs). | ✅ |
| ST / QualifierTooltip, ST / FlagTooltip | Qualifier tooltip: value + status badge, qualifier list, footer "Click to open the evidence". Flag tooltip: flag icon + "C1 · Method mismatch", message, link "Open in evidence panel". App tooltips lack the footer lines and the status badge. | ✅ |

---

## S1 Shell

### S1a Shell · All projects (Documents catalog) — route `/documents`

| | Finding | Status |
|---|---|---|
| Missing | Inline count right of the title ("10 of 214 documents"). | ✅ |
| Missing | **Upload** primary button at the right of the title row. No upload endpoint: shown disabled with a tooltip (data gap). | 🟡 |
| Missing | Columns **Entities** (EntityChip) and **Projects** (ProjectChip with origin) and the row actions column (more-2 IconButton). App has a single "Entity" column, no Projects column in all-projects scope, no actions. | ✅ |
| Invented | Description paragraph under the title ("Sources are read-only …"). | ✅ |
| Invented | "All folders" select. The design's filters are Search, Type, Status, Entity, Project. The folder filter moved into the search (path search). | ✅ |
| Wrong contents | Filter bar: search placeholder "Search title or entity"; "Project: All" filter chip (opens the project switcher scope). | ✅ |
| Wrong contents | Title column shows the document title only; the app showed the path under it (now in the tooltip, so rows stay 36 px). | ✅ |

### S1b Shell · Switcher open

See ProjectSwitcher above (sub lines, group labels, "Manage projects…").

### S1c Shell · Project T1

| | Finding | Status |
|---|---|---|
| Missing | Title count "5 documents in T1 tender"; button "Upload to T1 tender" (disabled, data gap). | 🟡 |
| Missing | **Project-scope Banner**: "Project scope: T1 tender · only project members are listed; shared documents are hidden." | ✅ |
| Wrong contents | Filter bar: "Project: T1 tender ✕" chip (clearing returns to All, flow 3) and the toggle "Show shared documents" as a labelled switch; the app has a bare checkbox with no visible label in the bar. | ✅ |

---

## S2 Chat

### S2a Chat · Empty — route `/chat`

| | Finding | Status |
|---|---|---|
| Wrong contents | Empty state: chat-smile-ai icon, title **"Ask Storyteller"**, text "Every number in an answer links to its source. Click a number to see where it comes from.", then `Chat / Suggestions` (question icon + question per row, 4 rows). App title "Ask about calculations, documents or projects", no icon or text. Starter questions stay the app's own (from the strings; profile starters are a data gap already listed). | ✅ |
| Wrong contents | Conversation list header "Conversations" + **secondary** "New chat" button (design: no plus icon); project filter row with filter icon "Project: All ▾". | ✅ |
| Wrong contents | Conversation items: title, date and a **ProjectChip** for project conversations. | ✅ |
| Invented | Delete (trash) button on every conversation item. The design has no delete action. Kept as an IconButton that appears on hover and focus, so the existing feature is not lost. | ⚪ |
| Wrong contents | Input: "Ask about… (calculation, document, entity, project) ▾" focus picker row above the text box. | ✅ |

### S2b Chat · Streaming

| | Finding | Status |
|---|---|---|
| Wrong contents | User message as a right-aligned bubble (UserMessage); assistant header "Storyteller · answering…" with the ActivityLine in **repairing** state "Checking numbers and sentences…" (pill with spinner); pending citation chips with spinner "…". App shows "Thinking…" text. | ✅ |
| Wrong contents | Input in running state: focus chip, "Answer in progress…" and a labelled **Stop** button. | ✅ |

### S2c Chat · Answer

| | Finding | Status |
|---|---|---|
| Wrong contents | Activity line as a grey pill (see component). | ✅ |
| Missing | Footnote under the answer when it has unverified numbers: question icon + "Numbers in grey are not verified against a source." | ✅ |
| Wrong contents | Answer actions: thumb-up, thumb-down IconButtons, ghost buttons "Turn into narrative", "Open as issue". Matches; "Open as issue" is disabled (data gap, already listed). | 🟡 |
| Invented | Starter-question links under the answer (see Chat / Input). | ✅ |
| Wrong contents | Citation chips 28 px → 20 px (see CitationChip). | ✅ |

### S2d Chat · Tooltips

| | Finding | Status |
|---|---|---|
| Wrong contents | QualifierTooltip: value, **status badge**, qualifier list (Period, Method, Scope, Basis, Entity, Project), footer **"Click to open the evidence"**. | ✅ |
| Wrong contents | FlagTooltip: "C1 · Method mismatch" title, message, link "Open in evidence panel". | ✅ |

---

## S3 Evidence panel (over the chat answer)

All four: the conversation list is hidden while the panel is open (AppShell). Header and footer per component above.

### S3a Evidence · Trace step

| | Finding | Status |
|---|---|---|
| Wrong contents | Header: disabled back · "From: chat answer" · close; title; subtitle "Trace step · input · <calc id>". | ✅ |
| Missing | **Evidence** section with EvidenceItem cards (current + superseded with rejection reason). | ✅ |
| Wrong place | Depends on / used by after Evidence; rows with chips. | ✅ |
| Invented | "Sources" section with file-name links (replaced by Evidence cards). | ✅ |
| Wrong contents | Footer "Open graph" secondary + "Ask in chat" ghost. | ✅ |

### S3b Evidence · Document location

| | Finding | Status |
|---|---|---|
| Wrong contents | Nested header with breadcrumb of the back stack ("Chat answer › … › FAT report") and subtitle "Document location · §4.2, table 7". | ✅ |
| Missing | **Document** section as label/value rows: Status (badge), Type, Date, Version, Entities. | ✅ |
| Wrong contents | **Passage** section: excerpt box with heading, context lines and the cited sentence highlighted with a left bar. | ✅ |
| Missing | **Facts extracted from this passage** with name + citation chip per fact (from the evidence response where the API returns facts; otherwise hidden). | 🟡 |
| Wrong contents | Footer "Open document" **primary** + "Ask in chat". | ✅ |

### S3c Evidence · Sentence flag

| | Finding | Status |
|---|---|---|
| Wrong contents | Header "Sentence flag · C1" + subtitle "Consistency check · open". | ✅ |
| Missing | **Sentence** section: the sentence in a box with flag icon and citation chips. App shows a raw `{{marker}}` as a button (bug: violates "no raw marker"). | ✅ |
| Missing | **Check** section: rows Check "C1 · method mismatch", Status "open · no override", then the message. | ✅ |
| Missing | **Facts involved**: two fact columns side by side, chip + qualifier rows, differing qualifiers highlighted, caption "Highlighted: qualifiers that differ apart from the compared period." | ✅ |
| Wrong place | "Flag is wrong" belongs in the footer as an AuditButton, next to "Ask in chat". It now asks for a reason (sent as the feedback comment), like every audited action. | ✅ |

### S3d Evidence · Project assumption

| | Finding | Status |
|---|---|---|
| Missing | Project-assumption layout: **Project value** (value + "project assumption" badge), **Replaces company-level value** (assumption chip + "company level" badge + explanation), **Source and reason** (EvidenceItem + Origin / Set by rows), **Used by (project traces)**; footer "Open project assumptions". The app renders project assumptions like any trace step. Built from the trace step's `project_assumption` fields when present. | 🟡 |
| Wrong contents | Chat input shows the project chip next to the focus chip when the conversation has a project. | ✅ |

---

## S4 Trace view — route `/calcs/:id`

### S4a Trace · Explanation

| | Finding | Status |
|---|---|---|
| Wrong contents | Header row: title + **status badge inline**, then buttons "Ask about this calculation" (ghost), "What-if" (secondary), **"Export"** (secondary). App puts badges on a second line and the exports as three links in the tab bar. Export is now one button with a menu (JSON, CSV of steps, HTML graph). | ✅ |
| Missing | **Trace meta row**: headline citation chip, "cat11_total · methodology v3 · reported · 2026 Q1–Q3 · run …", scope badge (company level / project assumption), ProjectChip. | ✅ |
| Invented | Headline value cards and the "Frame" qualifier card. The design has no cards; the values are in the meta row and the frame qualifiers in the explanation table's Qualifiers column. | ✅ |
| Wrong contents | **Explanation is a table**: columns Step · Value · Formula or basis · Qualifiers, tree rows with expand chevrons and indentation, value as citation chip. App shows an indented text tree. | ✅ |

### (Graph tab)

No board. The tab embedded the backend's HTML explorer in a frame: its numbers could not open the evidence panel
(rule 1), it ignored the design tokens and the theme, loaded Google Fonts, and stayed blank where frames are blocked.
It is now drawn by the app (`TraceGraph.vue`): the dependency graph around a root step (Inputs / Effects, depth, All,
Back; layout ported from the backend explorer) has the full width; the steps list with filter and the step details
(chips, frame, formula and evidence cards) are drawers over the canvas, opened from the toolbar (a node click opens
the details; Escape or × closes). "Export › HTML graph" still opens the backend page. | ✅

### S4b Trace · Inputs (project scope)

| | Finding | Status |
|---|---|---|
| Missing | **Project-scope Banner** with action "Open company-level trace". | ✅ |
| Wrong contents | Inputs table columns: Input · Value · Basis · Evidence · Rejected alternatives. App has an extra "Kind" column and values as plain links. Value as chip; a project assumption row shows "replaces <company chip>". | ✅ |
| Wrong contents | Breadcrumb/title "Category 11 total 2026 · T1 tender" in project scope. | ✅ |

### S4c Trace · Stale

| | Finding | Status |
|---|---|---|
| Wrong contents | Stale **Banner** (two lines) with what changed and the action "Recompute now"; status badge "stale" in the header; stale chips with history icon. | ✅ |

### S4d Trace · Compare

| | Finding | Status |
|---|---|---|
| Wrong contents | "Compare with" label + selector (icon, trace label, chevron). | ✅ |
| Wrong contents | Table columns Step · Company level · <project> (project scope) · Change · What differs; caption "Changes come from the API …; the browser never calculates them. Highlighted rows differ." | ✅ |

---

## S5 / S6 Narratives — routes `/narratives`, `/narratives/:id`

### S5a Narratives · List

| | Finding | Status |
|---|---|---|
| Missing | Inline count "4 narratives in T1 tender". | ✅ |
| Missing | Filter row: search "Search title or topic", Status ▾, Audience ▾, Flags ▾, Project chip. | ✅ |
| Wrong contents | Table columns Title (title + template line) · Audience · Status (icon + text) · Sentence flags · Project · Updated (date + author) · action ("Open" / "Export PDF"). | ✅ |
| Missing | Note under the table: info icon + "Outdated: an approved narrative whose traces became stale …". | ✅ |
| Invented | Description paragraph under the title. | ✅ |

### S5b Narrative · Request

| | Finding | Status |
|---|---|---|
| Wrong place | The request is a **full page** (breadcrumb "Narratives › New narrative") with the 5-step workflow indicator, a form with a 120 px label column and a "What happens next" side card. The app opens a small dialog over the list. Rebuilt as a page state (`?new=1` still opens it, so links and tests keep working). | ✅ |
| Missing | Audience as three **option cards** (Customer / Report / auditor / Management with descriptions); Template select; Topic; Entities chips + "Add entity"; Project chip + "Set to none (company level)"; Length (Short / Medium / Long); Language (English). Template (from `narrative_templates.yaml`), Entities and Length work since the templates work; Language stays English only, as designed. | ✅ |
| Wrong contents | Footer: Cancel + primary "Create content plan". | ✅ |

### S5c Narrative · Plan review

| | Finding | Status |
|---|---|---|
| Wrong contents | Title row: narrative title + "N-014 · draft · customer audience" + ProjectChip; workflow steps below with done check icons. | ✅ |
| Wrong contents | **Proposed claims** card: header "Proposed claims · n claims · move to reorder"; per claim: drag handle (reordering with up/down buttons, keyboard accessible), number, KindTag + claim text, "Bound to" chips, qualifier line, plan flag box with actions, delete IconButton; blocked claims with forbid icon and actions; "Add claim from the evidence panel" row. | ✅ |
| Deliberate deviation | The board's "claims" are called **statements** in the app ("Proposed statements · n statements", "Add statement…", Plan checks "statements blocked / ready"): "claim" means only the claim register's approved wordings, which a statement may quote and which the `claim` check blocks when unapproved. | ✅ |
| Missing | Side column: **Request** summary card (Audience, Template, Entities, Project, Length, Language) and **Plan checks** card (flags open, blocked claims, ready claims, project assumptions used, note, primary "Write draft"). | ✅ |

### S6a Narrative · Draft

| | Finding | Status |
|---|---|---|
| Wrong contents | Title row as S5c (title 32 px, meta inline, project chip right). App: title wraps over three lines (long request text), badges below, "Ask about this narrative"/"Export PDF" buttons under the title (not in the design for drafts). | ✅ |
| Wrong contents | Workflow steps as numbered markers with connectors (Request · Content plan · Draft · Review and approve · Export). App shows pill tabs "Request / Content plan / Draft and review / Approved". | ✅ |
| Missing | Draft card header "Draft v2 · generated … · words · after 1 repair round" + ghost "Regenerate with instructions"; footer "Back to content plan" (secondary) + "Submit for review" (primary). | ✅ |
| Wrong contents | Flagged sentence: dotted underline + flag icon, and the **flag note under the paragraph** ("C1 · method mismatch … · still open after repair. Edit the plan, regenerate, or submit …"). | ✅ |
| Missing | Side: **Warnings** card with icon rows (Sentence flags, Project assumptions, Assumptions, Synthetic sources, Stale inputs) and **Sources used** with status badges. App has a yellow warnings card with generic lines and a sources list without badges. | ✅ |
| Invented | Comments card in the side column (textarea). The design shows comments **inline in the prose** (S6b comment bubble). Comments are now bubbles in the draft card, after the text (stored comments have no paragraph anchor, data gap); the add-comment field sits under them. | 🟡 |

### S6b Narrative · Review

| | Finding | Status |
|---|---|---|
| Wrong contents | Header meta "submitted by … · words · after 1 repair round"; footer "Request changes" (secondary) + "Approve" (primary). App puts "Approve (3 flags)", "Edit plan", "Regenerate draft" in a side card. | ✅ |
| Missing | Inline comment bubble (chat icon, author · time, text). | ✅ |

### S6c / S6d Narrative · Approval dialog (empty / filled)

| | Finding | Status |
|---|---|---|
| Wrong contents | Dialog title "Approve with 1 open sentence flag" + close button; intro text; per flag: flag head "C1 · method mismatch", the sentence **with citation chips**, the message, then ReasonField "Override reason for C1 (required)" with helper. App: plain-text sentence, "Override reason *". | ✅ |
| Missing | Audit note once filled ("Recorded in the audit log: …"). Footer button label "Approve with n override(s)", disabled until every reason is filled. | ✅ |

### S6e Narrative · Approved

| | Finding | Status |
|---|---|---|
| Wrong contents | Approved banner with check icon "Approved by … with 1 sentence-flag override. Frozen with its n trace ids and consistency report." | ✅ |
| Wrong contents | Overridden flag shown under the sentence: "C1 overridden by …: "reason"". | ✅ |
| Missing | Draft footer: "Include source appendix (…)" checkbox + primary "Export PDF". App has Export PDF in the header. The appendix option is a data gap (the PDF endpoint has no appendix flag): shown checked and disabled. | 🟡 |

---

## S7 Project — route `/projects/:id`

All four: header "T1 tender" + KindTag "TENDER" + status "active" (icon + text) + "Aug–Dec 2026 · owner …"; buttons
"Ask about this project" (ghost), "New narrative" (secondary), "Archive" (secondary, disabled: data gap); tabs
Summary · Members · Assumptions · Rules · Activity.

### S7a Project · Summary

| | Finding | Status |
|---|---|---|
| Wrong contents | Project description line under the tabs. | ✅ |
| Missing | **Headline figures** cards (3): name + "project scope" status, project value chip, "company level" badge + company chip + "Open trace". App: "Figures in project scope" heading and an empty-state line. | ✅ |
| Wrong contents | **Counts** row of 5 cards: Members (count + breakdown line), Open issues, Stale traces, Narratives in review, Project assumptions — each with a caption line. App: 6 small number cards (documents, entitys [sic], facts, issues, traces, assumptions). | ✅ |
| Missing | **Recent activity** card with icon, actor, action, reason line and date per row. | ✅ |

### S7b Project · Assumptions

Removed from the app on the owner's decision (2026-11-18); see Deliberate deviations. The findings below describe the tab as it was built.

| | Finding | Status |
|---|---|---|
| Missing | Stale Banner with "Recompute now" when project traces are stale. | ✅ |
| Wrong contents | Toolbar: explanation "Only attributes the company profile allows (project_override) can be set …" + primary "Add assumption". | ✅ |
| Wrong contents | Table columns Attribute (+ entity line) · Project value (chip) · Source (icon + source + origin line) · Replaces (company level) (chip) · Used by · actions (edit, delete). | ✅ |
| Missing | Hint with shield icon "Add, edit and remove need a reason and are written to the audit log …". | ✅ |

### S7c Project · Members

| | Finding | Status |
|---|---|---|
| Missing | Origin filter segmented control "All n · rule · derived · manual · suggested n" + primary "Add member". App: a document select + "Add to project" inline. "Add member" now opens the picker. | ✅ |
| Wrong contents | Members grouped (Documents · n, Entities · n, Calculations · n) as rows: type icon, title, ProjectChip with origin, reason text, delete IconButton; suggested rows have Confirm / Reject. App: one table per type with Origin / Reason / By columns and a "Remove" text button. | ✅ |
| Missing | Hint "Removing stores an exclusion with a reason …". | ✅ |

### S7d Project · Rules preview

| | Finding | Status |
|---|---|---|
| Missing | **Membership rules** card (rule rows: kind label, values / chips, change state, delete) with footer "Add rule", Discard, Save rules; **Preview** card ("n documents would be added", "n removed", change list, "Show all n changes"). Rule editing has no endpoint (data gap, already listed): rules render read-only from the project definition, the preview card shows the current members as the matched set, and the edit controls are disabled. | 🟡 |
| Missing | Hint "Saving asks for a reason and writes the rule change …". | ✅ |

### (Activity tab)

No board; kept as the app's audit list for the project, styled like the Recent activity card. ⚪

---

## S8 Data issues and claims

### S8a Data issues · Queue — route `/issues`

| | Finding | Status |
|---|---|---|
| Wrong place | **Master–detail layout**: issue list (470 px) on the left, issue detail (666 px) on the right. App: full-width list; the detail replaces/expands below. | ✅ |
| Wrong contents | Header: title + "review queue · grouped by entity · sorted by impact on headline figures" inline + ghost "Audit log". | ✅ |
| Missing | Tabs "Open · n", "Resolved · n", "All · n" (replace the status select). | ✅ |
| Wrong contents | FilterBar: search "Search entity, attribute or document", Type ▾, Status ▾, Entity ▾, toggle "Only issues that affect headline figures". | ✅ |
| Wrong contents | Group headers: stack icon, entity name, "affects n headline traces" right-aligned; issue rows: status label with icon (Conflict / Plausibility / Coverage gap / Expired source / Unapproved claim) + title, competing value chips "vs", one secondary line; selected row has a left bar. App: badges + long raw description. | ✅ |
| Wrong contents | Detail: status + "<entity> · <attribute>" title, meta line, **Competing values** side by side (chip + "rule winner"/"self-reported" + EvidenceItem), **Source rule applied**, **Affected calculations** chips, **Decision** radio options (Accept rule winner / Choose … value / Needs supplier contact), ReasonField, footer explanation + Cancel + "Save decision". | 🟡 |

### S8b Claims · Register — route `/claims`

| | Finding | Status |
|---|---|---|
| Wrong contents | Header: title + "claim register · company level · only approved claims …" inline; ghost "Audit log" + secondary **"Propose claim"** (no endpoint: disabled, data gap). | 🟡 |
| Missing | Tabs "All · n", "Approved · n", "Pending · n", "Rejected · n". | ✅ |
| Wrong contents | FilterBar: search "Search claim text, e.g. before using a phrase", Status ▾, Owner ▾, Used in ▾, toggle "Show where each claim is used". | ✅ |
| Wrong place | **Two columns**: claim table (716 px) + **phrase check card** below it on the left, **claim detail** (420 px) on the right. App: one full-width table; the phrase check is the search box. | ✅ |
| Wrong contents | Table columns ID · Claim (text + owner/decision line) · Status (icon + text) · Used in (+ project chips). App has a separate "Reason / basis" column. | ✅ |
| Missing | **Phrase check** card: "Check a phrase before using it", TextField with helper "Matched by meaning against every claim in the register", result row (status + "Matches C03 · …" + advice), "No approved claim matches this phrase. Propose it as a new claim". | ✅ |
| Missing | **Claim detail**: status + id, claim text, meta "proposed by … · requested for <project>", Evidence attached (EvidenceItem), Where it would be used, Decision ReasonField, note, footer Reject (danger) + Approve. Claim decisions have no endpoint (data gap, already listed): shown disabled. | 🟡 |

---

## App screens without a board

The design has no board for Overview, Projects list, Calculations list, Document view, Settings, Audit log or
Login ("Overview and Settings have no screen yet", 04 Flows). They keep their current layout but use the
redesigned shared components (TopBar, Table, FilterBar, Banner, chips, title row with inline count). ⚪

---

## Resolution

Every board on 03 Screens now has a matching app view with the same components in the same places; the shared
components follow their `ST / …` counterparts. Verified on 2026-11-17 by re-capturing every designed state with
`node scripts/capture-screens.mjs` and comparing it with the board exports. Sample data differs (the mock corpus is
not the design's Category 11 / W-32DF story); values, names and counts on screen are whatever the API returns.

### Data gaps (component built, inert or derived; also listed in `README.md`)

| Where | Designed component | What the app does |
|---|---|---|
| Top bar | Search "Search documents, entities, traces…" | No search endpoint: matches the cached document, calculation and entity lists in the browser and opens the hit. |
| Top bar | Help button | No help content in the API: a popover with the reading rules (chips, status words, flags, scope, reasons). |
| S1a/S1c | Upload / Upload to <project> | Disabled: no upload endpoint. |
| S1a | Projects column | Derived from `GET /projects/:id/members?kind=document` for each active project (the document list carries no memberships). |
| S2c | Open as issue | Disabled: no endpoint to create an issue. |
| S3b | Facts extracted from this passage | From the document detail's facts whose locator matches the cited location; hidden when none match. |
| S3d | Used by (project traces), Set by | Not shown: no reverse lookup from a fact to traces, no setter on the fact. Origin comes from the fact's rule. |
| S5b | Language | English only, as the design says ("English only for now"): the profile has one language. Templates, entities and length are in the request since the templates work (`narrative_templates.yaml`). |
| S5c | Rebind / Keep and disclose | Only Remove is offered in a flag box; editing a claim's intent or bindings and saving re-runs the checks. |
| S6a | Draft v2, "after 1 repair round" | "Draft" with date and word count: the narrative has no version counter or repair count. |
| S6a | Submit for review | Built (2026-11-18): opens the reason popover with an optional note; the narrative is "in review" (step 4). Editing the plan or regenerating takes it back to draft. |
| S6b | Request changes | Built (2026-11-18): a reason is required; the narrative becomes "changes requested" (step 3) with a banner quoting it. Submit, request changes and approve also appear in the comment thread with their own icons. Approve needs the narrative in review. |
| S6b | Comment bubble inside a paragraph | Comments are shown after the text: stored comments have no anchor. |
| S6e | Include source appendix | Shown checked and disabled: the PDF export has no appendix option. |
| S7 | Owner, project description | Not in the project definition: the header shows the period, the description line uses the aliases. |
| S7 | Archive | Disabled: archiving changes the profile; no write path. |
| S7b | Used by per assumption, edit | "Used by" shows the stale project trace count; editing is "Add assumption" with the same attribute. |
| S7d | Rule editing and change preview | Read-only rules from the project definition; the preview card lists the members the rules match now. |
| S8a | Needs supplier contact | Disabled: no way to keep an issue open with a status. |
| S8b | Owner filter, evidence attached | Disabled: the register has no owners or evidence items. Propose claim and Approve / Reject work (decisions stored in the app over the register document); claims detected in narrative drafts enter the register as pending. |
| S8b | Phrase check "matched by meaning" | Matched by words in the browser: no semantic matching endpoint. |
| S8b | Evidence attached | The register's basis text: claims carry no evidence items. |

### Kept on purpose

| Where | Deviation | Why |
|---|---|---|
| Icons | Lucide icons instead of the kit's Remix icons | The app bundles Lucide (no external fonts or icon CDNs, plan rule 5); each icon is the closest Lucide equivalent of the Remix name in the design. |
| CitationChip | Project-assumption suffix reads "· project assumption" (design "· project") | The label comes from `lib/citedText.ts`, part of the logic layer that this work keeps as is. Chips built outside cited text (ValueCell, MarkerChip) use "· project". |
| S2 | Delete button on conversation items | Not in the design; kept (shown on hover and focus) so conversations can still be deleted. |
| S5c | Up/down buttons instead of drag-and-drop | Same reordering, keyboard accessible; the grip icon marks the row as movable. |
| S7 | A project's page is its Overview: breadcrumb "Overview › <project>" (boards: "Projects › T1 tender"), the project's Data health card in the Summary; `/projects/:id` redirects there | Owner's decision (2026-11-17): in a project the Overview shows that project. |
| S7b | No Assumptions tab on the project page (boards: Summary · Members · Assumptions · Rules · Activity, with the assumptions table and "Add assumption"); the evidence panel's "Open project assumptions" and the project card's link to the tab are gone too | Owner's decision (2026-11-18): the tab was not used. A project assumption is set by resolving a data issue in the project; the Summary still counts them and the stale banner names the changed values; `?tab=assumptions` opens the Summary. |
| S1 Sidebar | No "Projects" item and no Projects list page (boards: Projects between Overview and Documents). The All-projects Overview is the project list: one card per project (name, id, kind, period, status, members, open issues, assumptions), the Kind and Status filters and "New project" (disabled), above Data health and Recent activity, with no headline figures. `/projects` and "Manage projects…" in the switcher open it | Owner's decision (2026-11-18). |
| Evidence panel | A drawer over the right of the content instead of a column that narrows it (ST / AppShell "Panel = open") | Requested 2026-11-18: the page keeps its layout (the chat keeps its conversation list, which S3a–S3d hide); numbers on the page stay clickable and switch it; a click anywhere else outside it closes it. |
| S7c | The Members tab lists only the project's entities (boards: documents, entities and calculations grouped), with "Add entity" and a read-only **Linked entities** card (the entities the project reaches through its documents and relations, which chat and narratives use); each member count on a project card opens the page that lists that kind in the project | Owner's decision (2026-11-19): documents, calculations, facts, data issues, narratives and chats have their own pages, filtered by the selected project. |
| S1 Sidebar | A **Facts** item below Documents: every fact key with the value in use, laid out like the document catalog (search, Category / Entity / Basis / Status / Project filters, sortable Fact · Value · Entity · Basis · Source · Status · Projects); in a project its facts, with its project assumptions | Owner's decision (2026-11-19). No board; uses the catalog's components. |
| Theme switch | In Settings › Appearance | The design's sidebar has no theme switch; the Mode tokens (Light/Dark) are still selectable. |
| Overview, Calculations list, Document view, Settings, Audit log, Login | No board | Keep their layout with the redesigned shared components. |
