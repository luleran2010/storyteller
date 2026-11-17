// Response shapes of the Storyteller API.
// STOP-GAP: the backend endpoints return plain dicts, so the generated schema (schema.d.ts) types every response as
// `{[key: string]: unknown}`. These interfaces mirror the current responses; replace them with generated types once
// the API declares pydantic response models (plan 5: "types are never written by hand").
export type Role = 'analyst' | 'head' | 'engineer' | 'sales' | 'auditor' | 'admin'

export interface User { id: string; name: string; role: Role }

export interface CalcParam {
  entity_type?: string; list?: boolean; number?: boolean; choices?: string[]; default?: unknown; sets_method?: boolean
}
export interface Profile {
  company: string
  reporting_year: number
  entity_types: string[]
  calc_modules: Record<string, { params: Record<string, CalcParam>; planner: boolean }>
  project_kinds?: string[]
  /** facts whose attribute allows a project assumption (source rule project_override) */
  assumption_keys?: string[]
}

export interface Project {
  id: string; name: string; kind: string; status: string; period_from: string | null; period_to: string | null
}
export interface ProjectDetail extends Project {
  description?: string | null
  definition: Record<string, unknown>
  counts: Record<string, number>
  assumptions: string[]
  [k: string]: unknown
}
export interface Member {
  project_id: string; object_kind: string; object_id: string; origin: string; reason: string | null
  actor?: string; created_at?: string
}

export interface HeadlineValue { id: string; value: string; unit: string }
export interface TraceRow {
  trace_id: string; module: string; module_version: string; params: Record<string, unknown>
  headline: Record<string, HeadlineValue>; period: string | null; scope: string | null; scenario: string
  project: string | null; status: string; created_at: string
}
export interface TraceDetail extends TraceRow {
  trace: Record<string, unknown>
  inputs: Record<string, unknown>[]
}

export interface Evidence {
  source: string; locator?: string | null; quote?: string | null; status?: string; date?: string | null
  [k: string]: unknown
}
export interface Alternative { value: string; unit: string; reason: string; evidence: Evidence; [k: string]: unknown }

export interface Document {
  id: string; doc_type: string; title: string | null; doc_date: string | null; version: string | null
  valid_until: string | null; main_entity: string | null; status: string; status_reason: string | null
  superseded_by: string | null
}
export interface DocumentDetail extends Document {
  facts: { key: string; value: string; unit: string | null; locator: string | null }[]
  projects: { project_id: string; origin: string; reason: string | null }[]
  [k: string]: unknown
}

export interface Issue {
  id: string; type: string; status: string; severity: string; fact_key: string | null; entity_id: string | null
  project_id: string | null; summary: string; details_json: string | null; created_at: string; [k: string]: unknown
}

export interface Claim { id: string; text: string; status: string; reason?: string; basis?: string; [k: string]: unknown }

export interface Overview {
  cards: { trace_id: string; module: string; params: Record<string, unknown>; headline: Record<string, HeadlineValue> }[]
  open_issues: Record<string, number>
  stale_traces: number
}

// --- markers, citations, consistency (plan 4.2, 5) ----------------------------------------------------------------
export interface Resolved {
  marker: string; kind: 'trace' | 'fact' | 'alternative'; value: string; unit: string; label: string
  mode?: 'value' | 'delta' | 'pct'; qualifiers: Record<string, string>; status: string; sources: string[]
  step_kind?: string | null; is_change?: boolean; notes?: string[]
}
export interface Citation {
  marker: string; start: number; end: number; status: 'ok' | 'mismatch' | 'ref' | 'unknown' | 'invalid' | 'document'
  written: string | null; written_start: number | null; resolved: Resolved | null; message: string | null
  auto?: boolean
}
export interface CitationReport { citations: Citation[]; uncited: { text: string; start: number; end: number }[] }
export interface Flag {
  id: string; start: number; end: number; check: string; message: string; facts: string[]
  override?: { reason: string; user: string; at: string } | null
}
export interface ConsistencyReport { ok: boolean; flags: Flag[] }

// --- chat (plan 3.6) --------------------------------------------------------------------------------------------
export interface FactRef { display: string; marker: string; label: string; unit: string }
export interface DoneEvent {
  type: 'done'; text: string; citations: CitationReport; citation_ok: boolean; consistency_ok: boolean
  consistency: ConsistencyReport; removed: { claim: string; sentence: string; reason: string }[]
  tool_calls?: unknown; trace_ids?: string[]; sources?: string[]; facts?: Record<string, FactRef>
  turn_id?: string; project?: string | null; model?: string; repairs?: number
}
export type ChatEvent =
  | { type: 'text'; text: string }
  | { type: 'thinking' } | { type: 'progress' }
  | { type: 'tool_call'; id: string; name: string; input: unknown }
  | { type: 'tool_result'; id: string; name: string; is_error: boolean; preview: string }
  | { type: 'facts'; facts: Record<string, FactRef> }
  | { type: 'repair'; attempt: number; kinds: string[]; problems: unknown }
  | DoneEvent
  | { type: 'error'; message: string }

export interface Turn {
  id: string; seq: number; user: string; message: string; focus: string | null; created_at: string
  done: DoneEvent | null
}
export interface Conversation {
  id: string; user: string; title: string | null; project_id: string | null; created_at: string; updated_at: string
}
export interface ConversationDetail extends Conversation { turns: Turn[] }

// --- evidence panel (plan 4.1) ----------------------------------------------------------------------------------
export interface EvidenceDoc {
  kind: 'document'; id: string; title: string | null; status: string; status_reason: string | null
  doc_date: string | null; locator: string | null; passage: string | null
}
export interface EvidenceFlag extends Flag { kind: 'flag'; owner: string }
export interface EvidenceStep {
  id: string; kind: string; formula: string | null; reference: string | null; notes: string[]
  evidence: Evidence[]; alternatives: Alternative[]
  depends_on: { id: string; label: string; marker: string }[]; used_by: { id: string; label: string }[]
}
export interface EvidenceFact {
  key: string; value: string; unit: string | null; rule: string | null; project: string | null
  qualifiers: Record<string, string>; evidence: Evidence[]; alternatives: Alternative[]
  conflicts: { value: string; unit: string; source: string }[]
}
export interface EvidenceResolved extends Resolved { step?: EvidenceStep; fact?: EvidenceFact }
export type EvidenceTarget = EvidenceDoc | EvidenceFlag | EvidenceResolved

// --- narratives (plan 3.5) --------------------------------------------------------------------------------------
export interface PlannedClaim { id: string; kind: 'value' | 'comparison' | 'change' | 'trend' | 'share'; bindings: string[]; intent: string }
export interface PlanFlag { id: string; check: string; claim?: string; message: string }
/** Stored narrative citations: no offsets (the frontend locates them in the text). */
export interface NarrativeCitation {
  marker: string; status: string; written: string | null; label: string | null; sources: string[]; qualifiers: Record<string, string>
}
export interface NarrativeRow {
  id: string; request: string; audience: string; project_id: string | null; status: string; updated_at: string
  flags_open?: number; flags_overridden?: number; outdated?: boolean | string[]; approved_at?: string | null; approved_by?: string | null
}
export interface Narrative extends NarrativeRow {
  text: string | null; plan: PlannedClaim[] | null; plan_flags: PlanFlag[] | null; book: string[] | null
  consistency: ConsistencyReport | null; citations: NarrativeCitation[] | null; traces: string[] | null
  removed: { claim: string; sentence: string; reason: string }[] | null
  overrides: { flag_id: string; reason: string; user: string; at: string; check?: string | null }[] | null
  comments: { user: string; at: string; text: string }[]; created_by: string | null; created_at: string
  outdated?: string[] | boolean
}
