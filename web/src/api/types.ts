// Response shapes of the Storyteller API, generated from its OpenAPI schema (plan 5: types are never written by hand).
// Regenerate schema.d.ts with `npm run api:types` while `uv run storyteller serve` runs; this file only gives the
// generated schemas the names the views import.
import type { Schemas } from './client'

export type User = Schemas['User']
export type Role = User['role']

export type CalcParam = Schemas['CalcParam']
export type Profile = Schemas['Profile']
export type Overview = Schemas['Overview']

export type Project = Schemas['Project']
export type ProjectDetail = Schemas['ProjectDetail']
export type Member = Schemas['Member']

export type HeadlineValue = Schemas['HeadlineValue']
export type TraceRow = Schemas['TraceRow']
export type TraceDetail = Schemas['TraceDetail']
export type ChangedInput = Schemas['ChangedInput']
export type StaleSummary = Schemas['StaleSummary']
export type StaleChange = Schemas['StaleChange']

export type Evidence = Schemas['Evidence']
export type Alternative = Schemas['Alternative']

export type Document = Schemas['Document']
export type FactRow = Schemas['FactRow']
export type Entity = Schemas['Entity']
export type DocumentDetail = Schemas['DocumentDetail']

export type Issue = Schemas['Issue']
export type Claim = Schemas['Claim']

// --- markers, citations, consistency (plan 4.2, 5) ----------------------------------------------------------------
export type Resolved = Schemas['Resolved']
export type Citation = Schemas['Citation']
export type CitationReport = Schemas['CitationReport']
export type Flag = Schemas['Flag']
export type ConsistencyReport = Schemas['ConsistencyReport']

// --- chat (plan 3.6) --------------------------------------------------------------------------------------------
export type FactRef = Schemas['FactRef']
export type DoneEvent = Schemas['DoneEvent']
/** One server-sent event of POST /api/chat. */
export type ChatEvent = Schemas['ChatEvent']
export type Turn = Schemas['Turn']
export type Conversation = Schemas['Conversation']
export type ConversationDetail = Schemas['ConversationDetail']

// --- evidence panel (plan 4.1) ----------------------------------------------------------------------------------
export type EvidenceDoc = Schemas['EvidenceDoc']
export type EvidenceFlag = Schemas['EvidenceFlag']
export type EvidenceStep = Schemas['EvidenceStep']
export type EvidenceFact = Schemas['EvidenceFact']
export type EvidenceResolved = Schemas['EvidenceResolved']
export type EvidenceTarget = Schemas['EvidenceTarget']

// --- narratives (plan 3.5) --------------------------------------------------------------------------------------
export type PlannedStatement = Schemas['PlannedStatement']
export type PlanFlag = Schemas['PlanFlag']
/** Stored narrative citations: no offsets (the frontend locates them in the text). */
export type NarrativeCitation = Schemas['NarrativeCitation']
export type NarrativeRow = Schemas['NarrativeRow']
export type Narrative = Schemas['Narrative']
export type NarrativeTemplate = Schemas['NarrativeTemplateOut']
export type FactSuggestion = Schemas['FactSuggestion']
export type FactSuggestionResult = Schemas['FactSuggestionResult']
export type ClaimSuggestion = Schemas['ClaimSuggestion']
/** One server-sent event of POST /api/narratives/{nid}/draft. */
export type NarrativeDraftEvent = Schemas['NarrativeDraftEvent']

// --- input check and data requests ------------------------------------------------------------------------------
export type CalcCheck = Schemas['CalcCheck']
export type InputCheck = Schemas['InputCheck']
export type RecipientSuggestion = Schemas['RecipientSuggestion']
export type DataRequest = Schemas['DataRequest']
export type ProjectPreview = Schemas['ProjectPreview']
