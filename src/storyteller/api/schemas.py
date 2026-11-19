"""Response models of the API (frontend plan 5): the OpenAPI schema describes every JSON response, and the frontend's
TypeScript types are generated from it (web/src/api/schema.d.ts, ``npm run api:types``).

Module level on purpose: app.py uses ``from __future__ import annotations``, and FastAPI resolves string annotations
against module globals, so models defined inside ``create_app`` would not be found.

Rows read with ``SELECT *`` list every column of their table. Optional fields with a default are keys a handler may
leave out; the routes serialise with ``response_model_exclude_unset``, so a left-out key stays out of the response.
Domain models that handlers already dump (evidence, alternatives, markers, citations, sentence flags, plan statements)
are reused rather than copied.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

from storyteller.chat.citations import CitationReport
from storyteller.chat.consistency import ConsistencyReport, Flag
from storyteller.chat.markers import Resolved
from storyteller.tracecalc.trace import Alternative, Evidence
from storyteller.writer.narrative import PlannedStatement

Role = Literal["analyst", "head", "engineer", "sales", "auditor", "admin"]


class Ok(BaseModel):
    ok: bool


class User(BaseModel):
    id: str
    name: str
    role: Role
    person: str | None = Field(default=None, description="the person entity this user is in the documents (requests "
                                                         "to that person are asked of this user)")


# --- workspace -------------------------------------------------------------------------------------------------------

class CalcParam(BaseModel):
    """A calculation module parameter as configured in the profile (keys vary by parameter)."""

    model_config = ConfigDict(extra="allow")

    entity_type: str | None = None
    is_list: bool | None = Field(default=None, alias="list")   # a field named `list` would shadow the builtin here
    number: bool | None = None
    choices: list[Any] | None = None
    default: Any = None
    default_from: Any = None
    fact_filter: Any = None
    sets_method: bool | None = None


class CalcModule(BaseModel):
    params: dict[str, CalcParam]
    planner: bool
    what_if: dict[str, Any] = Field(default={}, description="parameter values that make a run a what-if (hypothetical, "
                                                            "never in reported totals); empty: no what-if scenario")


class DocTypeRef(BaseModel):
    id: str
    label: str


class Profile(BaseModel):
    company: str
    reporting_year: int
    entity_types: list[str]
    calc_modules: dict[str, CalcModule]
    project_kinds: list[str]
    doc_types: list[DocTypeRef] = Field(default=[], description="the profile's document types (id and label)")
    assumption_keys: list[str] = Field(description="facts whose attribute allows a project assumption "
                                                   "(source rule project_override)")


class HeadlineValue(BaseModel):
    id: str
    value: str
    unit: str


class OverviewCard(BaseModel):
    trace_id: str
    module: str
    params: dict[str, Any]
    headline: dict[str, HeadlineValue]


class Overview(BaseModel):
    cards: list[OverviewCard]
    open_issues: dict[str, int]
    stale_traces: int


# --- projects --------------------------------------------------------------------------------------------------------

class Project(BaseModel):
    id: str
    name: str
    kind: str | None
    status: str
    period_from: str | None
    period_to: str | None


class PreviewMember(BaseModel):
    kind: str
    id: str
    reason: str


class ProjectPreview(BaseModel):
    documents: list[PreviewMember]
    entities: list[PreviewMember]


class ProjectDetail(Project):
    updated_at: str | None
    definition: dict[str, Any]
    counts: dict[str, int]
    assumptions: list[str]


class Member(BaseModel):
    project_id: str
    object_kind: str
    object_id: str
    origin: str
    reason: str | None
    added_by: str | None
    added_at: str | None


# --- documents and entities ------------------------------------------------------------------------------------------

class Document(BaseModel):
    id: str
    doc_type: str
    title: str | None
    doc_date: str | None
    version: str | None
    valid_until: str | None
    main_entity: str | None
    status: str
    status_reason: str
    superseded_by: str | None


class DocumentFact(BaseModel):
    key: str
    value: str
    unit: str | None
    locator: str | None


class DocumentProject(BaseModel):
    project_id: str
    origin: str
    reason: str | None


class DocumentDetail(Document):
    path: str
    format: str
    doc_type_by: str
    is_table: int
    author: str | None
    series: str | None
    archived_location: int
    text: str
    facts: list[DocumentFact]
    projects: list[DocumentProject]
    find_claims: bool = Field(default=False, description="outgoing material: the page offers Find claims")


class Entity(BaseModel):
    id: str
    type: str
    name: str
    aliases: list[str]
    attrs: dict[str, Any]


class EntityRelation(BaseModel):
    relation: str
    target: str


class EntityDocument(BaseModel):
    doc_id: str
    role: str
    mentions: int


class EntityDetail(Entity):
    relations: list[EntityRelation]
    documents: list[EntityDocument]
    facts: list[str]
    traces: list[str]
    projects: list[str]


class Claim(BaseModel):
    """A claim register entry: id, text and the register's attributes (status, reason, basis, ...)."""

    model_config = ConfigDict(extra="allow")

    id: str
    text: str
    status: str | None = None
    reason: str | None = None
    basis: str | None = None
    source: str = Field(default="register",
                        description="register (the document) | narrative | document (found by Find claims) | manual")
    source_id: str | None = Field(default=None, description="the narrative or document a found claim came from")
    sentence: str | None = Field(default=None, description="the sentence a found claim came from")
    created_by: str | None = None
    created_at: str | None = None
    decided_by: str | None = Field(default=None, description="the latest decision in the app (over the document)")
    decided_at: str | None = None
    documents: list[ClaimDocumentUse] = Field(default=[], description="outgoing material where a person proposed or "
                                                                      "confirmed the claim (Find claims)")


class ClaimDocumentUse(BaseModel):
    doc_id: str
    quote: str
    locator: str | None


class ClaimSuggestion(BaseModel):
    """A sentence of outgoing material the model reads as a claim, waiting for a person's decision (or decided)."""

    id: int
    doc_id: str
    quote: str = Field(description="the sentence, verbatim in the document")
    claim: str = Field(description="the claim in general wording, as it would stand in the register")
    existing: str | None = Field(description="the registered claim the model matched, if any")
    claim_id: str | None = Field(description="proposed: the new claim; linked: the registered claim")
    claim_text: str | None = Field(description="wording of the matched or linked claim")
    claim_status: str | None = Field(description="current register status of the matched or linked claim")
    locator: str | None
    status: Literal["open", "proposed", "linked", "rejected"]
    created_at: str
    decided_by: str | None
    decided_at: str | None
    reason: str | None


# --- facts and issues ------------------------------------------------------------------------------------------------

class FactConflict(BaseModel):
    value: str
    unit: str | None
    source: str


class FactRow(BaseModel):
    """One fact in the facts list: the value in use for its key (in a project: with the project's assumptions), where
    it comes from, and what speaks against it."""

    key: str
    label: str
    category: str                    # the key's first part: vessel, product, facility, supplier, assumption, ...
    entity_id: str | None
    value: str
    unit: str | None
    is_text: bool
    basis: str | None
    period: str | None
    qualifiers: dict[str, str]
    rule: str
    source: str                      # the winning document; '' for a manual or profile entry
    locator: str | None
    extracted_by: str                # rule:* | store:* | llm | profile | manual | confirmed
    sources: int                     # documents that give this value (agreeing evidence)
    alternatives: int                # values that lost, each with its reason
    conflicts: int                   # current sources that disagree (each is a data issue)
    implausible: str | None          # why the value in use fails a plausibility check, if it does
    project: str | None              # set when the value is that project's assumption
    projects: list[str]              # projects the fact belongs to
    issues: list[str]                # open data issues on this fact


class EvidenceFact(BaseModel):
    """A resolved fact with its evidence, rejected alternatives and disagreeing sources."""

    key: str
    value: str
    unit: str | None
    rule: str
    project: str | None
    qualifiers: dict[str, str]
    evidence: list[Evidence]
    alternatives: list[Alternative]
    conflicts: list[FactConflict]


class OverrideResult(BaseModel):
    fact: EvidenceFact
    stale: list[str] = Field(description="traces marked stale by the change")


class StaleResult(BaseModel):
    stale: list[str] = Field(description="traces marked stale by the change")


class IssueRow(BaseModel):
    id: str
    type: str
    status: str
    severity: str
    fact_key: str | None
    entity_id: str | None
    project_id: str | None
    summary: str
    details_json: str
    fingerprint: str
    created_at: str
    updated_at: str
    resolved_by: str | None
    resolved_at: str | None
    resolution: str | None


class Issue(IssueRow):
    impact: int = Field(description="reported traces that use the issue's fact")
    dependent_traces: int = Field(description="current and stale traces that use the issue's fact")


# --- calculations ----------------------------------------------------------------------------------------------------

class TraceRow(BaseModel):
    trace_id: str
    module: str
    module_version: str
    params: dict[str, Any]
    headline: dict[str, HeadlineValue]
    period: str | None
    scope: str | None
    scenario: str
    project: str | None
    status: str
    created_at: str
    superseded_by: str | None = Field(default=None, description="a stale trace a recompute replaced: the new trace")


class CalcInput(BaseModel):
    trace_id: str
    fact_key: str
    fact_project_id: str | None
    evidence_source: str | None
    value_hash: str | None


class InputValue(BaseModel):
    value: str
    unit: str | None
    project: str | None = Field(description="the project whose assumption it was; None = company level")
    sources: list[str]


class ChangedInput(BaseModel):
    """An input of a stale trace that resolves differently now."""

    fact_key: str
    label: str
    what: Literal["value", "precision", "unit", "project", "sources", "added", "removed", "changed"] = Field(
        description="what differs; precision: the same number with other decimals; added: an optional input that "
                    "had no value; removed: no value any more; changed: the previous value was not recorded")
    before: InputValue | None
    before_recorded: bool
    now: InputValue | None
    step: str | None = Field(description="the trace step that used the input, if one did")
    used: bool = Field(description="false when no step of this result used the input (it was bound but not needed)")


class TraceDetail(TraceRow):
    trace: dict[str, Any] = Field(description="the stored trace (tracecalc Trace as JSON)")
    inputs: list[CalcInput]
    changed_inputs: list[ChangedInput] = Field(default=[], description="stale traces: the inputs that changed; empty "
                                                                        "for a stale trace means none differs now")


class StaleChange(BaseModel):
    fact_key: str
    label: str
    what: str
    before: InputValue | None
    now: InputValue | None
    scope: Literal["project", "company"] = Field(description="whether the changed value is a project assumption")
    traces: int = Field(description="stale traces that use this input")
    used: int = Field(description="of those, traces whose steps actually use it")


class StaleSummary(BaseModel):
    """Why the stale traces of a scope are stale: the inputs that changed since they ran."""

    stale: int
    changes: list[StaleChange]
    unchanged: int = Field(description="stale traces whose inputs all match again (a change was undone): "
                                       "recomputing marks them current")
    company_stale: int = Field(description="company-level stale traces that use one of the changed company values")


class CalcRunResult(TraceRow):
    reused: bool


# --- input check and data requests -----------------------------------------------------------------------------------

class InputSource(BaseModel):
    doc_id: str
    title: str | None
    author: str | None


class DocTypeHint(BaseModel):
    id: str
    label: str
    doc_id: str | None = Field(description="the entity's current document of this type (it does not state the value)")
    doc_title: str | None


class RecipientSuggestion(BaseModel):
    kind: Literal["entity", "user"]
    id: str
    name: str
    why: str
    doc_id: str | None = Field(default=None, description="their document that does not state the value, if any")
    doc_title: str | None = None
    user: str | None = Field(default=None, description="the app user who is this person, if any")


class DataRequest(BaseModel):
    id: int
    fact_key: str
    label: str
    project_id: str | None
    module: str | None
    params: dict[str, Any]
    recipient_kind: Literal["user", "entity", "text"]
    recipient_id: str | None
    recipient_name: str
    message: str | None
    due_date: str | None
    status: Literal["open", "answered", "cancelled"]
    requested_by: str
    created_at: str
    closed_at: str | None
    closed_by: str | None
    answer_source: str | None
    cancel_reason: str | None


class InputCheck(BaseModel):
    name: str = Field(description="module input; foreach inputs as '<param>.<item>.<input>'")
    fact_key: str = Field(description="the binding (fact key with any '|filter'); a request is made for this key")
    label: str
    status: Literal["found", "missing", "optional_missing"]
    optional: bool
    value: str | None = Field(description="the value in use; for a glob binding (a curve) the number of values")
    unit: str | None
    count: int = Field(description="values found (several for a glob binding)")
    project_value: bool = Field(description="a project assumption replaces the company-level value")
    sources: list[InputSource]
    doc_types: list[DocTypeHint] = Field(default=[], description="missing inputs: document types that would state it")
    recipients: list[RecipientSuggestion] = Field(default=[], description="missing inputs: who could be asked")
    requests: list[DataRequest] = Field(default=[], description="open requests for this input")


class CalcCheck(BaseModel):
    module: str
    params: dict[str, Any]
    project: str | None
    param_error: str | None = Field(description="the parameters are incomplete or invalid; no inputs are checked")
    ready: bool = Field(description="every required input has a value: a run is possible")
    inputs: list[InputCheck]


class IssueDetail(IssueRow):
    affected_traces: list[TraceRow]


class CompareStep(BaseModel):
    step_id: str
    label: str | None = None
    change: str | None = None
    unit: str | None = None
    qualifiers: dict[str, str] | None = None
    marker: str | None = None
    error: str | None = Field(default=None, description="set instead of the change when it cannot be computed")


class Comparison(BaseModel):
    a: str
    b: str
    steps: list[CompareStep]


class Explanation(BaseModel):
    trace_id: str
    frame: str
    explanations: dict[str, str]


class Recomputed(BaseModel):
    old: str
    new: str


class RecomputeFailed(BaseModel):
    old: str
    error: str


class RecomputeResult(BaseModel):
    recomputed: list[Recomputed]
    failed: list[RecomputeFailed]


class AuditEntry(BaseModel):
    id: int
    at: str
    actor: str
    action: str
    object_kind: str
    object_id: str
    project_id: str | None
    details: dict[str, Any]


# --- evidence panel --------------------------------------------------------------------------------------------------

class EvidenceDoc(BaseModel):
    kind: Literal["document"]
    id: str
    title: str | None
    status: str
    status_reason: str
    doc_date: str | None
    locator: str | None
    passage: str | None


class EvidenceFlag(Flag):
    kind: Literal["flag"]
    owner: str


class StepLink(BaseModel):
    id: str
    label: str


class StepDependency(StepLink):
    marker: str


class EvidenceStep(BaseModel):
    id: str
    kind: str
    formula: str | None
    reference: str | None
    notes: list[str]
    evidence: list[Evidence]
    alternatives: list[Alternative]
    depends_on: list[StepDependency]
    used_by: list[StepLink]


class EvidenceResolved(Resolved):
    """A resolved marker; a trace step marker carries the step, a fact marker the fact."""

    step: EvidenceStep | None = None
    fact: EvidenceFact | None = None


class EvidenceTarget(RootModel[Annotated[EvidenceDoc | EvidenceFlag | EvidenceResolved, Field(discriminator="kind")]]):
    """What a marker, document citation or sentence flag points to (GET /api/evidence)."""


# --- narratives ------------------------------------------------------------------------------------------------------

class NarrativeRow(BaseModel):
    id: str
    request: str
    audience: str
    project_id: str | None
    status: str
    updated_at: str
    flags_open: int
    flags_overridden: int
    outdated: bool = Field(description="an approved narrative whose cited data changed")
    approved_at: str | None
    approved_by: str | None
    template_id: str | None = None


class FactSuggestion(BaseModel):
    """A figure the model found in a document, waiting for a person's decision (or decided)."""

    id: int
    doc_id: str
    key: str = Field(description="proposed fact key, e.g. vessel.V15.running_hours")
    entity_id: str
    label: str
    value: str
    unit: str | None
    quote: str = Field(description="the sentence or table row, verbatim in the document")
    locator: str | None
    status: Literal["open", "accepted", "rule", "rejected"]
    created_at: str
    decided_by: str | None
    decided_at: str | None
    reason: str | None
    conflict: ValueInUse | None = Field(default=None, description="open suggestions: the value in use for the key "
                                                                   "when the suggested value disagrees with it")


class ValueInUse(BaseModel):
    value: str
    unit: str | None
    rule: str
    source: str | None
    locator: str | None
    manual: bool = Field(description="the value in use is a manual override")


class FactSuggestionResult(BaseModel):
    suggestion: FactSuggestion
    facts_added: int = Field(description="accept: 1; rule: facts the new rule extracted from every document of the type")
    stale: list[str] = Field(description="traces marked stale because their inputs changed")
    issues: list[str] = Field(default=[], description="open conflict or plausibility issues for the keys that got "
                                                      "facts (raised at once, not at the next ingest)")


class TemplateEntity(BaseModel):
    id: str
    name: str | None = Field(description="None when the entity is not in the index")
    type: str | None


class NarrativeTemplateOut(BaseModel):
    """A narrative template from the company profile (narrative_templates.yaml)."""

    id: str
    name: str
    audience: str
    description: str
    scope: Literal["company", "project", "any"] = Field(description="company: never in a project; project: needs one")
    topic: str
    entities: list[TemplateEntity]
    length: Literal["short", "medium", "long"]
    guidance: str
    outline: list[str]


class PlanFlag(BaseModel):
    id: str
    check: str
    statement: str | None = Field(default=None, description="id of the plan statement the flag is about")
    message: str


class NarrativeCitation(BaseModel):
    """A stored narrative citation: no offsets (the frontend locates them in the text)."""

    marker: str
    status: str
    written: str | None
    label: str | None
    sources: list[str]
    qualifiers: dict[str, str]


class RemovedClaim(BaseModel):
    claim: str
    sentence: str
    reason: str


class NarrativeOverride(BaseModel):
    flag_id: str
    reason: str
    user: str
    at: str
    check: str | None = None


class NarrativeComment(BaseModel):
    user: str
    at: str
    text: str
    kind: Literal["comment", "submitted", "changes_requested", "approved"] = Field(
        default="comment", description="a comment, or a review step with its note or reason")


class Narrative(BaseModel):
    id: str
    request: str
    audience: str
    project_id: str | None
    status: str
    text: str | None
    plan: list[PlannedStatement] | None
    plan_flags: list[PlanFlag] | None
    book: list[str] | None
    consistency: ConsistencyReport | None
    citations: list[NarrativeCitation] | None
    traces: list[str] | None
    removed: list[RemovedClaim] | None
    overrides: list[NarrativeOverride] | None
    created_by: str | None
    created_at: str | None
    updated_at: str
    approved_by: str | None
    approved_at: str | None
    submitted_by: str | None = Field(default=None, description="who submitted the draft for review (latest)")
    submitted_at: str | None = None
    comments: list[NarrativeComment]
    template_id: str | None = None
    entities: list[str] | None = None
    length: str | None = None
    language: str | None = None
    claim_check_error: str | None = Field(default=None, description="set when the claim check of the draft could "
                                                                    "not run")
    outdated: list[str] | None = Field(default=None, description="why the narrative no longer matches the data "
                                                            "(GET /api/narratives/{nid} only)")


# --- chat ------------------------------------------------------------------------------------------------------------

class Conversation(BaseModel):
    id: str
    workspace: str
    user: str
    title: str | None
    project_id: str | None
    created_at: str
    updated_at: str


class FactRef(BaseModel):
    display: str
    marker: str
    label: str
    unit: str


class DoneEvent(BaseModel):
    """The final event of a chat answer (also stored with the turn)."""

    model_config = ConfigDict(extra="allow")

    type: Literal["done"]
    text: str
    citations: CitationReport
    citation_ok: bool
    consistency_ok: bool
    consistency: ConsistencyReport
    removed: list[RemovedClaim]
    auto_cited: int | None = None
    repairs: int | None = None
    repair_kinds: list[Any] | None = None
    first_draft: dict[str, Any] | None = None
    drafts: list[str] | None = None
    tool_calls: Any = None
    trace_ids: list[str] | None = None
    sources: list[str] | None = None
    facts: dict[str, FactRef] | None = None
    usage: Any = None
    model: str | None = None
    stop_reason: str | None = None
    turn_id: str | None = None
    project: str | None = None


class Turn(BaseModel):
    id: str
    seq: int
    user: str
    message: str
    focus: str | None
    created_at: str
    done: DoneEvent | None


class ConversationDetail(Conversation):
    turns: list[Turn]


class Models(BaseModel):
    models: list[str]
    default: str
    error: str | None = Field(default=None, description="set when Ollama is not reachable")


# --- server-sent events (documented only: streams are not validated) -------------------------------------------------

class TextEvent(BaseModel):
    type: Literal["text"]
    text: str


class ThinkingEvent(BaseModel):
    type: Literal["thinking"]


class ProgressEvent(BaseModel):
    type: Literal["progress"]
    step: str | None = Field(default=None, description="narrative draft: writing | repair")


class ToolCallEvent(BaseModel):
    type: Literal["tool_call"]
    id: str
    name: str
    input: Any


class ToolResultEvent(BaseModel):
    type: Literal["tool_result"]
    id: str
    name: str
    is_error: bool
    preview: str


class FactsEvent(BaseModel):
    type: Literal["facts"]
    facts: dict[str, FactRef]


class RepairEvent(BaseModel):
    type: Literal["repair"]
    attempt: int | None = None
    kinds: list[str] | None = None
    problems: list[str]


class ErrorEvent(BaseModel):
    type: Literal["error"]
    message: str


class ChatEvent(RootModel[Annotated[TextEvent | ThinkingEvent | ProgressEvent | ToolCallEvent | ToolResultEvent
                                    | FactsEvent | RepairEvent | DoneEvent | ErrorEvent, Field(discriminator="type")]]):
    """One event of a chat answer stream (POST /api/chat)."""


class NarrativeDoneEvent(BaseModel):
    type: Literal["done"]
    narrative: Narrative
    consistency_ok: bool
    consistency: ConsistencyReport | None


class NarrativeDraftEvent(RootModel[Annotated[ProgressEvent | RepairEvent | NarrativeDoneEvent | ErrorEvent,
                                              Field(discriminator="type")]]):
    """One event of a narrative draft stream (POST /api/narratives/{nid}/draft)."""
