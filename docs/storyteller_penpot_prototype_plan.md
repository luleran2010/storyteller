# Storyteller: Penpot prototype plan (phase F0a)

Version 1, 2026-11-16. A step-by-step build list for the Penpot prototype described in
`storyteller_frontend_plan.md` (**FP**), section 8, phase F0a, and section 7 (Prototype design). It is based on what
the connected **Labyrinth UI - FREE Penpot Design Kit v1.0** library actually contains.

**F0a acceptance (FP 8):** layout and top bar with project switcher, chat with citation chips and a flagged
sentence, evidence panel, trace view, narrative plan review and approval dialog, project page; light and dark; design
tokens exported as JSON for F0. The prototype is reviewed by the Demola team.

---

## 0. What the kit gives you, and what is missing

**Available in the library (use as instances, detach only when needed):**

| Kit group | Use in Storyteller |
|---|---|
| Colours (49): `primary/*`, `grey/*`, `success/*`, `warning/*`, `error/*`, `purple/*` | Raw palette for the tokens (step 1) |
| Typographies (44): Source Sans Pro, `Text xs`-`Text 2xl`, `Display xs`-`Display 2xl` | Type scale (use a small subset, step 1) |
| Icons (1,130, Remix icon names such as `chat-3-line`) | Navigation, status icons, actions |
| Badges: `Status badge` (success / warning / error / processing / default, 3 styles) | Base for `StatusBadge` |
| Chips: `Chip clickable`, `Chip color Info/success/warning/error`, `Chip Filter`, `Chip Deletable`, `Chip avatar` | Base for citation chips, `ProjectChip`, `EntityChip`, filters |
| Tabs: primary and secondary, text / icon / icon + text | Trace view tabs, project page tabs |
| Buttons: Filled, Outlined, Text, Link, Elevated, Icon button, Segmented | All actions |
| Text fields: standard / outlined, dropdown, error, disabled | Forms, reason fields, chat input |
| Search: bar, modal with quick results | Claim search, focus selector ("Ask about…") |
| Tooltips: plain and rich | Qualifier tooltip, flag tooltip, membership reason |
| Lists: `List Item`, `-2 Density`, `-4 Density`, `Title + Content` | Sidebar items, conversation list, dropdown options |
| Snackbars | Toasts (RFC 7807 errors, "recompute started") |
| Breadcrumb | Evidence panel back-stack |
| Tree | Trace explanation path (headline → inputs) |
| Steps (`Steps with Icons`) | Narrative workflow (request → plan → draft → approve → export), ingestion progress |
| Progress bars, loading indicators | `JobProgress`, streaming state |
| Cards (stacked / horizontal, outlined / elevated) | Headline figure cards, dialog body |
| Header & Footer (`Header with Icon buttons & Search`) | Starting point for the top bar |
| Checkboxes, radio buttons, switches | Filters, "show shared documents" toggle |

**Not in the kit (you build these, step 2):**

- **Design tokens.** The file has no token sets. The colours are plain library colours.
- **Dark palette.** The kit is light only. The dark theme has to be designed (step 1.3).
- **Data table** (header cell, row, cell types). Most Storyteller screens are tables.
- **Dialog / modal** with a scrim (needed for the approval gate and `AuditButton`).
- **Side navigation** and an **app shell** (sidebar + top bar + content + right panel).
- **Side panel** (the evidence panel).
- **Chat parts:** message, streaming state, tool activity line, chat input with focus chip.
- **Inline banner** (superseded document, company-level label, project scope).
- **Dotted underline** for sentence flags (Penpot text decoration is solid only; use a dotted stroke line under
  the text).

**Two checks to do before you start** (FP 7 asks for them):

1. **Licence.** Read the kit's licence on its Penpot Hub page and note it in the file (page `00 Read me`). The
   library contains `PRO version notation` components, so make sure only free components are used.
2. **Font.** Source Sans Pro is under the SIL Open Font License, so it can be bundled with the on-premise app
   (FP hard rule 5). Use the bundled file in F0, not Google Fonts.

**Contrast warning (WCAG 2.1 AA, FP 7).** Some of the kit's "text" colours do not reach 4.5:1 on white. Approximate
values:

| Kit colour | On white | Use instead for text |
|---|---|---|
| `warning/warning.text` `#e2a800` | ~2:1 ✗ | a darker amber, for example `#8a6400` (~5.4:1) |
| `success/success.text` `#1a9956` | ~3.7:1 ✗ | `success/success.button.hover` `#006c35` (~5.9:1 on the success tint; `#0b8245` reaches only 4.4:1 there) |
| `primary/link.default` `#367ebc` | ~4.3:1 ✗ | `primary/action.primary` `#034c8c` |
| `error/error.text` `#d42e47` | ~4.9:1 ✓ | keep it |

Check each pair again with a contrast checker after you set the tokens.

---

## 1. File setup and foundations (about 0.25 day)

**Status 2026-11-16: done** (pages, token sets `core` / `dimension` / `type` / `light` / `dark`, theme group `Mode`,
Foundations page with status legend, Read me page). File renamed to "Storyteller prototype"; licence: the free
version of the kit allows commercial use (confirmed by the owner).

### 1.1 File and pages

The open file is called **Website** and has one page (`Page 1`). Rename it to **Storyteller prototype** and create
these pages:

| Page | Content |
|---|---|
| `00 Read me` | Purpose, link to FP, kit licence, legend of statuses, change log |
| `01 Foundations` | Colour, type, spacing and radius specimens, status legend |
| `02 Components` | Storyteller components (step 2) |
| `03 Screens` | The screens (steps 3-9), one row of boards per screen, states left to right |
| `04 Flows` | Optional: copies arranged for the clickable review flows (step 10) |

Board size for screens: **1440 × 900** (desktop). The app is dense and document-like, so no mobile boards in F0a.

### 1.2 Token sets (light)

Create the tokens in Penpot's Tokens panel, so they export as JSON (step 11). Use names that map directly to CSS
variables.

- **Set `core`** (raw values): copy the 49 kit colours under the same names (`color.primary.action-primary` =
  `#034c8c`, …), plus the added colours from the contrast table and the dark greys from 1.3.
- **Set `dimension`:** `space.1` 4, `space.2` 8, `space.3` 12, `space.4` 16, `space.6` 24, `space.8` 32;
  `radius.sm` 4, `radius.md` 8, `radius.full` 999; `border.width` 1.
- **Set `type`:** font family Source Sans Pro (token value `sourcesanspro`, Penpot's built-in font id; the name
  "Source Sans Pro" does not resolve); sizes 12 / 14 / 16 / 18 / 24; weights 300 / 400 / 700. Keep only
  these typographies in use: `Text xs Regular` (table meta, qualifiers), `Text sm Regular` (body, table cells),
  `Text sm Semibold` (labels, column headers), `Text md Semibold` (section titles), `Display xs Semibold` (page
  title), `Text 2xl Semibold` (headline values). Note in `01 Foundations` that numbers use tabular figures in code.
- **Set `light`** (semantic, references into `core`):

| Token | Light value |
|---|---|
| `bg.app` | `grey/background.secondary` `#f5f5f5` |
| `bg.surface` | `grey/white.background.primary` `#ffffff` |
| `bg.subtle` | `primary/action.subtle` `#e6f0f9` |
| `border.default` / `border.subtle` | `#cccccc` / `#e0e0e0` |
| `text.primary` / `text.secondary` / `text.disabled` | `#1a1a1a` / `#4d4d4d` / `#808080` |
| `action.primary` / `action.primary-hover` | `#034c8c` / `#023f73` |
| `focus.ring` | `#012544` |
| `status.<name>.bg` / `.border` / `.fg` | see the status table in 1.4 |

### 1.3 Dark palette (to design)

Create a **set `dark`** with the same semantic names. Starting proposal, to be tuned by eye:

| Token | Dark value |
|---|---|
| `bg.app` | `#1a1a1a` (`grey/surface.deepest`) |
| `bg.surface` | `#242424` (new core colour; `#333333` is too big a step) |
| `bg.subtle` | `#333333` |
| `border.default` / `border.subtle` | `#4d4d4d` / `#333333` |
| `text.primary` / `text.secondary` | `#f5f5f5` / `#b3b3b3` |
| `action.primary` | `primary/action.secondary` `#7aaed8` (text on it: `#00172d`) |
| status colours | use the kit's `*.border` / `*.border.subtle` tones as foreground, and a dark tint (new core colours) as background |

Create a **theme group `Mode`** with two themes: **Light** (`core`, `dimension`, `type`, `light`) and **Dark**
(`core`, `dimension`, `type`, `dark`). Bind every component and screen to semantic tokens only, never to `core`
values directly. Then switching the theme shows the dark version.

### 1.4 Status legend (FP 4.3 `StatusBadge`, FP hard rule 2)

Status is never shown by colour alone: every status is **badge + icon + text**. Put this legend on
`01 Foundations`:

| Status | Colour family | Icon (kit name) |
|---|---|---|
| current | success | `checkbox-circle-line` |
| superseded | grey | `archive-line` |
| expired | grey | `hourglass-line` |
| stale | warning | `history-line` |
| conflict | error | `error-warning-line` |
| what-if | purple | `loop-right-line` |
| project assumption | primary (subtle) | `briefcase-line` |
| company level | grey outline | `building-2-line` |
| synthetic | grey, dotted border | `draft-line` |
| unverified (citation) | grey, greyed text | `question-line` |
| sentence flag | warning, dotted underline | `flag-line` |

---

## 2. Storyteller components (about 0.5 day)

**Status 2026-11-16: done.** 37 components with 130 variants on page `02 Components`. Differences from the list below:

- **Built from token-bound shapes, not on kit instances.** The kit components use fixed hex colours and would not
  follow the `Mode` theme. The `ST /` components use kit icons (swappable) and are otherwise drawn with tokens.
- **Added basics:** `ST / Button` (primary / secondary / ghost / danger × default / hover / focused / disabled),
  `ST / IconButton`, `ST / Tab`, `ST / TextField`, `ST / Scrim`; `ST / Table / Cell` also has a `secondary` type.
- **Dotted instead of dashed** for small borders (synthetic badge, assumption and unverified chips, untraced badge,
  suggested project chip): Penpot's dash pattern is too long for badge-sized shapes.
- **New tokens:** `overlay.scrim`, `action.danger`, `action.danger-hover` (light and dark).
- Chat prose is a wrapping row of word texts and chip instances, because Penpot cannot place components inside a
  text run. In screens, copy `ST / Chat / AssistantMessage` and edit its words and chips.

Build on page `02 Components`, all named with the prefix `ST /` so they are easy to find next to the kit. Use
**variants** for states. Build them on kit instances where a base exists.

### 2.1 Status and evidence

1. **`ST / StatusBadge`**. Base: `Badges / Status badge`. Variant `status` = the 10 statuses of 1.4 (all except
   sentence flag). Icon + text, sized for table rows (height 20).
2. **`ST / CitationChip`**. Base: `Chips / Chip clickable`. Variants:
   - `status`: current, assumption, project assumption, what-if, stale, unverified, pending (placeholder while the
     `facts` event has not arrived);
   - `state`: default, hover, focused.
   What-if and project assumption also carry an inline text label (for example `2.10 t · project`), not colour
   alone (FP 4.2). Unverified is greyed out with the `question-line` icon.
3. **`ST / FlaggedSentence`**. A text with a dotted line (stroke style dotted, warning colour) under it and a
   `flag-line` icon at the end. Variants: `open`, `overridden` (muted icon).
4. **`ST / QualifierList`**. Key/value rows: period, method, scope, basis, entity, project. Two sizes: `tooltip`
   and `panel`.
5. **`ST / QualifierTooltip`**. Base: `Tooltips / Rich Tooltip Elevated`, containing a `QualifierList` (tooltip
   size).
6. **`ST / FlagTooltip`**. Rich tooltip with the check id (C1-C6), the message and "Open in evidence panel".
7. **`ST / ValueCell`**. Right-aligned number + unit, as a citation chip or as plain greyed text with an
   "untraced" badge (FP hard rule 1).

### 2.2 Chips and small parts

8. **`ST / ProjectChip`**. Base: `Chips / Chip outlined`. Variant `origin`: rule, derived, manual, suggested
   (suggested is dashed with Confirm / Reject). Tooltip shows origin and reason.
9. **`ST / EntityChip`**. Canonical id, alias tooltip.
10. **`ST / Banner`** (new). Inline, full width. Variants: `superseded` ("Superseded by …, open current"),
    `company-level`, `project-scope`, `stale` ("3 inputs changed, recompute now").

### 2.3 Tables (new, the kit has none)

11. **`ST / Table / HeaderCell`**: label, sort icon, variant `align` left/right.
12. **`ST / Table / Cell`**: variants `text`, `value` (uses `ValueCell`), `status` (uses `StatusBadge`), `chips`
    (project / entity chips), `actions` (icon buttons).
13. **`ST / Table / Row`**: variants `default`, `hover`, `selected`; row height 36 (dense).
14. **`ST / FilterBar`**: kit `Chips / Chip Filter` + `Search / Search bar` + a project filter that shows the
    switcher's value.

### 2.4 Shell and navigation (new)

15. **`ST / NavItem`**. Base: `Lists / List Item -2 Density` + icon. Variants: default, hover, active. Items and
    icons:
    Overview `dashboard-line`, Projects `briefcase-line`, Documents `file-text-line`, Data issues
    `error-warning-line`, Calculations `calculator-line`, Narratives `file-edit-line`, Chat `chat-3-line`, Claims
    `shield-check-line`, Settings `settings-3-line`.
16. **`ST / Sidebar`**: logo slot (company profile branding, neutral placeholder), the nav items, user and role at
    the bottom (`Avatars / Avatar Label sm`, `logout-box-line`). Width 224.
17. **`ST / ProjectSwitcher`**. Variants:
    - `closed-all`: "All projects";
    - `closed-project`: "T1 tender" with a project-kind label;
    - `open`: dropdown with "All projects", "Recent" (2-3 items), "All active projects", and "Manage projects…".
    Base: `Text fields / Text Field Dropdown` + `Lists / List Item` for the options.
18. **`ST / TopBar`**. Adapted from `Header & Footer / Header with Icon buttons & Search`: the switcher on the
    left, page title / breadcrumb, global search, user menu. Height 56. Variant `scope`: all / project (with
    project, the bar shows the project name and kind clearly, FP hard rule 6).
19. **`ST / AppShell`**. Board 1440 × 900: top bar, sidebar, content area, and an optional right slot for the
    evidence panel (width 420). Use flex layout so screens just fill the content slot.

### 2.5 Panels and dialogs (new)

20. **`ST / EvidencePanel / Header`**: back button (`arrow-left-line`), breadcrumb of the back-stack (kit
    `Breadcrumb`), close (`close-line`).
21. **`ST / EvidencePanel / Section`**: title + content slot; used for "Qualifiers", "Formula", "Evidence",
    "Alternatives", "Depends on / Used by".
22. **`ST / EvidenceItem`**: source document, locator, status badge, date, quoted passage.
23. **`ST / Dialog`**: scrim (black, 40 %) + `Cards / Stacked card Elevated` as body, title, content slot, footer
    with buttons. Width 560.
24. **`ST / ReasonField`**: kit outlined text field (multi-line), label "Reason (required)", error state
    "A reason is required". Used by every `AuditButton` action (FP hard rule 3).
25. **`ST / AuditButton`**: a button that opens a small dialog with a `ReasonField`; show both the button and the
    open dialog as variants.

### 2.6 Chat parts (new)

26. **`ST / Chat / UserMessage`** and **`ST / Chat / AssistantMessage`** (assistant message text uses citation chips
    and flagged sentences; footer with thumbs up/down `thumb-up-line` / `thumb-down-line`, "Turn into
    narrative", "Open as issue").
27. **`ST / Chat / ActivityLine`**: variants `collapsed` ("Looked up 2 calculations, read 1 document"),
    `expanded` (list of tool calls), `repairing` ("Checking numbers and sentences…").
28. **`ST / Chat / Input`**: focus chip above the field ("About: Category 11 total 2026"), project scope chip,
    send button (`send-plane-2-line`); variant `running` with the field disabled and a "Stop" button.
29. **`ST / Chat / Suggestions`**: 3-4 `Chip clickable` with starter questions.
30. **`ST / Chat / ConversationItem`**: title, date, project chip; variants default / active.

Small parts you may need along the way: `ST / KindTag` (value / comparison / change / trend / share, for claims),
`ST / Toast` (from the kit snackbar).

---

## 3. Screen 1: App shell and project scope (about 0.1 day)

Use one simple content (for example the Documents catalog table with 6-8 rows) so the shell can be reviewed.

**Status 2026-11-16: done.** S1a (10 documents, all projects), S1b (S1a with the switcher dropdown open), S1c (T1:
switcher in project style, scope banner, active project filter, "Show shared documents" toggle off, 5 member rows
including the superseded EPD 2021 with a `derived` membership). Saved as Penpot version "Step 3". The banner's own
"Show shared documents" action is hidden in S1c because the filter bar toggle already offers it.

| Board | Shows |
|---|---|
| `S1a Shell · All projects` | switcher closed on "All projects"; table with project chips column |
| `S1b Shell · Switcher open` | dropdown open with recent projects first |
| `S1c Shell · Project T1` | switcher on "T1 tender", scope visible in the top bar, table filtered, toggle "Show shared documents" off, one row with a `superseded` badge |

Check: the project scope is visible without reading the content (FP hard rule 6).

---

## 4. Screen 2: Chat (about 0.3 day)

Content: an engineer asks a question about the Category 11 total of the W-32DF for NordShip (take a real dev question
from the corpus, for example Q06, and use its expected answer as the text).

**Status 2026-11-16: done.** S2a-S2d on row 2 of `03 Screens`, saved as Penpot version "Step 4". The conversation
"Category 11 total vs 2024" is in the T1 scope (project chip), with the top bar on "All projects". The text is
placeholder text; replace it with the real Q06 question and answer once the corpus answer is final. The flagged
sentence in `ST / Chat / AssistantMessage` now shows its two numbers (12 %, 1,459,000 tCO2e) as citation chips (hard
rule 1). In S2d the two tooltips are placed apart (qualifier tooltip above its chip, flag tooltip below the flag)
although the app shows only one at a time.

| Board | Shows |
|---|---|
| `S2a Chat · Empty` | conversation list (with project chips and a project filter), empty stream, starter suggestions, input with focus selector |
| `S2b Chat · Streaming` | user message; assistant text arriving with **pending** chips; activity line `repairing`; input `running` with Stop |
| `S2c Chat · Answer` | final answer: 3-4 `current` chips, one `assumption` chip, **one greyed `unverified` number** with the note "not verified against a source", **one flagged sentence** (for example a v2 / v3 comparison); activity line collapsed; feedback buttons; hand-off buttons |
| `S2d Chat · Tooltips` | same as S2c with a `QualifierTooltip` open on a chip and a `FlagTooltip` open on the flagged sentence |

---

## 5. Screen 3: Evidence panel (about 0.25 day)

Place the panel in the shell's right slot over the S2c chat (so the review shows that it opens from any number).

**Status 2026-11-16: done.** S3a-S3d on row 3 of `03 Screens`, saved as Penpot version "Step 5". With the panel open
the conversation list is collapsed so the 760 px chat column still fits. The panel has a fixed header and footer and
a scrolling body (in S3a "Depends on / used by" sits just below the fold). S3d's chat answer is the T1-scope version
(1,541,000 tCO2e with the 7,200 h project assumption) and hides the v2/v3 sentence, so no company-level figure is mixed
with a project assumption (hard rule 6). `ST / EvidenceItem`: the quote bar is now absolute with top-bottom
constraints (the fill-height bar collapsed the quote row to 0 px).

| Board | Panel content (FP 4.1) |
|---|---|
| `S3a Evidence · Trace step` | label, value, unit, qualifiers, formula, reference, evidence list (2 items, one `superseded` struck through as rejected alternative), depends on / used by (clickable), "Open graph", "Ask in chat" |
| `S3b Evidence · Document location` | after clicking an evidence item: document title, status, date, projects, highlighted quote, "Open document"; the breadcrumb shows the back-stack (headline → input → document) |
| `S3c Evidence · Sentence flag` | the sentence, the check (C1 "compares v2 and v3 values"), the message, the two facts with their qualifiers side by side, differences highlighted |
| `S3d Evidence · Project assumption` | project value with source and reason, the company-level value it replaces, dependent project traces, link to the project's Assumptions tab |

---

## 6. Screen 4: Trace view (about 0.25 day)

Content: Category 11 total, methodology v3, reported scenario.

**Status 2026-11-16: done** (all four boards, including the optional S4c and S4d), row 4 of `03 Screens`, Penpot
version "Step 6". The prototype numbers are internally consistent and can be reused in later screens:

| Step | Company level | T1 project scope |
|---|---|---|
| Running hours | 6,000 h (assumption) | 7,200 h (project assumption) |
| Fuel per engine-year (172.4 g/kWh × 8,700 kW × 0.85 × hours ÷ 10⁶) | 7,649 t | 9,179 t |
| Annual emissions per engine (× 3.206 tCO2e/t) | 24,523 tCO2e | 29,428 tCO2e |
| W-32DF (2 engines × 25 years) | 1,226,150 tCO2e | 1,471,380 tCO2e |
| W-31 | 57,850 tCO2e | 57,850 tCO2e |
| Category 11 total 2026 | 1,284,000 tCO2e | 1,529,230 tCO2e |

S4b is the Inputs tab of the T1 project-scope trace (so the project-assumption row exists) with a banner that labels
the company-level figure. S4c shows the trace stale after a load-factor override; S4d compares company level with
T1. S3a and S3d were updated to these numbers. Dark mode for these boards is left to the full dark pass in step 10.

| Board | Shows |
|---|---|
| `S4a Trace · Explanation` | header: headline value, unit, period, module and version, scenario, status, project chips, "Ask about this calculation"; tabs Explanation / Graph / Inputs / Compare; explanation as a tree (kit `Tree`) with value, formula and qualifiers per step |
| `S4b Trace · Inputs` | inputs table: each input with value chip, basis, evidence, rejected alternatives (superseded shown struck through); one input with the `project assumption` badge and the company-level value it replaces |
| `S4c Trace · Stale` (optional) | the `stale` banner with "Recompute now" |
| `S4d Trace · Compare` (optional) | v2 vs v3, or project scope vs company level; changed steps highlighted |

The Graph tab is an iframe in F2; a grey placeholder board labelled "trace graph (tracecalc HTML)" is enough.

---

## 7. Screen 5: Narrative plan review (about 0.2 day)

Content: customer statement for W-32DF / NordShip in project T1.

**Status 2026-11-16: done**, row 5 of `03 Screens`, Penpot versions "Step 7" and "Step 7b". Two boards were added
before the plan review so the request (where the reader type is chosen) is part of the prototype:

| Board | Shows |
|---|---|
| `S5a Narratives · List` | T1 narratives with audience, status (draft / in review / approved / outdated), sentence flags, project, updated by; "New narrative"; note that company-level narratives are listed under All projects |
| `S5b Narrative · Request` | step 1: audience (customer / report-auditor / management, each with its focus), template from the profile, topic, entities, project (from the switcher, "Set to none (company level)"), length, language (English only); "Create content plan" |
| `S5c Narrative · Plan review` | as described below (was S5a) |

S5c: claim titles carry no numbers; every number is a bound-fact chip. Claims: SFC 172.4 g/kWh (value, company
level), annual fuel per engine 9,179 t with the 7,200 h project assumption (value, T1), change since 2024 with the C1
flag (change), W-32DF share 96.2 % of the T1 total (share), and the blocked rejected claim C03. A side card shows the
request and the plan checks with "Write draft".

Original plan for the plan review board:

| Board | Shows |
|---|---|
| `S5c Narrative · Plan review` | workflow steps (kit `Steps with Icons`: Request, Plan, Draft, Review, Export) with Plan active; request summary (audience, topic, entities, project); claim list: each claim with `KindTag`, bound facts as chips, `QualifierList`; drag handle (`drag-move-line`) for reordering; "Add from evidence panel" |
| | one claim with a **plan flag** (C1 "compares v2 and v3 values") and the actions Rebind / Remove / Keep (disclose) |
| | one **blocked** claim (rejected claim C03 "lowest lifecycle emissions in class") with the claim register's reason, not addable |

---

## 8. Screen 6: Draft and approval dialog (about 0.25 day)

**Status 2026-11-16: done**, row 6 of `03 Screens`, Penpot versions "Step 8" and "Step 8b". After review the row was
split so the hand-over from analyst to approver is visible; the boards are now:

| Board | Shows |
|---|---|
| `S6a Narrative · Draft` | Anna Virtanen (analyst); workflow on Draft; text with chips and the open C1 flag; warnings and sources; "Back to content plan", "Regenerate with instructions", "Submit for review" |
| `S6b Narrative · Review` | Heidi Nieminen (head of sustainability, the only role that may approve); workflow on Review and approve; "submitted by Anna Virtanen"; paragraph comment; "Request changes", "Approve" |
| `S6c Narrative · Approval dialog` | soft gate: one flag with its own empty reason field, Approve disabled |
| `S6d Narrative · Approval dialog filled` | reason filled, "Approve with 1 override", audit-log note |
| `S6e Narrative · Approved` | approval banner, overridden flag muted with its reason, "Include source appendix", "Export PDF" |

The C1 sentence says "company-level" because it states a company-level figure inside a T1 narrative (hard rule 6).
The table below is the original plan for this step.

| Board | Shows |
|---|---|
| `S6a Narrative · Draft` | prose with citation chips and one remaining flagged sentence; right column: sources used, warnings box (stale inputs, assumptions, project assumptions, synthetic sources, open sentence flags); paragraph comments; Request changes, Approve |
| `S6b Narrative · Approval dialog` | `ST / Dialog` "Approve with open sentence flags": each flag listed (sentence, check, message) with a `ReasonField` each; Approve disabled |
| `S6c Narrative · Approval dialog filled` | reasons filled, Approve enabled; note "Overrides are recorded in the audit log" |
| `S6d Narrative · Approved` (optional) | status "approved", frozen, "Export PDF" with "include source appendix" checkbox |

---

## 9. Screen 7: Project page (about 0.25 day)

Content: project T1 (tender).

**Status 2026-11-16: done** (all four boards, including the optional S7c and S7d), row 7 of `03 Screens`, Penpot
version "Step 9". Order in time: S7a shows T1 with one project assumption and no stale traces; S7b shows the moment
after a second, manual assumption (load factor 0.80, Jussi Koskinen) was added, so 3 project traces are stale and
company-level traces are not. S7a's headline figures (1,529,230 tCO2e, 9,179 t, 29,428 tCO2e) carry a "project
scope" label with the company-level figure and "Open trace" next to each. S7d: the assumption-source rule is changed
(limited to the 2026 file) and a new rule (Test report + W-32DF) is added; the preview shows 12 added and 1 removed.

| Board | Shows |
|---|---|
| `S7a Project · Summary` | name, kind, period, status; headline figures **labelled "project scope"** with a link to the company-level figure; counts (members, open issues, stale traces, narratives in review, assumptions); tabs Summary / Members / Assumptions / Rules / Activity; "Ask about this project", "New narrative" |
| `S7b Project · Assumptions` | table: attribute, project value, unit, source (document passage or manual reason), company-level value it replaces, used by (calculations); Add / Edit / Remove through `AuditButton`; banner "2 project traces are stale, recompute now" |
| `S7c Project · Members` (optional) | grouped by kind; each row with `ProjectChip` origin and reason; Add / Remove; one suggested member with Confirm / Reject |
| `S7d Project · Rules preview` (optional) | structured rule form and `RulePreview` "12 documents would be added, 1 removed" |

---

## 9b. Screen 8: Data issues and Claims (added after review)

Not part of the F0a list (FP 8 puts Data issues in F3 and Claims in F5). Added on 2026-11-16 because the sidebar shows
both items and S4c (stale trace after an override) and S5c (blocked claim C03) already refer to them.

**Status 2026-11-16: done**, row 8 of `03 Screens` (y = 7700), Penpot version "Row 8: Data issues and Claims
(S8a, S8b)".

| Board | Shows |
|---|---|
| `S8a Data issues · Queue` (Anna, all projects) | tabs Open 6 / Resolved 1 / All 7; filter bar; list grouped by entity and sorted by impact: Supplier E conflict (EPD 2.10 vs questionnaire 2.45 tCO2e/t), NordShip running hours conflict inside T1 (7,200 vs 6,800 h, with project chip), Supplier H plausibility (2,100 "tCO2e/t", probable kg/t), V20 Riga Courier coverage gap (9 of 12 months), Supplier B expired EPD 2021 in a draft, narrative N-009 using the wording of rejected claim C03. Detail for the Supplier E conflict: competing values side by side with evidence, the source rule (EPD over questionnaire), 4 affected traces, decision options (accept rule winner / choose questionnaire value / needs supplier contact), required reason, and a note that only another value creates an override and marks traces stale |
| `S8b Claims · Register` (Heidi, all projects) | tabs All 4 / Approved 1 / Pending 1 / Rejected 2; table with id, claim, owner and reason, status pill, where used (with project chips); "Check a phrase before using it" with a match to rejected C03; detail for pending C04 with attached evidence, intended use, required reason, Approve / Reject (head of sustainability only, written to the audit log) |

Claim content: the plans name only C03 (rejected, "lowest lifecycle emissions in class", FP 3.3) and a rejected C02
(BP stage-137 corpus). C01 (approved, renewable-fuel ready), the wording of C02 (carbon-neutral operation) and C04
(pending, lower methane slip than W-31) are prototype placeholders; replace them with the corpus claim register
when it exists. The resolved issue behind "Resolved · 1" is the load-factor override from S4c (0.85 to 0.82, Anna
Virtanen, 2026-11-15).

Still without boards: Overview, Settings, the project list and the trace list (F2 and F5).

---

## 10. Dark theme, interactions and review (about 0.25 day)

1. **Dark theme.** Switch the token theme to **Dark** and go through every board: contrast, chip and badge
   readability, dotted underline visibility, focus ring. Export PNGs of both themes for the review, because a
   Penpot token theme applies to the whole file (you cannot show light and dark side by side with live tokens).
2. **Interactions** (Penpot prototype mode), three flows (built as five, see the status below):
   - **Evidence:** S2c → click chip → S3a → click evidence → S3b → back → S3a.
   - **Approval:** S6a → Approve → S6b → (filled) S6c → S6d.
   - **Scope:** S1a → open switcher → S1b → choose T1 → S1c → Projects → S7a.
   - Sidebar links: Data issues → S8a, Claims → S8b; S5c "Request claim review" → S8b.
3. **Self-review checklist** before the Demola review:
   - every number is a chip or a greyed "untraced" value (hard rule 1);
   - every status is badge + icon + text (hard rule 2, FP 7);
   - every human action has a reason field (hard rule 3);
   - no Wartsilli colours or logo in components, only in placeholder content (hard rule 4);
   - the project scope is visible on every board with a project, and company-level figures are labelled (hard rule 6);
   - text contrast ≥ 4.5:1 in both themes;
   - a keyboard focus state exists for chips, table rows, tabs and the panel close button.

**Status 2026-11-16: done**, Penpot version "Step 10: dark pass, clickable flows, self-review fixes".

- **Dark pass.** A scan of all 29 screens (10,788 shapes) found two colours not bound to a token: the scrim (a fixed
  dark overlay, correct in both themes, kept) and the danger button label (fixed in the component: `text.on-action`,
  6.5:1 in light, 10.6:1 in dark). Dark exports of S4b, S5c, S6d, S7a, S8a and S8b were checked by eye; steps 1-5
  had been checked before. The theme is back on Light and every text was re-rendered per screen and per page. The
  reason fields in S6c/S6d had kept a stale width and were reset.
- **Flows.** Five flows on `03 Screens` (View mode): 1 Evidence (S2c), 2 Narrative and approval (S5a), 3 Project
  scope (S1a), 4 Trace view (S4a), 5 Data issues and claims (S8a). 238 click links in total: the planned paths
  (including S5a to S5b to S5c to S6a to S6b to S6c to S6d to S6e), the project tabs S7a-S7d, the trace tabs
  S4b/S4d, and the sidebar items on every screen (Overview and Settings have no screen). `04 Flows` holds a board
  that explains how to play each flow. S2a, S2b, S2d, S3d and S4c have no incoming link; select the board to see them.
  Follow-up fix (Penpot version "Fix: show the 29 screens in View mode"): the screens, made from `ST / AppShell`
  copies, had inherited "Show in view mode" = off, so View mode listed no screens. It is now on for all 29.
  Second fix (Penpot version "Fix: links on click areas (survive theme switches)"): the theme switches in step 11
  removed the 208 links set on shapes inside nested component copies (sidebar items, chat chips, evidence panel
  back/close, project switcher and its T1 option, S1c project filter, banner links in S4b/S4c). Links on top-level
  copies (buttons, tabs, evidence item) and plain text survived. The 208 links now sit on invisible rectangles named
  `hotspot / …`, placed over the target as the top-most child of each screen; a Dark/Light round trip kept all 238
  links. When a screen is edited, keep the hotspots on top and move them with their targets.
- **Self-review results:**

  | Check | Result |
  |---|---|
  | Hard rule 1: every number clickable | Scan of all screens. Fixed: plain figures in the banners of S4b and S4c, the warnings panel of S6a-S6e, the assumptions card of S7a and an explanation in S3d (reworded; the figures stay in chips nearby). Accepted: the value in an evidence panel header or tooltip header (it is the value just clicked), the source document text in S3b, struck-through rejected alternatives in S4b (each shows its source document), counts, dates and section numbers |
  | Hard rule 2: badge + icon + text | All status pills and `StatusBadge` copies have an icon and a label |
  | Hard rule 3: reason and audit entry | Reasons on: data-issue decision (S8a), claim approve/reject (S8b), narrative approval override (S6c/S6d), request changes (comment, S6b), project members and assumptions (`AuditButton`, S7b/S7c), rule changes (S7d). Fixed: "Flag is wrong" in S3c is now an `AuditButton`. Open, to decide in F0/F1: uploads (S1c) record who uploaded but ask no reason; content-plan edits in S5c (remove, keep and disclose) are recorded at approval, not one by one |
  | Hard rule 4: company-agnostic | No Wartsilli name, colour or logo in components or the shell; the logo slot is a neutral placeholder. Corpus names appear only in content |
  | Hard rule 6: project scope | Every T1 board has the top bar on "T1 tender"; S3d (a T1 conversation under "All projects") shows the T1 chip next to the chat input and "T1-scope" in the answer. Fixed: company-level chats (S2b-S2d, S3a-S3c) showed a T1 chip next to the input; it is hidden there |
  | Contrast ≥ 4.5:1 | Token pairs checked in step 1; danger button rechecked (see above). Disabled text is exempt |
  | Focus states | Chips, tabs, buttons, icon buttons, nav items and text fields had them. Added: `Table / Row` focused and `Chat / ConversationItem` focused (2 px `focus.ring` inside) |

---

## 11. Export for F0

1. Export the tokens from the Tokens panel (W3C design-token JSON, all sets and themes).
2. Save it in the repository as `storyteller/web/src/theme/tokens.json` once F0 creates `storyteller/web/`
   (until then, `docs/design/tokens.json`).
3. Export the screen PNGs (light and dark) to `docs/design/prototype/` for reference, and add the Penpot share link
   to `00 Read me` and to FP section 7.
4. Record the review outcome and the PrimeVue decision (FP 10-1, open detail).

**Status 2026-11-16: done except the share link and item 4** (Penpot version "Step 11: exports").

- **Tokens:** `docs/design/tokens.json`, 179 tokens in five sets (core 58, dimension 20, type 19, light 41, dark
  41) plus the two themes of group `Mode` and the set order. Format: DTCG style (`$value`, `$type`, `$description`)
  with nested names, `$themes` and `$metadata` as in Penpot's own export, so the file can be imported back into
  Penpot or read by Style Dictionary. The plugin API has no export call, so the file was built from the token catalog;
  aliases such as `{color.grey.surface-deepest}` are kept, not resolved. Font: Penpot id `sourcesanspro`; in CSS use
  "Source Sans Pro" (bundled, OFL).
- **PNGs:** `docs/design/prototype/light/` and `docs/design/prototype/dark/`, 29 screens each, 1440 × 900, named
  after the boards (for example `S6e-narrative-approved.png`); 7.1 MB in total. Each row was exported at 1x and cut
  into screens.
- **Fixed during export:** S8a filter bar width (toggle label was cut off), S4c banner text width and the
  "overridden" qualifier, project chips that were too wide in S5a, S5c and S8b.
- **Share link:** the file was uploaded to penpot.app; the View mode link (page `03 Screens`) is in FP section 7 and
  in `00 Read me`:
  https://design.penpot.app/?screen=viewer&file-id=b8fd086c-7289-8061-8008-f4a3915bb8b4&page-id=3f92a386-fa5a-8003-8008-f4645541b89e&section=interactions&index=0&share-id=f4d75811-1f32-4240-93c8-3e06a00867b2
  The penpot.app copy is separate from the local file: changes made locally need a new upload.
- **Open:** item 4 waits for the Demola review.

---

## Order and effort summary

| Step | Work | Effort |
|---|---|---|
| 0-1 | Checks, file setup, tokens light and dark, status legend | 0.25 day |
| 2 | Storyteller components (30) | 0.5 day |
| 3 | Shell and project scope | 0.1 day |
| 4 | Chat | 0.3 day |
| 5 | Evidence panel | 0.25 day |
| 6 | Trace view | 0.25 day |
| 7 | Narrative plan review | 0.2 day |
| 8 | Draft and approval dialog | 0.25 day |
| 9 | Project page | 0.25 day |
| 10-11 | Dark pass, interactions, review, export | 0.25 day |
| | **Total** | **about 2.5 days** (FP estimates 1.5-2; drop the optional boards to fit) |

If time is short, build the components only as far as each screen needs them (build step 2 together with steps
3-9), and keep the optional boards (S4c, S4d, S6d, S7c, S7d) for after the review.
