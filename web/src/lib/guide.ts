// In-app guidance: the workflow stages that group the sidebar, a short guide per page (what it is for, what to do
// there, where to go next), a glossary of the terms the screens use and the keyboard shortcuts. The API has no help
// content (README, Known gaps), so it lives here, next to the UI strings. English only, like `strings.ts`.
import type { Permission } from '@/stores/session'

/** A workflow stage of the sidebar; pages are route names. */
export interface Stage { key: string; label: string; blurb: string; pages: string[] }

export const STAGES: Stage[] = [
  { key: 'sources', label: 'Sources', blurb: 'Read the documents, check the facts taken from them and settle data issues.', pages: ['documents', 'facts', 'issues'] },
  { key: 'calculate', label: 'Calculate', blurb: 'Compute figures from the facts and ask colleagues for missing inputs.', pages: ['calcs', 'requests'] },
  { key: 'publish', label: 'Publish', blurb: 'Approve the claims you may make, then write narratives that use them.', pages: ['claims', 'narratives'] },
  { key: 'ask', label: 'Ask', blurb: 'Questions at any step, answered with citations.', pages: ['chat'] },
]

/** The route name of the list page for a route (detail pages belong to their list). */
export const SECTION: Record<string, string> = {
  overview: 'overview', project: 'overview', documents: 'documents', document: 'documents', facts: 'facts',
  issues: 'issues', calcs: 'calcs', calc: 'calcs', requests: 'requests', narratives: 'narratives', narrative: 'narratives',
  chat: 'chat', claims: 'claims', settings: 'settings', audit: 'audit',
}

export interface PageGuide {
  title: string
  /** One sentence: what the page is for. */
  purpose: string
  /** What you do here, in order. */
  steps: string[]
  /** Terms from the glossary that the page uses. */
  terms?: string[]
  /** Where to go next (route name and why). */
  next?: { to: string; label: string }[]
  /** Actions on the page that need a permission, for the "your role" note. */
  actions?: { perm: Permission; label: string }[]
}

export const GUIDES: Record<string, PageGuide> = {
  overview: {
    title: 'Overview',
    purpose: 'Where work is waiting: the projects, the data health counts and the latest decisions. Pick a project to see its own overview.',
    steps: [
      'Choose a project card (or a project in the switcher at the top left) to work in its scope.',
      'Click a Data health count to open the filtered list behind it.',
      'Use Recent activity and the audit log to see who decided what.',
    ],
    terms: ['project scope', 'company level', 'stale'],
    next: [{ to: 'issues', label: 'Settle open data issues' }, { to: 'calcs', label: 'Recompute stale calculations' }],
    actions: [{ perm: 'project', label: 'create a project' }],
  },
  project: {
    title: 'Project overview',
    purpose: 'One project: its headline figures, data health, member entities, rules and changes. Every list in the app is now limited to this project.',
    steps: [
      'Check the headline figures; a stale banner means an input changed since the figure was computed.',
      'Review the Members tab: entities the project covers, confirmed or suggested.',
      'Start a narrative or ask a question about the project from the buttons at the top.',
    ],
    terms: ['project scope', 'company level', 'stale', 'trace'],
    next: [{ to: 'narratives', label: 'Write a narrative for this project' }],
    actions: [{ perm: 'project', label: 'change members' }, { perm: 'narrative', label: 'start a narrative' }],
  },
  documents: {
    title: 'Documents',
    purpose: 'The source documents in the corpus. Every fact and every cited number comes from one of them.',
    steps: [
      'Filter by entity or type, or search by title.',
      'Open a document to read it, see the facts read from it and the projects it belongs to.',
    ],
    terms: ['fact', 'entity'],
    next: [{ to: 'facts', label: 'Check the facts read from the documents' }],
    actions: [{ perm: 'upload', label: 'upload documents' }],
  },
  document: {
    title: 'Document',
    purpose: 'One source document: its text, the facts read from it and the projects it is a member of.',
    steps: [
      'Read the passages; numbers are chips that open their evidence.',
      'Confirm or reject the project memberships suggested for the document.',
    ],
    terms: ['fact', 'evidence'],
    next: [{ to: 'facts', label: 'See all facts' }],
    actions: [{ perm: 'project', label: 'change project memberships' }],
  },
  facts: {
    title: 'Facts',
    purpose: 'Every value read from the documents, with the value in use when several documents disagree.',
    steps: [
      'Filter by category or entity to find a value.',
      'Click a value to see its source passage, the rule that chose it and the alternatives it beat.',
      'Accept or reject suggested facts the extractor found but was not sure about.',
    ],
    terms: ['fact', 'evidence', 'superseded', 'unverified'],
    next: [{ to: 'issues', label: 'Settle conflicts between documents' }],
    actions: [{ perm: 'override', label: 'accept or reject suggested facts' }],
  },
  issues: {
    title: 'Data issues',
    purpose: 'The review queue: conflicts, implausible values, gaps and unapproved claims, sorted by their effect on headline figures.',
    steps: [
      'Pick an issue on the left; its values, evidence and the applied rule show on the right.',
      'Decide: accept the suggested value, choose another or reject it. A reason is required and audited.',
      'Turn on "Only issues that affect headline figures" to work on what matters first.',
    ],
    terms: ['conflict', 'plausibility flag', 'coverage gap', 'override', 'stale'],
    next: [{ to: 'calcs', label: 'Recompute the calculations your decisions made stale' }],
    actions: [{ perm: 'override', label: 'decide issues' }],
  },
  calcs: {
    title: 'Calculations',
    purpose: 'Every computed figure (a trace), with its inputs, version and status. Select a project to see only its traces.',
    steps: [
      'Filter by module, status or scenario; "stale" lists traces whose inputs changed.',
      'Open a trace to see its inputs, formula and graph, and recompute it.',
      'Use "Run calculation" for a new reported run or a what-if.',
    ],
    terms: ['trace', 'stale', 'what-if', 'reported', 'company level', 'project scope'],
    next: [{ to: 'requests', label: 'Follow up on missing inputs' }],
    actions: [{ perm: 'calc', label: 'run calculations' }],
  },
  calc: {
    title: 'Calculation',
    purpose: 'One trace: the result, every input with its source, the formula and what changed since it ran.',
    steps: [
      'Click any input value to see where it comes from.',
      'If the trace is stale, review the changed inputs and recompute.',
      'Run it again with other parameters for a what-if; the reported figure is kept apart.',
    ],
    terms: ['trace', 'stale', 'what-if', 'assumption'],
    next: [{ to: 'narratives', label: 'Use the figure in a narrative' }],
    actions: [{ perm: 'calc', label: 'recompute or run what-ifs' }],
  },
  requests: {
    title: 'Requests',
    purpose: 'Values asked of colleagues or suppliers because a calculation needs them. A request closes when its value arrives.',
    steps: [
      '"Asked of me" lists what others need from you: answer with a value and its source.',
      '"Asked by me" lists what you are waiting for; cancel requests that are no longer needed.',
    ],
    terms: ['request'],
    next: [{ to: 'calcs', label: 'Run the calculation once the inputs arrived' }],
    actions: [{ perm: 'calc', label: 'request values' }],
  },
  claims: {
    title: 'Claims',
    purpose: 'The claim register: statements the company may make. Only approved claims can appear in narratives and chat answers.',
    steps: [
      'Search the register before you use a phrase such as "zero-emission ready".',
      'Propose a claim with its basis; the head of sustainability approves or rejects it.',
      'The Usage list shows where an unapproved claim already appears.',
    ],
    terms: ['claim', 'approved'],
    next: [{ to: 'narratives', label: 'Write a narrative with approved claims' }],
    actions: [{ perm: 'narrative', label: 'propose claims' }, { perm: 'approve', label: 'approve claims' }],
  },
  narratives: {
    title: 'Narratives',
    purpose: 'Texts for customers, reports and management, written from traced figures and approved claims, and checked sentence by sentence.',
    steps: [
      'Start a narrative: pick the audience, a template and the project, and describe what it should say.',
      'Review the content plan, then the draft; flagged sentences show why they failed a check.',
      'Send it for review; the head of sustainability approves it before export.',
    ],
    terms: ['sentence flag', 'outdated', 'claim', 'citation'],
    next: [{ to: 'claims', label: 'Check claims the narrative needs' }],
    actions: [{ perm: 'narrative', label: 'write narratives' }, { perm: 'approve', label: 'approve narratives' }],
  },
  narrative: {
    title: 'Narrative',
    purpose: 'One narrative through its steps: request, content plan, draft, review and approval, export.',
    steps: [
      'Every number is cited; click it to see the figure behind it.',
      'Resolve or override sentence flags (with a reason) before sending it for review.',
      'Once approved, export it; it turns outdated if a cited figure changes later.',
    ],
    terms: ['sentence flag', 'citation', 'outdated', 'override'],
    actions: [{ perm: 'narrative', label: 'edit the narrative' }, { perm: 'approve', label: 'approve it' }],
  },
  chat: {
    title: 'Chat',
    purpose: 'Ask about calculations, documents or projects. Answers cite their sources and are checked like narratives.',
    steps: [
      'Ask in plain words; the switcher scope limits what the answer may use.',
      'Click a cited number to see its evidence.',
      'Hand a good answer over to a narrative when you need it in writing.',
    ],
    terms: ['citation', 'sentence flag', 'project scope'],
    next: [{ to: 'narratives', label: 'Turn an answer into a narrative' }],
    actions: [{ perm: 'chat', label: 'ask questions' }],
  },
  settings: {
    title: 'Settings',
    purpose: 'Workspace configuration read from the company profile: source rules, plausibility ranges, the lexicon and the model.',
    steps: ['Check which rules decide between competing values and what counts as plausible.'],
    terms: ['source rule', 'plausibility flag'],
    actions: [{ perm: 'profile', label: 'edit the profile' }],
  },
  audit: {
    title: 'Audit log',
    purpose: 'Every human decision: who, when, what and why. Filter it, or export it as CSV for an auditor.',
    steps: ['Filter by action or person.', 'Export the list as CSV.'],
    terms: ['override'],
  },
}

/** Short definitions, one sentence each, used by the help drawer, `<Term>` and status badges. */
export const GLOSSARY: Record<string, string> = {
  'project scope': 'A project limits every list to the documents, facts and figures that belong to it. Choose it in the switcher at the top left.',
  'company level': 'Figures computed for the whole company, not for one project. They are kept apart from project figures.',
  fact: 'A value read from a document, with its period, unit and the passage it comes from.',
  entity: 'A thing the documents talk about: a vessel, a product, a supplier, a site.',
  evidence: 'Where a number comes from: the source passage, the rule that chose it and the alternatives it beat.',
  trace: 'One run of a calculation, with every input, the formula and the result. Each headline figure is a trace.',
  stale: 'An input changed after the figure was computed. Recompute it to bring it up to date.',
  'what-if': 'A calculation run with changed inputs to explore a scenario. It never replaces a reported figure.',
  reported: 'The figure that goes into reports, computed from the values in use.',
  superseded: 'A newer document or decision replaced this value; it is kept for the record.',
  unverified: 'Not checked against a source yet. Unverified numbers are shown grey.',
  assumption: 'A value set by hand because no document provides it.',
  conflict: 'Two documents give different values for the same fact.',
  'plausibility flag': 'A value outside the range the profile considers plausible, often a unit error.',
  'coverage gap': 'A calculation needs a value no document provides.',
  override: 'A human decision that changes which value is used. It needs a reason and is written to the audit log.',
  request: 'A value asked of a colleague or supplier because a calculation needs it.',
  claim: 'A statement the company may make, such as "zero-emission ready". It must be approved before use.',
  approved: 'Accepted by the head of sustainability; only approved claims and narratives can be used externally.',
  'sentence flag': 'A sentence that failed a consistency check, marked with a dotted underline and a flag. Hover the flag for the reason.',
  citation: 'The numbered link from a number in a text to the figure or fact it comes from.',
  outdated: 'An approved narrative whose cited figures changed after approval.',
  'source rule': 'A profile rule that decides which document wins when values compete.',
}

/** The glossary term for a status value shown in a badge, if any. */
export const STATUS_TERM: Record<string, string> = {
  stale: 'stale', what_if: 'what-if', 'what-if': 'what-if', superseded: 'superseded', company: 'company level',
  project: 'project scope', unverified: 'unverified', assumption: 'assumption', conflict: 'conflict', reported: 'reported',
  outdated: 'outdated', flagged: 'sentence flag', overridden: 'override', approved: 'approved',
}

export const SHORTCUTS: [string, string][] = [
  ['Ctrl K  or  /', 'Search pages, actions, documents, entities and calculations'],
  ['?', 'Open this help'],
  ['g then o / d / f / i / c / r / l / n / h', 'Go to Overview, Documents, Facts, Data issues, Calculations, Requests, cLaims, Narratives, cHat'],
  ['[', 'Collapse or expand the sidebar'],
  ['Esc', 'Close the evidence panel, help or a dialog'],
]

/** Second key after "g" → route name. */
export const GO_KEYS: Record<string, string> = {
  o: 'overview', d: 'documents', f: 'facts', i: 'issues', c: 'calcs', r: 'requests', l: 'claims', n: 'narratives', h: 'chat',
}
