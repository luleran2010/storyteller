"""FastAPI app (frontend plan section 5): chat, evidence, calculations, documents, entities, facts, issues,
projects, narratives and claims for one workspace.

Run:  uv run storyteller serve            (http://127.0.0.1:8000, OpenAPI at /docs)

Conventions: errors are RFC 7807 problem JSON; streams (chat, narrative draft) are server-sent events sent over a
POST response (the frontend reads them with fetch); write actions check the demo role permissions; one answer at a
time per conversation (409 otherwise).
"""

from __future__ import annotations

import fnmatch
import json
import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal

import httpx
import yaml
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field

from storyteller.api.schemas import (
    AuditEntry,
    CalcCheck,
    CalcRunResult,
    ChatEvent,
    Claim,
    ClaimSuggestion,
    Comparison,
    Conversation,
    ConversationDetail,
    DataRequest,
    Document,
    DocumentDetail,
    Entity,
    EntityDetail,
    EvidenceFact,
    EvidenceTarget,
    Explanation,
    FactRow,
    FactSuggestion,
    FactSuggestionResult,
    Issue,
    IssueDetail,
    IssueRow,
    Member,
    Models,
    Narrative,
    NarrativeDraftEvent,
    NarrativeRow,
    NarrativeTemplateOut,
    Ok,
    OverrideResult,
    Overview,
    Profile,
    Project,
    ProjectDetail,
    ProjectPreview,
    RecomputeResult,
    StaleResult,
    StaleSummary,
    TraceDetail,
    TraceRow,
    User,
)
from storyteller.chat.conversations import Busy
from storyteller.chat.markers import MarkerError, parse
from storyteller.workspace import Workspace

REPO = Path(__file__).resolve().parents[3]
COOKIE = "st_session"
PERMISSIONS = {   # frontend plan 6
    "chat": {"analyst", "head", "engineer", "sales", "auditor"},
    "narrative": {"analyst", "head", "engineer", "sales"},
    "approve": {"head"},
    "override": {"analyst", "head"},
    "calc": {"analyst", "head", "engineer", "sales"},
    "project": {"analyst", "head", "engineer", "sales", "admin"},
    "assumption": {"analyst", "head", "sales"},
    "profile": {"head", "admin"},     # changes to how documents are read (rules learned from fact suggestions)
    "request": {"analyst", "head", "engineer", "sales"},   # ask someone for a missing value (data requests)
}


# --- request models ---------------------------------------------------------------------------------------------------

class LoginRequest(BaseModel):
    user: str
    password: str


class ConversationCreate(BaseModel):
    project: str | None = None
    title: str | None = None


class ChatRequest(BaseModel):
    conversation_id: str
    message: str
    focus: str | None = Field(default=None, description="'<kind>:<id>', e.g. trace:cat11_use_phase:3f9a or project:T1")


class FeedbackRequest(BaseModel):
    message_id: str
    kind: str = Field(description="up | down | flag_wrong")
    flag_id: str | None = None
    comment: str | None = None


class CalcRunRequest(BaseModel):
    module: str
    params: dict[str, Any] = {}
    project: str | None = None


class DataRequestCreate(BaseModel):
    fact_key: str = Field(description="the binding of the missing input, as POST /api/calc/check gives it")
    project: str | None = None
    module: str | None = Field(default=None, description="the calculation the value is needed for")
    params: dict[str, Any] = {}
    recipient_kind: Literal["user", "entity", "text"]
    recipient_id: str | None = Field(default=None, description="user id or entity id; empty for a typed name")
    recipient_name: str = Field(default="", description="for a typed name; filled in from the user or entity else")
    message: str | None = None
    due_date: str | None = Field(default=None, description="YYYY-MM-DD")


class NarrativeCreate(BaseModel):
    request: str
    audience: str | None = Field(default=None, description="customer | report | management; default: the "
                                                           "template's audience, else customer")
    project: str | None = None
    template: str | None = Field(default=None, description="a template id from GET /api/narrative-templates")
    entities: list[str] | None = Field(default=None, description="entity ids; default: the template's entities")
    length: Literal["short", "medium", "long"] | None = Field(default=None, description="default: the template's "
                                                                                       "length, else medium")
    language: str | None = Field(default=None, description="only the profile's language for now")


class PlanUpdate(BaseModel):
    statements: list[dict[str, Any]]


class CommentRequest(BaseModel):
    text: str


class ReasonRequest(BaseModel):
    reason: str = ""


class FindFactsRequest(BaseModel):
    doc_id: str


class ClaimProposal(BaseModel):
    text: str
    reason: str = ""
    basis: str | None = None


class ClaimDecision(BaseModel):
    status: Literal["approved", "rejected"]
    reason: str


class ApproveRequest(BaseModel):
    consistency_overrides: list[dict[str, str]] = []


class OverrideRequest(BaseModel):
    value: str
    unit: str | None = None
    reason: str
    project: str | None = Field(default=None, description="set for a project assumption, empty for a company override")


class RemoveOverrideRequest(BaseModel):
    reason: str
    project: str | None = None


class ResolveRequest(BaseModel):
    resolution: str


class MemberRequest(BaseModel):
    kind: str
    object_id: str
    reason: str


class EntityRule(BaseModel):
    id: str
    link: Literal["any", "main"] = Field(default="any", description="main: only documents whose main entity it is")


class ProjectRulesIn(BaseModel):
    paths: list[str] = Field(default=[], description="corpus-relative globs ('*' within a folder, '**' any depth)")
    entities: list[EntityRule] = []
    doc_types: list[str] = Field(default=[], description="shared document types pulled in (current documents only)")


class ProjectCreate(BaseModel):
    id: str = Field(default="", description="short id, e.g. T4; a letter, then letters, digits, '-' or '_'")
    name: str = ""
    kind: str | None = Field(default=None, description="one of the profile's kinds, or a new one")
    aliases: list[str] = []
    period: dict[Literal["from", "to"], str | None] = {}
    rules: ProjectRulesIn = ProjectRulesIn()
    assumption_sources: list[str] = Field(default=[], description="document types whose assumptions become "
                                                                  "project assumptions (from the next ingest)")


class RecomputeRequest(BaseModel):
    trace_ids: list[str] | None = Field(default=None, description="stale traces to re-run; all stale traces if empty")
    project: str | None = None


def _public(u: dict) -> dict:
    """A user as the API shows it (no password); 'person' only when the user is linked to a person entity."""
    return {k: u[k] for k in ("id", "name", "role", "person") if u.get(k) is not None}


def load_users(path: Path | None = None) -> dict[str, dict]:
    data = yaml.safe_load((path or REPO / "config" / "demo_users.yaml").read_text(encoding="utf-8"))
    return {u["id"]: u for u in data["users"]}


def _problem(status: int, title: str, detail: Any = None) -> JSONResponse:
    return JSONResponse({"type": "about:blank", "title": title, "status": status, "detail": detail}, status_code=status,
                        media_type="application/problem+json")


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


def _stream(events: Iterator[dict[str, Any]]) -> StreamingResponse:
    def gen() -> Iterator[str]:
        try:
            for ev in events:
                yield _sse(ev)
        except Busy as e:
            yield _sse({"type": "error", "message": str(e)})
        except Exception as e:  # noqa: BLE001 - surface any failure in the stream instead of a dead connection
            yield _sse({"type": "error", "message": f"{type(e).__name__}: {e}"})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class _EventStream(StreamingResponse):
    media_type = "text/event-stream"


def _events(model: type[BaseModel]) -> dict[int | str, dict[str, Any]]:
    """OpenAPI description of a server-sent event stream whose data lines are JSON events of `model`."""
    return {200: {"model": model, "description": "Server-sent events, one JSON event per data line"}}


def _download(media_type: str, description: str) -> dict[int | str, dict[str, Any]]:
    return {200: {"content": {media_type: {"schema": {"type": "string", "format": "binary"}}},
                  "description": description}}


class _Route(APIRoute):
    """Responses keep exactly the keys the handler returned: an optional field the handler left out (a key of stored
    JSON, an absent claim attribute) is not filled in with its default."""

    def __init__(self, *args: Any, **kw: Any) -> None:
        kw["response_model_exclude_unset"] = True
        super().__init__(*args, **kw)


def create_app(ws: Workspace | None = None, users: dict[str, dict] | None = None) -> FastAPI:
    ws = ws or Workspace()
    users = users if users is not None else load_users()
    sessions: dict[str, str] = {}
    app = FastAPI(title="Sustainability Storyteller", version="0.8.0")
    app.router.route_class = _Route   # before any route is added

    @app.exception_handler(HTTPException)
    async def http_problem(_: Request, e: HTTPException) -> JSONResponse:
        return _problem(e.status_code, {401: "Not signed in", 403: "Not allowed", 404: "Not found",
                                        409: "Conflict"}.get(e.status_code, "Error"), e.detail)

    def me(request: Request) -> dict:
        uid = sessions.get(request.cookies.get(COOKIE, ""))
        if uid is None or uid not in users:
            raise HTTPException(401, "sign in first")
        return users[uid]

    def allow(user: dict, action: str) -> None:
        if user["role"] not in PERMISSIONS[action]:
            raise HTTPException(403, f"role {user['role']} may not {action}")

    def found(fn, *args, **kw):
        try:
            return fn(*args, **kw)
        except KeyError as e:
            raise HTTPException(404, str(e).strip("'\"")) from None

    # -- session ------------------------------------------------------------------------------------------------------
    @app.post("/api/auth/login")
    def login(req: LoginRequest, response: Response) -> User:
        u = users.get(req.user)
        if u is None or not secrets.compare_digest(str(u["password"]), req.password):
            raise HTTPException(401, "unknown user or wrong password")
        token = secrets.token_urlsafe(24)
        sessions[token] = u["id"]
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict")
        return _public(u)

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response) -> Ok:
        sessions.pop(request.cookies.get(COOKIE, ""), None)
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.get("/api/auth/users")
    def demo_users() -> list[User]:
        return [_public(u) for u in users.values()]

    @app.get("/api/me")
    def get_me(user: dict = Depends(me)) -> User:
        return _public(user)

    # -- workspace ----------------------------------------------------------------------------------------------------
    @app.get("/api/profile")
    def profile(user: dict = Depends(me)) -> Profile:
        p = ws.profile
        return {"company": p.company, "reporting_year": p.reporting_year,
                "entity_types": sorted({e.type for e in ws.entity_index.entities.values()}),
                "calc_modules": {m: {"params": c.get("params", {}), "planner": c.get("planner", True),
                                     "what_if": c.get("what_if") or {}} for m, c in p.calc_modules.items()},
                "project_kinds": sorted({pr.kind for pr in p.projects if pr.kind}),
                "doc_types": [{"id": t.id, "label": t.label or t.id} for t in p.doc_types],
                # facts whose attribute allows a project assumption (source rule project_override, BP 5.4)
                "assumption_keys": [k for k in ws.facts.find_keys() if ws.facts._rule(k)[1].get("project_override")]}

    @app.get("/api/overview")
    def overview(project: str | None = None, user: dict = Depends(me)) -> Overview:
        cards = [{"trace_id": r["trace_id"], "module": r["module"], "params": json.loads(r["params_json"] or "{}"),
                  "headline": json.loads(r["headline_json"])} for r in ws.traces.reported()]   # company level (rule 6)
        q = "SELECT type, COUNT(*) n FROM issues WHERE status='open'"
        args: list = []
        if project:
            q += " AND id IN (SELECT object_id FROM project_members WHERE project_id=? AND object_kind='issue')"
            args.append(project)
        health = {r["type"]: r["n"] for r in ws.catalog.execute(q + " GROUP BY type", args)}
        stale = len(ws.traces.list(status="stale", project=project if project else False, superseded=False))
        return {"cards": cards, "open_issues": health, "stale_traces": stale}

    # -- projects -----------------------------------------------------------------------------------------------------
    @app.get("/api/projects")
    def projects(kind: str | None = None, status: str | None = None, user: dict = Depends(me)) -> list[Project]:
        q, args = "SELECT id, name, kind, status, period_from, period_to FROM projects WHERE 1=1", []
        for col, v in (("kind", kind), ("status", status)):
            if v:
                q, args = q + f" AND {col}=?", [*args, v]
        return [dict(r) for r in ws.catalog.execute(q + " ORDER BY id", args)]

    @app.get("/api/projects/{pid}")
    def project(pid: str, user: dict = Depends(me)) -> ProjectDetail:
        row = ws.catalog.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if row is None:
            raise HTTPException(404, f"unknown project {pid}")
        counts = {r["object_kind"]: r["n"] for r in ws.catalog.execute(
            "SELECT object_kind, COUNT(*) n FROM project_members WHERE project_id=? AND origin NOT IN "
            "('excluded','suggested') GROUP BY object_kind", (pid,))}
        return {**{k: v for k, v in dict(row).items() if k != "definition_json"},
                "definition": json.loads(row["definition_json"]), "counts": counts,
                "assumptions": ws.facts.project_keys(pid)}

    @app.get("/api/projects/{pid}/members")
    def project_members(pid: str, kind: str | None = None, origin: str | None = None,
                        user: dict = Depends(me)) -> list[Member]:
        q, args = "SELECT * FROM project_members WHERE project_id=?", [pid]
        for col, v in (("object_kind", kind), ("origin", origin)):
            if v:
                q, args = q + f" AND {col}=?", [*args, v]
        return [dict(r) for r in ws.catalog.execute(q + " ORDER BY object_kind, object_id", args)]

    @app.post("/api/projects/preview")
    def project_preview(req: ProjectCreate, user: dict = Depends(me)) -> ProjectPreview:
        """The members a new project's rules would give, before saving (nothing is stored)."""
        from storyteller.projects.create import ProjectError, definition, preview

        raw = req.model_dump(by_alias=True)
        raw["id"], raw["name"] = raw["id"] or "NEW", raw["name"] or "new project"
        try:
            members = preview(ws, definition(raw, ws, new=False))
        except ProjectError as e:
            raise HTTPException(e.status, str(e)) from None
        rows = [{"kind": k, "id": oid, "reason": r} for (k, oid), r in sorted(members.items())]
        return {"documents": [r for r in rows if r["kind"] == "document"],
                "entities": [r for r in rows if r["kind"] == "entity"]}

    @app.post("/api/projects")
    def project_create(req: ProjectCreate, user: dict = Depends(me)) -> ProjectDetail:
        """A new project: appended to the profile (projects.yaml) and written to the catalog with its members."""
        from storyteller.projects.create import ProjectError, create, definition

        allow(user, "project")
        try:
            create(ws, definition(req.model_dump(by_alias=True), ws), user["id"])
        except ProjectError as e:
            raise HTTPException(e.status, str(e)) from None
        return project(req.id.strip(), user)

    def _project_exists(pid: str) -> None:
        if not ws.catalog.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone():
            raise HTTPException(404, f"unknown project {pid}")

    @app.get("/api/projects/{pid}/entities")
    def project_entities(pid: str, user: dict = Depends(me)) -> list[str]:
        """What a project's texts can be about: its entity members, the main entities of its documents, the entities
        those link to, and the entities of types that belong to no project (the chat's scope uses the same list)."""
        from storyteller.chat.context import project_entities

        return found(project_entities, ws, pid)

    @app.post("/api/projects/{pid}/members")
    def member_add(pid: str, req: MemberRequest, user: dict = Depends(me)) -> Ok:
        """Manual membership with a reason (plan 3.8), audited."""
        from storyteller.facts.store import audit
        from storyteller.projects.index import add_member

        allow(user, "project")
        _project_exists(pid)
        try:
            with ws.catalog:
                add_member(ws.catalog, pid, req.kind, req.object_id, req.reason, user["id"])
                audit(ws.catalog, user["id"], "project.member_added", req.kind, req.object_id, pid, reason=req.reason)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        return {"ok": True}

    @app.delete("/api/projects/{pid}/members/{kind}/{object_id:path}")
    def member_remove(pid: str, kind: str, object_id: str, req: ReasonRequest, user: dict = Depends(me)) -> Ok:
        """Removal is stored as an exclusion, so recomputing rules or derived memberships does not re-add it."""
        from storyteller.facts.store import audit
        from storyteller.projects.index import exclude_member

        allow(user, "project")
        _project_exists(pid)
        try:
            with ws.catalog:
                exclude_member(ws.catalog, pid, kind, object_id, req.reason, user["id"])
                audit(ws.catalog, user["id"], "project.member_removed", kind, object_id, pid, reason=req.reason)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        return {"ok": True}

    @app.post("/api/projects/{pid}/members/{kind}/{object_id:path}/confirm")
    def confirm_suggestion(pid: str, kind: str, object_id: str, req: ReasonRequest | None = None,
                           user: dict = Depends(me)) -> Ok:
        from storyteller.projects.suggest import confirm

        allow(user, "project")
        found(confirm, ws.catalog, pid, kind, object_id, user["id"], req.reason if req else "")
        return {"ok": True}

    @app.post("/api/projects/{pid}/members/{kind}/{object_id:path}/reject")
    def reject_suggestion(pid: str, kind: str, object_id: str, req: ReasonRequest, user: dict = Depends(me)) -> Ok:
        from storyteller.projects.suggest import reject

        allow(user, "project")
        try:
            found(reject, ws.catalog, pid, kind, object_id, user["id"], req.reason)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        return {"ok": True}

    # -- documents and entities -----------------------------------------------------------------------------------------
    @app.get("/api/documents")
    def documents(type: str | None = None, status: str | None = None, entity: str | None = None,
                  project: str | None = None, user: dict = Depends(me)) -> list[Document]:
        q = ("SELECT id, doc_type, title, doc_date, version, valid_until, main_entity, status, status_reason, "
             "superseded_by FROM documents WHERE 1=1")
        args: list = []
        for col, v in (("doc_type", type), ("status", status)):
            if v:
                q, args = q + f" AND {col}=?", [*args, v]
        if entity:
            q, args = q + " AND id IN (SELECT doc_id FROM doc_entities WHERE entity_id=?)", [*args, entity]
        if project:
            q += (" AND id IN (SELECT object_id FROM project_members WHERE project_id=? AND object_kind='document' "
                  "AND origin NOT IN ('excluded','suggested'))")
            args.append(project)
        return [dict(r) for r in ws.catalog.execute(q + " ORDER BY id", args)]

    @app.get("/api/documents/{doc_id:path}")
    def document(doc_id: str, user: dict = Depends(me)) -> DocumentDetail:
        row = ws.catalog.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if row is None:
            raise HTTPException(404, f"unknown document {doc_id}")
        facts = [{"key": r["key"], "value": r["value"], "unit": r["unit"], "locator": r["locator"]}
                 for r in ws.catalog.execute("SELECT * FROM facts WHERE doc_id=? ORDER BY key", (doc_id,))]
        projects_ = [dict(r) for r in ws.catalog.execute(
            "SELECT project_id, origin, reason FROM project_members WHERE object_kind='document' AND object_id=?",
            (doc_id,))]
        return {**{k: v for k, v in dict(row).items() if k != "content_hash"}, "facts": facts, "projects": projects_,
                "find_claims": row["doc_type"] in ws.claim_finder.doc_types()}

    # -- fact suggestions (document page "Find facts") -------------------------------------------------------------------
    from storyteller.facts.suggest import SuggestionError

    @app.get("/api/fact-suggestions")
    def fact_suggestions(doc: str, user: dict = Depends(me)) -> list[FactSuggestion]:
        return found(ws.suggestions.list, doc)

    @app.post("/api/fact-suggestions")
    def fact_suggestions_find(req: FindFactsRequest, user: dict = Depends(me)) -> list[FactSuggestion]:
        """The model proposes figures the document states beyond the profile's rules (verified quotes only)."""
        allow(user, "override")
        try:
            return found(ws.suggestions.find, req.doc_id, user["id"])
        except SuggestionError as e:
            raise HTTPException(422, str(e)) from None

    @app.post("/api/fact-suggestions/{sid}/{decision}")
    def fact_suggestion_decide(sid: int, decision: Literal["accept", "rule", "reject"], req: ReasonRequest,
                               user: dict = Depends(me)) -> FactSuggestionResult:
        """accept: a fact of this document; rule: an attribute for every document of the type (profile right);
        reject. Each with a reason (optional for reject), audited."""
        allow(user, "profile" if decision == "rule" else "override")
        try:
            if decision == "accept":
                s, n = found(ws.suggestions.accept, sid, req.reason, user["id"]), 1
            elif decision == "rule":
                s, n = found(ws.suggestions.make_rule, sid, req.reason, user["id"])
            else:
                s, n = found(ws.suggestions.reject, sid, req.reason, user["id"]), 0
        except SuggestionError as e:
            raise HTTPException(409 if "already" in str(e) else 422, str(e)) from None
        if not n:
            return {"suggestion": s, "facts_added": 0, "stale": []}
        stale = _refresh_facts()
        ws.refresh_issues()             # a value that disagrees with the one in use is a data issue now
        attr = s["key"] if decision == "accept" else ".".join([s["key"].split(".")[0], "*", *s["key"].split(".")[2:]])
        issues = [r["id"] for r in ws.catalog.execute(
            "SELECT id, fact_key FROM issues WHERE status='open' AND type IN ('conflict', 'plausibility')")
            if r["fact_key"] and fnmatch.fnmatchcase(r["fact_key"], attr)]
        return {"suggestion": s, "facts_added": n, "stale": stale, "issues": issues}

    # -- claim suggestions (document page "Find claims", outgoing material) ----------------------------------------------
    @app.get("/api/claim-suggestions")
    def claim_suggestions(doc: str, user: dict = Depends(me)) -> list[ClaimSuggestion]:
        return found(ws.claim_finder.list, doc)

    @app.post("/api/claim-suggestions")
    def claim_suggestions_find(req: FindFactsRequest, user: dict = Depends(me)) -> list[ClaimSuggestion]:
        """The model names the sentences of outgoing material that make a claim (verified quotes only)."""
        allow(user, "narrative")
        try:
            return found(ws.claim_finder.find, req.doc_id, user["id"])
        except SuggestionError as e:
            raise HTTPException(422, str(e)) from None

    @app.post("/api/claim-suggestions/{sid}/{decision}")
    def claim_suggestion_decide(sid: int, decision: Literal["propose", "link", "reject"], req: ReasonRequest,
                                user: dict = Depends(me)) -> ClaimSuggestion:
        """propose: a new pending claim in the register; link: the sentence uses the matched registered claim;
        reject: not a claim. Each with a reason (optional for reject), audited."""
        allow(user, "narrative")
        fn = {"propose": ws.claim_finder.propose, "link": ws.claim_finder.link, "reject": ws.claim_finder.reject}
        try:
            return found(fn[decision], sid, req.reason, user["id"])
        except SuggestionError as e:
            raise HTTPException(409 if "already" in str(e) else 422, str(e)) from None

    @app.get("/api/entities")
    def entities(type: str | None = None, q: str | None = None, user: dict = Depends(me)) -> list[Entity]:
        out = []
        for e in sorted(ws.entity_index.entities.values(), key=lambda e: (e.type, e.id)):
            if type and e.type != type:
                continue
            if q and q.lower() not in f"{e.id} {e.name} {' '.join(e.aliases)}".lower():
                continue
            out.append({"id": e.id, "type": e.type, "name": e.name, "aliases": sorted(e.aliases), "attrs": e.attrs})
        return out

    @app.get("/api/entities/{eid}")
    def entity(eid: str, user: dict = Depends(me)) -> EntityDetail:
        from storyteller.facts.extract import entity_of

        e = ws.entity_index.entities.get(eid)
        if e is None:
            raise HTTPException(404, f"unknown entity {eid}")
        docs = [dict(r) for r in ws.catalog.execute("SELECT doc_id, role, mentions FROM doc_entities WHERE entity_id=? "
                                                    "ORDER BY role, doc_id", (eid,))]
        traces = [r["trace_id"] for r in ws.traces.list() if eid in (r["params_json"] or "")]
        return {"id": e.id, "type": e.type, "name": e.name, "aliases": sorted(e.aliases), "attrs": e.attrs,
                "relations": [{"relation": r, "target": t} for s, r, t in sorted(ws.entity_index.relations) if s == eid],
                "documents": docs, "facts": [k for k in ws.facts.find_keys() if entity_of(k) == eid], "traces": traces,
                "projects": [r["project_id"] for r in ws.catalog.execute(
                    "SELECT project_id FROM project_members WHERE object_kind='entity' AND object_id=?", (eid,))]}

    # -- facts and issues -----------------------------------------------------------------------------------------------
    @app.get("/api/facts")
    def facts(project: str | None = None, entity: str | None = None, user: dict = Depends(me)) -> list[FactRow]:
        """Every fact key with its value in use. With a project: the project's facts (members and project assumptions),
        resolved with its assumptions; without: the company-level facts."""
        from storyteller.facts.extract import entity_of
        from storyteller.facts.labels import fact_label

        if project:
            _project_exists(project)
        projects_of: dict[str, list[str]] = {}
        for pid, key in ws.catalog.execute("SELECT project_id, object_id FROM project_members WHERE object_kind='fact' "
                                           "AND origin NOT IN ('excluded','suggested') ORDER BY project_id"):
            projects_of.setdefault(key, []).append(pid)
        issue_q = "SELECT id, fact_key FROM issues WHERE status='open' AND fact_key IS NOT NULL AND "
        issue_q += "(project_id IS NULL OR project_id=?)" if project else "project_id IS NULL"
        open_issues: dict[str, list[str]] = {}
        for iid, fk in ws.catalog.execute(issue_q + " ORDER BY severity, id", (project,) if project else ()):
            open_issues.setdefault(fk.partition("|")[0], []).append(iid)
        if project:
            keys = sorted({k for k, ps in projects_of.items() if project in ps} | set(ws.facts.project_keys(project)))
        else:
            keys = ws.facts.find_keys()
        idx = ws.entity_index
        name = lambda e: idx.entities[e].name if e in idx.entities else e
        out = []
        for key in keys:
            if entity and entity_of(key) != entity:
                continue
            r = ws.facts.get(key, project=project)
            if r is None:
                continue
            q = r.qualifiers.compact()
            w = r.winner
            bad = r.implausible[0][1] if r.implausible and r.implausible[0][0] is w else None
            out.append({
                "key": key, "label": fact_label(key, ws.profile.root, name), "category": key.split(".")[0],
                "entity_id": entity_of(key), "value": str(r.value), "unit": r.unit, "is_text": r.is_text,
                "basis": q.get("basis"), "period": q.get("period"), "qualifiers": q, "rule": r.rule,
                "source": w.doc_id, "locator": w.locator, "extracted_by": w.extracted_by,
                "sources": len(r.evidence), "alternatives": len(r.alternatives), "conflicts": len(r.conflicts),
                "implausible": bad, "project": r.project, "projects": projects_of.get(key, []),
                "issues": open_issues.get(key, []),
            })
        return out

    @app.get("/api/facts/{key:path}")
    def fact(key: str, project: str | None = None, user: dict = Depends(me)) -> EvidenceFact:
        r = ws.facts.get(key, project=project)
        if r is None:
            raise HTTPException(404, f"no fact {key}")
        return {"key": key, "value": str(r.value), "unit": r.unit, "rule": r.rule, "project": r.project,
                "qualifiers": r.qualifiers.compact(), "evidence": [e.model_dump(mode="json") for e in r.evidence],
                "alternatives": [a.model_dump(mode="json") for a in r.alternatives],
                "conflicts": [{"value": f.value, "unit": f.unit, "source": f.doc_id} for f in r.conflicts]}

    def _dependents() -> dict[str, set[str]]:
        """fact key (without its filter) -> current and stale traces that use it (calc_inputs, BP 4c)."""
        current = {r["trace_id"] for r in ws.traces.list(status="current")} | \
            {r["trace_id"] for r in ws.traces.list(status="stale")}
        out: dict[str, set[str]] = {}
        for r in ws.store.execute("SELECT trace_id, fact_key FROM calc_inputs"):
            if r["trace_id"] in current:
                out.setdefault(r["fact_key"].partition("|")[0], set()).add(r["trace_id"])
        return out

    @app.get("/api/issues")
    def issues(type: str | None = None, status: str | None = "open", entity: str | None = None,
               project: str | None = None, user: dict = Depends(me)) -> list[Issue]:
        from storyteller.facts.issues import issues_for

        deps = _dependents()
        reported = {r["trace_id"] for r in ws.traces.reported()}
        out = []
        for r in issues_for(ws.catalog, entity=entity, status=status, type=type, project=project):
            used = deps.get(r["fact_key"] or "", set())
            out.append({**dict(r), "impact": len(used & reported), "dependent_traces": len(used)})
        return out

    @app.get("/api/issues/{iid:path}")
    def issue(iid: str, user: dict = Depends(me)) -> IssueDetail:
        row = ws.catalog.execute("SELECT * FROM issues WHERE id=?", (iid,)).fetchone()
        if row is None:
            raise HTTPException(404, f"unknown issue {iid}")
        used = sorted(_dependents().get(row["fact_key"] or "", set()))
        return {**dict(row), "affected_traces": [_row(ws.traces.get_row(t)) for t in used]}

    @app.post("/api/issues/{iid:path}/resolve")
    def issue_resolve(iid: str, req: ResolveRequest, user: dict = Depends(me)) -> IssueRow:
        from storyteller.facts.issues import resolve_issue

        allow(user, "override")
        try:
            found(resolve_issue, ws.catalog, iid, req.resolution, user["id"])
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        return dict(ws.catalog.execute("SELECT * FROM issues WHERE id=?", (iid,)).fetchone())

    def _refresh_facts() -> list[str]:
        """Drop cached fact views after a manual change and mark traces whose inputs changed as stale."""
        from storyteller.workspace import _DERIVED

        for name in _DERIVED:
            ws.__dict__.pop(name, None)
        stale = ws.traces.mark_stale(ws.runner.current_hash)
        ws.requests.sync()          # data requests whose value is there now are answered
        return stale

    @app.post("/api/facts/{key:path}/override")
    def fact_override(key: str, req: OverrideRequest, user: dict = Depends(me)) -> OverrideResult:
        """A human decision on a value (plan 0 rule 3): a company-level override, or a project assumption."""
        from storyteller.facts.store import add_manual_fact

        allow(user, "assumption" if req.project else "override")
        from storyteller.facts.extract import Fact, entity_of

        if req.project and not ws.catalog.execute("SELECT 1 FROM projects WHERE id=?", (req.project,)).fetchone():
            raise HTTPException(404, f"unknown project {req.project}")
        if req.project and not ws.facts._rule(key)[1].get("project_override"):
            raise HTTPException(422, f"the profile does not allow project assumptions for {key} (project_override)")
        # an implausible manual value would rank below the sources and silently change nothing: refuse it instead
        current = ws.facts.get(key, project=req.project)
        probe = Fact(key, req.value, req.unit or (current.unit if current else None), False, "", None, req.reason,
                     "manual", {}, entity_of(key), 1.0, req.project)
        try:
            diag = ws.facts.plausibility(probe)
        except ArithmeticError:
            diag = None      # a text value: no range
        if diag:
            raise HTTPException(422, f"implausible value: {diag}")
        try:
            add_manual_fact(ws.catalog, key, req.value, req.unit or (current.unit if current else None), req.reason,
                            user["id"], project=req.project)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        stale = _refresh_facts()
        return {"fact": fact(key, project=req.project, user=user), "stale": stale}

    @app.delete("/api/facts/{key:path}/override")
    def fact_override_remove(key: str, req: RemoveOverrideRequest, user: dict = Depends(me)) -> StaleResult:
        from storyteller.facts.store import remove_manual_fact

        allow(user, "assumption" if req.project else "override")
        if not req.reason.strip():
            raise HTTPException(422, "a reason is required")
        if not remove_manual_fact(ws.catalog, key, req.reason, user["id"], project=req.project):
            raise HTTPException(404, f"no manual value for {key}")
        return {"stale": _refresh_facts()}

    # -- calculations -------------------------------------------------------------------------------------------------
    def _row(r) -> dict:
        return {"trace_id": r["trace_id"], "module": r["module"], "module_version": r["module_version"],
                "params": json.loads(r["params_json"] or "{}"), "headline": json.loads(r["headline_json"]),
                "period": r["period"], "scope": r["scope"], "scenario": r["scenario"], "project": r["project_id"],
                "status": r["status"], "created_at": r["created_at"], "superseded_by": r["superseded_by"]}

    @app.get("/api/calcs")
    def calcs(module: str | None = None, status: str | None = None, scenario: str | None = None,
              project: str | None = None, user: dict = Depends(me)) -> list[TraceRow]:
        return [_row(r) for r in ws.traces.list(module=module, status=status, scenario=scenario,
                                                project=project if project else False)]

    @app.get("/api/calcs/compare")
    def compare(a: str, b: str, user: dict = Depends(me)) -> Comparison:
        from storyteller.chat.book import resolver_for

        res = resolver_for(ws)
        row = ws.traces.get_row(a)
        if row is None or ws.traces.get_row(b) is None:
            raise HTTPException(404, "unknown trace")
        out = []
        for h in json.loads(row["headline_json"]).values():
            try:
                d = res.resolve(f"{{{{{a}>{b}::{h['id']}}}}}")
            except MarkerError as e:
                out.append({"step_id": h["id"], "error": str(e)})
                continue
            out.append({"step_id": h["id"], "label": d.label, "change": str(d.value), "unit": d.unit,
                        "qualifiers": d.qualifiers, "marker": d.marker})
        return {"a": a, "b": b, "steps": out}

    def _input_label(key: str) -> str:
        from storyteller.facts.labels import fact_label

        idx = ws.entity_index
        return fact_label(key, ws.profile.root, lambda e: idx.entities[e].name if e in idx.entities else e)

    def _changed(trace_id: str) -> list[dict]:
        return ws.runner.changed_inputs(trace_id, _input_label)

    @app.get("/api/calcs/stale-summary")
    def stale_summary(project: str | None = None, user: dict = Depends(me)) -> StaleSummary:
        """What changed since the stale traces of a project (or of all scopes) ran, grouped by input."""
        rows = ws.traces.list(status="stale", project=project if project else False, superseded=False)
        groups: dict[tuple, dict] = {}
        unchanged = 0
        company_keys: set[str] = set()
        for r in rows:
            changes = _changed(r["trace_id"])
            unchanged += not changes
            for c in changes:
                # one row per input and current value; the value used comes from any trace that recorded it
                v = c["now"] or c["before"] or {}
                g = groups.setdefault(
                    (c["fact_key"], json.dumps(c["now"])),
                    {**{k: c[k] for k in ("fact_key", "label", "what", "before", "now")},
                     "scope": "project" if v.get("project") else "company", "traces": 0, "used": 0})
                if g["before"] is None and c["before"] is not None:
                    g["before"], g["what"] = c["before"], c["what"]
                g["traces"] += 1
                g["used"] += c["used"]
                if g["scope"] == "company":
                    company_keys.add(c["fact_key"])
        company_stale = 0
        if project and company_keys:
            company_stale = sum(1 for r in ws.traces.list(status="stale", project=None, superseded=False)
                                if any(i["fact_key"] in company_keys for i in ws.traces.inputs_of(r["trace_id"])))
        changes = sorted(groups.values(), key=lambda g: (-g["traces"], g["label"]))
        return {"stale": len(rows), "changes": changes, "unchanged": unchanged, "company_stale": company_stale}

    def _trace(trace_id: str):
        if ws.traces.get_row(trace_id) is None:
            raise HTTPException(404, f"unknown trace {trace_id}")
        return ws.traces.load(trace_id)

    @app.get("/api/calcs/{trace_id}")
    def calc(trace_id: str, user: dict = Depends(me)) -> TraceDetail:
        t = _trace(trace_id)
        row = ws.traces.get_row(trace_id)
        return {**_row(row), "trace": json.loads(t.to_json()),
                "inputs": [{k: r[k] for k in ("trace_id", "fact_key", "fact_project_id", "evidence_source",
                                              "value_hash")} for r in ws.traces.inputs_of(trace_id)],
                "changed_inputs": _changed(trace_id) if row["status"] == "stale" else []}

    @app.get("/api/calcs/{trace_id}/explain")
    def explain(trace_id: str, step: str | None = None, max_depth: int = 4, user: dict = Depends(me)) -> Explanation:
        t = _trace(trace_id)
        steps = [step] if step else [h["id"] for h in json.loads(ws.traces.get_row(trace_id)["headline_json"]).values()]
        try:
            return {"trace_id": trace_id, "frame": t.qualifiers.describe(),
                    "explanations": {s: t.explain(s, max_depth=max_depth) for s in steps}}
        except KeyError as e:
            raise HTTPException(404, f"unknown step {e}") from None

    @app.get("/api/calcs/{trace_id}/graph", response_class=HTMLResponse)
    def graph(trace_id: str, root: str | None = None, user: dict = Depends(me)) -> str:
        from storyteller.tracecalc import graph as g

        return g.to_html(_trace(trace_id), root=root)

    @app.post("/api/calc/run")
    def calc_run(req: CalcRunRequest, user: dict = Depends(me)) -> CalcRunResult:
        from storyteller.calc.api import CalcError

        allow(user, "calc")
        if req.module not in ws.profile.calc_modules:
            raise HTTPException(404, f"unknown module {req.module}")
        try:
            r = ws.runner.run(req.module, req.params, project=req.project, run=f"api:{user['id']}")
        except CalcError as e:
            return _problem(422, "Calculation not possible", str(e))  # type: ignore[return-value]
        return {**_row(ws.traces.get_row(r.trace_id)), "reused": r.reused}

    def input_label(binding: str) -> str:
        """A readable label for an input binding; a curve or group ('sfoc@*', 'voyage_mgo_t@*') reads as 'all'."""
        from storyteller.facts.labels import fact_label

        idx = ws.entity_index
        key = binding.partition("|")[0].replace("@*", "@all")
        text = fact_label(key, ws.profile.root, lambda e: idx.entities[e].name if e in idx.entities else e)
        return " ".join(text.replace("all%", "all").split())

    @app.post("/api/calc/check")
    def calc_check(req: CalcRunRequest, user: dict = Depends(me)) -> CalcCheck:
        """Which inputs a run would use and which have no value, without running; for a missing input, the document
        types that would state it, who could be asked and the open requests."""
        from storyteller.facts.sources import suggest_sources

        if req.module not in ws.profile.calc_modules:
            raise HTTPException(404, f"unknown module {req.module}")
        if req.project and not ws.catalog.execute("SELECT 1 FROM projects WHERE id=?", (req.project,)).fetchone():
            raise HTTPException(404, f"unknown project {req.project}")
        params, error, rows = ws.runner.check(req.module, req.params, req.project)
        by_person = {u["person"]: u["id"] for u in users.values() if u.get("person")}
        docs: dict[str, Any] = {}

        def source(doc_id: str) -> dict:
            if doc_id not in docs:
                r = ws.catalog.execute("SELECT title, author FROM documents WHERE id=?", (doc_id,)).fetchone()
                docs[doc_id] = {"doc_id": doc_id, "title": r["title"] if r else None, "author": r["author"] if r else None}
            return docs[doc_id]

        inputs = []
        for r in rows:
            key = r.binding.partition("|")[0]
            label = input_label(r.binding)
            one = r.values[0] if len(r.values) == 1 and "*" not in key else None
            row: dict[str, Any] = {
                "name": r.name, "fact_key": r.binding, "label": label, "status": r.status, "optional": r.optional,
                "value": (str(one.value) if one else (f"{len(r.values)} values" if r.values else None)),
                "unit": (one.unit if one else (r.values[0].unit if r.values else None)), "count": len(r.values),
                "project_value": any(s.project for s in r.values),
                "sources": [source(d) for d in sorted({e.source for s in r.values for e in s.evidence if e.source})],
                "requests": ws.requests.list(status="open", project=req.project, fact_key=r.binding)
                if req.project else [q for q in ws.requests.list(status="open", fact_key=r.binding)
                                     if q["project_id"] is None]}
            if r.status != "found":
                hints = suggest_sources(ws, r.binding, req.project)
                row["doc_types"] = [vars(h) for h in hints.doc_types]
                row["recipients"] = [{**vars(h), **({"user": by_person[h.id]} if h.id in by_person else {})}
                                     for h in hints.recipients]
            inputs.append(row)
        return {"module": req.module, "params": {k: (str(v) if not isinstance(v, (list, str)) else v)
                                                  for k, v in params.items()},
                "project": req.project, "param_error": error,
                "ready": error is None and all(i["status"] != "missing" for i in inputs), "inputs": inputs}

    # -- data requests ------------------------------------------------------------------------------------------------
    @app.get("/api/requests")
    def requests_list(view: Literal["asked_of", "asked_by", "all"] = "asked_of", status: str | None = None,
                      project: str | None = None, user: dict = Depends(me)) -> list[DataRequest]:
        """Requests for missing values: asked of me (me, or the person I am in the documents), asked by me, or all."""
        return ws.requests.list(asked_by=user["id"] if view == "asked_by" else None,
                                asked_of=(user["id"], user.get("person")) if view == "asked_of" else None,
                                status=status or None, project=project or None)

    @app.post("/api/requests")
    def request_create(req: DataRequestCreate, user: dict = Depends(me)) -> DataRequest:
        from storyteller.facts.requests import RequestError

        allow(user, "request")
        if req.project and not ws.catalog.execute("SELECT 1 FROM projects WHERE id=?", (req.project,)).fetchone():
            raise HTTPException(404, f"unknown project {req.project}")
        if req.module and req.module not in ws.profile.calc_modules:
            raise HTTPException(404, f"unknown module {req.module}")
        name = req.recipient_name.strip()
        if req.recipient_kind == "user":
            if req.recipient_id not in users:
                raise HTTPException(404, f"unknown user {req.recipient_id}")
            name = users[req.recipient_id]["name"]
        elif req.recipient_kind == "entity":
            e = ws.entity_index.entities.get(req.recipient_id or "")
            if e is None:
                raise HTTPException(404, f"unknown entity {req.recipient_id}")
            name = e.name or e.id
        label = input_label(req.fact_key)
        try:
            return ws.requests.create(fact_key=req.fact_key, label=label, project=req.project, module=req.module,
                                      params=req.params, recipient_kind=req.recipient_kind,
                                      recipient_id=req.recipient_id, recipient_name=name, message=req.message,
                                      due_date=req.due_date, user=user["id"])
        except RequestError as e:
            raise HTTPException(e.status, str(e)) from None

    @app.post("/api/requests/{rid}/cancel")
    def request_cancel(rid: int, req: ReasonRequest, user: dict = Depends(me)) -> DataRequest:
        from storyteller.facts.requests import RequestError

        r = found(ws.requests.get, rid)
        if r["requested_by"] != user["id"] and user["role"] not in PERMISSIONS["override"]:
            raise HTTPException(403, "only the person who asked, or an analyst or head, may cancel a request")
        try:
            return ws.requests.cancel(rid, req.reason, user["id"])
        except RequestError as e:
            raise HTTPException(e.status, str(e)) from None

    @app.post("/api/calcs/recompute")
    def recompute(req: RecomputeRequest, user: dict = Depends(me)) -> RecomputeResult:
        """Re-run stale traces with the current facts; the old traces stay stored (and stale) for comparison."""
        from storyteller.calc.api import CalcError

        allow(user, "calc")
        rows = ws.traces.list(status="stale", project=req.project or False, superseded=False)
        if req.trace_ids:
            rows = [r for r in rows if r["trace_id"] in set(req.trace_ids)]
        done, failed = [], []
        for r in rows:
            try:
                new = ws.runner.run(r["module"], json.loads(r["params_json"] or "{}"), project=r["project_id"],
                                    scenario=r["scenario"], run=f"recompute:{user['id']}")
                done.append({"old": r["trace_id"], "new": new.trace_id})
            except CalcError as e:
                failed.append({"old": r["trace_id"], "error": str(e)})
        # a re-run with the same inputs reuses the stored trace (e.g. after an override was removed): current again
        for d in done:
            if d["new"] != d["old"]:
                ws.traces.supersede(d["old"], d["new"])       # no longer counted as needing a recompute
        with ws.store:
            for d in done:
                if d["new"] == d["old"] and all(ws.runner.current_hash(i["fact_key"], ws.traces.get_row(d["old"])["project_id"])
                                                == i["value_hash"] for i in ws.traces.inputs_of(d["old"])):
                    ws.store.execute("UPDATE calc_results SET status='current' WHERE trace_id=?", (d["old"],))
        from storyteller.facts.store import audit

        if done or failed:
            audit(ws.catalog, user["id"], "calc.recompute", "trace", ",".join(d["old"] for d in done) or "-",
                  req.project, recomputed=done, failed=failed)
            ws.catalog.commit()
        return {"recomputed": done, "failed": failed}

    # -- audit log ----------------------------------------------------------------------------------------------------
    def _audit_rows(actor, type, project, from_, to) -> list[dict]:
        q, args = "SELECT * FROM audit WHERE 1=1", []
        for cond, v in (("actor=?", actor), ("action LIKE ?", f"{type}%" if type else None), ("project_id=?", project),
                        ("at>=?", from_), ("at<=?", to)):
            if v:
                q, args = q + f" AND {cond}", [*args, v]
        rows = [dict(r) for r in ws.catalog.execute(q + " ORDER BY id DESC LIMIT 2000", args)]
        return [{**{k: v for k, v in r.items() if k != "details_json"}, "details": json.loads(r["details_json"] or "{}")}
                for r in rows]

    @app.get("/api/audit")
    def audit_log(actor: str | None = None, type: str | None = None, project: str | None = None,
                  from_: str | None = Query(default=None, alias="from"), to: str | None = None,
                  user: dict = Depends(me)) -> list[AuditEntry]:
        return _audit_rows(actor, type, project, from_, to)

    @app.get("/api/audit/export", response_class=Response, responses=_download("text/csv", "The audit log as CSV"))
    def audit_export(actor: str | None = None, type: str | None = None, project: str | None = None,
                     from_: str | None = Query(default=None, alias="from"), to: str | None = None,
                     user: dict = Depends(me)) -> Response:
        import csv
        import io

        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["at", "actor", "action", "object_kind", "object_id", "project_id", "reason", "details"])
        for r in _audit_rows(actor, type, project, from_, to):
            d = r["details"]
            w.writerow([r["at"], r["actor"], r["action"], r["object_kind"], r["object_id"], r["project_id"] or "",
                        d.get("reason") or d.get("resolution") or "", json.dumps(d, ensure_ascii=False)])
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="audit.csv"'})

    # -- evidence (any marker) ------------------------------------------------------------------------------------------
    @app.get("/api/evidence")
    def evidence(marker: str = Query(...), user: dict = Depends(me)) -> EvidenceTarget:
        from storyteller.chat.book import resolver_for

        if marker.startswith("flag:"):
            return _flag(marker)
        if marker.startswith("[") and marker.endswith("]"):
            path, _, loc = marker[1:-1].partition("#")
            row = ws.catalog.execute("SELECT id, title, status, status_reason, doc_date FROM documents WHERE id=?",
                                     (path,)).fetchone()
            if row is None:
                raise HTTPException(404, f"unknown document {path}")
            chunk = ws.catalog.execute("SELECT heading, text FROM chunks WHERE doc_id=? AND heading=? LIMIT 1",
                                       (path, loc)).fetchone() if loc else None
            return {"kind": "document", **dict(row), "locator": loc or None, "passage": chunk["text"] if chunk else None}
        try:
            m = parse(marker)
            r = resolver_for(ws).resolve(marker)
        except MarkerError as e:
            raise HTTPException(404, str(e).strip("'\"")) from None
        out: dict[str, Any] = {"kind": r.kind, **r.model_dump(mode="json")}
        if m["fact"]:
            key = m["fact"].rpartition("/")[2]
            out["fact"] = fact(key, project=m["fact"].rpartition("/")[0] or None, user=user)
        elif not m["b"]:
            t = ws.traces.load(m["a"])
            sid = m["step"].strip()
            s = t[sid]
            out["step"] = {"id": s.id, "kind": s.kind, "formula": s.formula, "reference": s.legal_ref,
                           "notes": list(s.notes), "evidence": [e.model_dump(mode="json") for e in s.evidence],
                           "alternatives": [a.model_dump(mode="json") for a in s.alternatives],
                           "depends_on": [{"id": d, "label": t[d].label, "marker": f"{{{{{m['a']}::{d}}}}}"}
                                          for d in s.depends_on],
                           "used_by": [{"id": o.id, "label": o.label} for o in t if sid in o.depends_on][:12]}
        return out

    def _flag(marker: str) -> dict:
        owner, _, flag_id = marker[5:].partition("/")
        report = None
        row = ws.chat.con.execute("SELECT done_json FROM turns WHERE id=?", (owner,)).fetchone()
        if row and row["done_json"]:
            report = json.loads(row["done_json"]).get("consistency")
        else:
            try:
                report = ws.narratives.get(owner).get("consistency")
            except KeyError:
                pass
        for f in (report or {}).get("flags", []):
            if f["id"] == flag_id:
                return {"kind": "flag", "owner": owner, **f}
        raise HTTPException(404, f"unknown flag {marker}")

    # -- narratives ---------------------------------------------------------------------------------------------------
    ns = ws.narratives

    @app.get("/api/narratives")
    def narratives(project: str | None = None, user: dict = Depends(me)) -> list[NarrativeRow]:
        """With sentence-flag counts and, for approved narratives, whether their data changed (plan 3.5)."""
        out = []
        for row in ns.list(project):
            n = ns.get(row["id"])
            flags = (n["consistency"] or {}).get("flags", [])
            overridden = {o["flag_id"] for o in n["overrides"] or []}
            out.append({**row, "flags_open": sum(1 for f in flags if f["id"] not in overridden and not f.get("override")),
                        "flags_overridden": sum(1 for f in flags if f["id"] in overridden or f.get("override")),
                        "outdated": bool(ns.outdated(row["id"])) if row["status"] == "approved" else False,
                        "approved_at": n["approved_at"], "approved_by": n["approved_by"]})
        return out

    @app.get("/api/narrative-templates")
    def narrative_templates(audience: str | None = None, user: dict = Depends(me)) -> list[NarrativeTemplateOut]:
        """Templates from the company profile (narrative_templates.yaml), with entity names."""
        index = ws.entity_index.entities
        return [{**t.model_dump(), "entities": [{"id": e, "name": index[e].name if e in index else None,
                                                 "type": index[e].type if e in index else None} for e in t.entities]}
                for t in ws.profile.narrative_templates if not audience or t.audience == audience]

    @app.post("/api/narratives")
    def narrative_create(req: NarrativeCreate, user: dict = Depends(me)) -> Narrative:
        allow(user, "narrative")
        try:
            return ns.create(req.request, req.audience, req.project, user["id"], template=req.template,
                             entities=req.entities, length=req.length, language=req.language)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None

    @app.get("/api/narratives/{nid}")
    def narrative(nid: str, user: dict = Depends(me)) -> Narrative:
        n = found(ns.get, nid)
        written = ("drafted", "in_review", "changes_requested", "approved")
        return {**n, "outdated": ns.outdated(nid) if n["status"] in written else []}

    @app.delete("/api/narratives/{nid}")
    def narrative_remove(nid: str, req: ReasonRequest, user: dict = Depends(me)) -> Ok:
        """Remove a narrative from lists, with a reason (audited). An approved narrative needs the approve right."""
        n = found(ns.get, nid)
        allow(user, "approve" if n["status"] == "approved" else "narrative")
        try:
            ns.remove(nid, req.reason, user["id"])
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        return {"ok": True}

    @app.post("/api/narratives/{nid}/plan")
    def narrative_plan(nid: str, user: dict = Depends(me)) -> Narrative:
        allow(user, "narrative")
        return found(ns.plan, nid)

    @app.put("/api/narratives/{nid}/plan")
    def narrative_plan_update(nid: str, req: PlanUpdate, user: dict = Depends(me)) -> Narrative:
        allow(user, "narrative")
        return found(ns.update_plan, nid, req.statements, user["id"])

    @app.post("/api/narratives/{nid}/draft", response_class=_EventStream, responses=_events(NarrativeDraftEvent))
    def narrative_draft(nid: str, user: dict = Depends(me)) -> StreamingResponse:
        allow(user, "narrative")
        found(ns.get, nid)

        def events() -> Iterator[dict]:
            out: list[dict] = []
            n = ns.draft(nid, progress=lambda ev, data=None: out.append({"type": ev, **(data or {})}))
            yield from (e for e in out if e["type"] != "done")
            yield {"type": "done", "narrative": n, "consistency_ok": (n["consistency"] or {}).get("ok", True),
                   "consistency": n["consistency"]}

        return _stream(events())

    @app.post("/api/narratives/{nid}/comments")
    def narrative_comment(nid: str, req: CommentRequest, user: dict = Depends(me)) -> Narrative:
        allow(user, "narrative")
        return found(ns.comment, nid, req.text, user["id"])

    @app.post("/api/narratives/{nid}/submit")
    def narrative_submit(nid: str, req: ReasonRequest, user: dict = Depends(me)) -> Narrative:
        """Submit a draft for review (optional note); the approver then approves it or requests changes."""
        from storyteller.writer.narrative import ReviewError

        allow(user, "narrative")
        try:
            return found(ns.submit, nid, req.reason, user["id"])
        except ReviewError as e:
            raise HTTPException(409, str(e)) from None

    @app.post("/api/narratives/{nid}/request-changes")
    def narrative_request_changes(nid: str, req: ReasonRequest, user: dict = Depends(me)) -> Narrative:
        """Send a narrative in review back to the writer, saying what should change (required)."""
        from storyteller.writer.narrative import ReviewError

        allow(user, "approve")
        try:
            return found(ns.request_changes, nid, req.reason, user["id"])
        except ReviewError as e:
            raise HTTPException(422 if "what should change" in str(e) else 409, str(e)) from None

    @app.post("/api/narratives/{nid}/approve")
    def narrative_approve(nid: str, req: ApproveRequest, user: dict = Depends(me)) -> Narrative:
        from storyteller.writer.narrative import ApprovalBlocked, ReviewError

        allow(user, "approve")
        try:
            return found(ns.approve, nid, req.consistency_overrides, user["id"])
        except ReviewError as e:
            raise HTTPException(409, str(e)) from None
        except ApprovalBlocked as e:
            return _problem(409, "Open sentence flags", {"open_flags": e.open_flags})  # type: ignore[return-value]

    @app.get("/api/narratives/{nid}/export", response_class=Response,
             responses=_download("application/pdf", "The narrative as PDF"))
    def narrative_export(nid: str, format: str = "pdf", user: dict = Depends(me)) -> Response:
        if format != "pdf":
            raise HTTPException(422, "only format=pdf is supported")
        pdf = found(ns.export_pdf, nid)
        return Response(pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="narrative_{nid}.pdf"'})

    # -- chat ---------------------------------------------------------------------------------------------------------
    @app.get("/api/conversations")
    def conversations(project: str | None = None, user: dict = Depends(me)) -> list[Conversation]:
        return ws.chat.list(user["id"], project)

    @app.post("/api/conversations")
    def conversation_create(req: ConversationCreate, user: dict = Depends(me)) -> ConversationDetail:
        allow(user, "chat")
        return found(ws.chat.create, user["id"], req.project, req.title)

    @app.get("/api/conversations/{cid}")
    def conversation(cid: str, user: dict = Depends(me)) -> ConversationDetail:
        return found(ws.chat.get, cid)

    @app.delete("/api/conversations/{cid}")
    def conversation_delete(cid: str, user: dict = Depends(me)) -> Ok:
        conv = found(ws.chat.get, cid)
        if conv["user"] != user["id"]:
            raise HTTPException(403, "only the owner may delete a conversation")
        ws.chat.delete(cid)
        return {"ok": True}

    @app.post("/api/chat", response_class=_EventStream, responses=_events(ChatEvent))
    def chat(req: ChatRequest, user: dict = Depends(me)) -> StreamingResponse:
        allow(user, "chat")
        if not req.message.strip():
            raise HTTPException(422, "empty message")
        conv = found(ws.chat.get, req.conversation_id)
        if conv["user"] != user["id"]:
            raise HTTPException(403, "this conversation belongs to another user")
        return _stream(ws.chat.send(req.conversation_id, req.message, user=user["id"], focus=req.focus,
                                    run=f"chat:{req.conversation_id}"))

    @app.post("/api/chat/feedback")
    def chat_feedback(req: FeedbackRequest, user: dict = Depends(me)) -> Ok:
        try:
            found(ws.chat.feedback, req.message_id, user["id"], req.kind, req.flag_id, req.comment)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        return {"ok": True}

    @app.get("/api/models")
    def models(user: dict = Depends(me)) -> Models:
        default = ws.settings.ollama.chat_model
        try:
            tags = httpx.get(f"{ws.settings.ollama.host.rstrip('/')}/api/tags", timeout=5).json()
        except Exception as e:  # noqa: BLE001 - the page only needs to know it failed
            return {"models": [default], "default": default, "error": f"Ollama not reachable: {e}"}
        names = [m["name"] for m in tags.get("models", [])
                 if "tools" in m.get("capabilities", ["tools"]) and "embedding" not in m.get("capabilities", [])]
        return {"models": names if default in names else [default, *names], "default": default}

    # -- claims -------------------------------------------------------------------------------------------------------
    @app.get("/api/claims")
    def claims(user: dict = Depends(me)) -> list[Claim]:
        """The register document's claims plus claims the app added, with the latest decision applied."""
        from storyteller.writer.claim_register import ClaimRegister

        uses = ws.claim_finder.uses()
        return [{**c, "documents": uses.get(c["id"], [])} for c in ClaimRegister.claims(ws.entity_index)]

    def _claim(cid: str) -> dict:
        from storyteller.writer.claim_register import ClaimRegister

        for name in ("entity_index", "retriever"):
            ws.__dict__.pop(name, None)
        c = next(c for c in ClaimRegister.claims(ws.entity_index) if c["id"] == cid)
        return {**c, "documents": ws.claim_finder.uses().get(cid, [])}

    @app.post("/api/claims")
    def claim_propose(req: ClaimProposal, user: dict = Depends(me)) -> Claim:
        """Propose a claim (pending until the head of sustainability decides); same wording returns the existing."""
        allow(user, "narrative")
        try:
            cid, _created = ws.claim_register.propose(ws.entity_index, req.text, user["id"], basis=req.basis,
                                                      reason=req.reason)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        return _claim(cid)

    @app.post("/api/claims/{cid}/decision")
    def claim_decide(cid: str, req: ClaimDecision, user: dict = Depends(me)) -> Claim:
        """Approve or reject a claim, with a reason (audited). Stored in the app over the register document."""
        allow(user, "approve")
        try:
            found(ws.claim_register.decide, ws.entity_index, cid, req.status, req.reason, user["id"])
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        ws.refresh_claim_issues()       # approving closes the claim's usage issues; rejecting opens them
        return _claim(cid)

    return app
