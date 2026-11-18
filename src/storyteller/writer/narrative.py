"""Narrative generation (plan 5.7): content plan first, then prose from the bound plan only.

    create -> plan (LLM proposes claims bound to fact references; code checks C1/C2/C4 and the claim guard)
           -> [edit plan] -> draft (LLM writes with {{Fn}} references; citation check, sentence checks,
              claim guard; one repair round; remaining unapproved claims are removed)
           -> approve (soft gate: every remaining sentence flag needs an override with a reason)
           -> export (PDF with an appendix of sources, calculation steps, project assumptions, overrides)
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, create_model

from storyteller.chat.book import build_book, resolver_for
from storyteller.chat.consistency import ConsistencyChecker, ConsistencyReport, Flag, Lexicon, Override, default_checker
from storyteller.chat.facts import FactBook, finalise, problem_lines
from storyteller.chat.markers import MARKER, MarkerError
from storyteller.facts.issues import issues_for
from storyteller.facts.store import audit, now
from storyteller.llm import LLMError, chat_json
from storyteller.writer.answer import format_evidence, load_prompt
from storyteller.writer.claims import ClaimGuard

if TYPE_CHECKING:
    from storyteller.workspace import Workspace

AUDIENCES = {"customer": "Customer", "report": "Annual report / auditor", "management": "Management"}
KINDS = ("value", "comparison", "change", "trend", "share")
# length -> (target words, number of statements in the content plan)
LENGTHS = {"short": (150, "2 to 3"), "medium": (300, "3 to 6"), "long": (600, "5 to 10")}
# entity types a narrative cannot be about: claims are governed by the claim register, people are document authors
NOT_SUBJECTS = {"claim", "person"}

NARRATIVES_SCHEMA = """
CREATE TABLE IF NOT EXISTS narratives (
  id TEXT PRIMARY KEY, request TEXT NOT NULL, audience TEXT NOT NULL, project_id TEXT,
  status TEXT NOT NULL,                 -- created | planned | drafted | in_review | changes_requested | approved
  plan_json TEXT, plan_flags_json TEXT, book_json TEXT, text TEXT, consistency_json TEXT,
  citations_json TEXT, traces_json TEXT, removed_json TEXT, overrides_json TEXT NOT NULL DEFAULT '[]',
  created_by TEXT, created_at TEXT, updated_at TEXT, approved_by TEXT, approved_at TEXT,
  template_id TEXT, entities_json TEXT, length TEXT, language TEXT,
  removed_at TEXT, removed_by TEXT, removed_reason TEXT, claim_check_error TEXT
);
CREATE TABLE IF NOT EXISTS narrative_comments (
  id INTEGER PRIMARY KEY, narrative_id TEXT NOT NULL, user TEXT NOT NULL, at TEXT NOT NULL, text TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'comment'  -- comment | submitted | changes_requested | approved (the review thread)
);
"""


# columns added after the first release (CREATE TABLE IF NOT EXISTS does not add them to older databases)
NARRATIVES_COLUMNS = {"template_id": "TEXT", "entities_json": "TEXT", "length": "TEXT", "language": "TEXT",
                      "removed_at": "TEXT", "removed_by": "TEXT", "removed_reason": "TEXT",
                      "claim_check_error": "TEXT", "submitted_by": "TEXT", "submitted_at": "TEXT"}
NARRATIVE_COMMENTS_COLUMNS = {"kind": "TEXT NOT NULL DEFAULT 'comment'"}
# review (plan 3.5 step 4): a draft is submitted, the approver approves it or asks for changes, the writer reworks it
REVIEWABLE = ("drafted", "changes_requested")


class PlannedStatement(BaseModel):
    """One statement the content plan says the text will make (a figure, comparison, change, trend or share). Called
    a statement, not a claim: claims are the claim register's approved wordings."""

    id: str
    kind: Literal["value", "comparison", "change", "trend", "share"]
    bindings: list[str]
    intent: str


class ReviewError(ValueError):
    """A review step that does not fit the narrative's status (HTTP 409) or lacks a reason (422)."""


class ApprovalBlocked(Exception):
    """Approval refused (HTTP 409): sentence flags without an override."""

    def __init__(self, open_flags: list[dict]):
        super().__init__(f"{len(open_flags)} flag(s) need an override with a reason")
        self.open_flags = open_flags


@dataclass
class _Ctx:
    book: FactBook
    resolver: object
    guard: ClaimGuard
    lexicon: Lexicon


class NarrativeService:
    def __init__(self, ws: Workspace):
        self.ws = ws
        self.con: sqlite3.Connection = ws.app

    # -- storage --------------------------------------------------------------------------------------------
    def get(self, nid: str, *, include_removed: bool = False) -> dict:
        """A narrative; a removed one only with ``include_removed=True`` (it stays stored for the audit trail)."""
        row = self.con.execute("SELECT * FROM narratives WHERE id=?", (nid,)).fetchone()
        if row is None or (row["removed_at"] and not include_removed):
            raise KeyError(nid)
        d = dict(row)
        for k in ("plan", "plan_flags", "book", "consistency", "citations", "traces", "removed", "overrides",
                  "entities"):
            raw = d.pop(f"{k}_json", None)
            d[k] = json.loads(raw) if raw else None
        # plan flags stored before the rename name their statement 'claim'
        d["plan_flags"] = [{**{k: v for k, v in f.items() if k != "claim"}, "statement": f["claim"]}
                           if "claim" in f and "statement" not in f else f for f in d["plan_flags"] or []] \
            if d["plan_flags"] is not None else None
        d["comments"] = [dict(r) for r in self.con.execute(
            "SELECT user, at, text, kind FROM narrative_comments WHERE narrative_id=? ORDER BY id", (nid,))]
        if d["consistency"] and d["status"] != "approved":
            d["consistency"] = self._claims_resolved(d["consistency"])
        return d

    def _claims_resolved(self, consistency: dict) -> dict:
        """Claim flags whose claim the register has approved since the draft are no longer open."""
        idx = self.ws.entity_index
        def approved(f: dict) -> bool:
            e = idx.entities.get((f.get("facts") or [""])[0])
            return f.get("check") == "claim" and e is not None and e.attrs.get("status") == "approved"
        flags = [f for f in consistency.get("flags", []) if not approved(f)]
        return {**consistency, "flags": flags, "ok": consistency.get("ok", True) or not flags}

    def list(self, project: str | None = None) -> list[dict]:
        q, args = ("SELECT id, request, audience, project_id, status, updated_at, template_id FROM narratives "
                   "WHERE removed_at IS NULL"), []
        if project:
            q, args = q + " AND project_id=?", [project]
        return [dict(r) for r in self.con.execute(q + " ORDER BY updated_at DESC", args)]

    def _save(self, nid: str, **fields) -> None:
        plain = ("status", "text", "approved_by", "approved_at", "claim_check_error", "submitted_by", "submitted_at")
        cols = {k if k in plain else f"{k}_json": (v if k in plain else json.dumps(v, default=str))
                for k, v in fields.items()}
        cols["updated_at"] = now()
        with self.con:
            self.con.execute(f"UPDATE narratives SET {', '.join(f'{c}=?' for c in cols)} WHERE id=?",
                             [*cols.values(), nid])

    def create(self, request: str, audience: str | None = None, project: str | None = None,
               user: str = "system", *, template: str | None = None, entities: list[str] | None = None,
               length: str | None = None, language: str | None = None) -> dict:
        """A new request. A template presets audience, entities and length and may fix the scope (plan 3.5)."""
        tpl = None
        if template:
            try:
                tpl = self.ws.profile.narrative_template(template)
            except KeyError:
                raise ValueError(f"unknown template {template}") from None
        audience = audience or (tpl.audience if tpl else "customer")
        if audience not in AUDIENCES:
            raise ValueError(f"audience must be one of {sorted(AUDIENCES)}")
        if tpl and tpl.audience != audience:
            raise ValueError(f"template '{tpl.name}' is for the {tpl.audience} audience, not {audience}")
        if tpl and tpl.scope == "company" and project:
            raise ValueError(f"template '{tpl.name}' is always company level: set the project to none")
        if tpl and tpl.scope == "project" and not project:
            raise ValueError(f"template '{tpl.name}' needs a project")
        entities = list(dict.fromkeys(tpl.entities if entities is None and tpl else entities or []))
        index = self.ws.entity_index.entities
        unknown = [e for e in entities if e not in index]
        if unknown:
            raise ValueError(f"unknown entities: {', '.join(unknown)}")
        wrong = [f"{e} ({index[e].type})" for e in entities if index[e].type in NOT_SUBJECTS]
        if wrong:
            raise ValueError(f"a narrative cannot be about claims or people: {', '.join(wrong)}")
        length = length or (tpl.length if tpl else "medium")
        if length not in LENGTHS:
            raise ValueError(f"length must be one of {list(LENGTHS)}")
        language = language or self.ws.profile.language
        if language != self.ws.profile.language:
            raise ValueError(f"only {self.ws.profile.language} is supported for now")
        nid = uuid.uuid4().hex[:12]
        t = now()
        with self.con:
            self.con.execute("INSERT INTO narratives(id, request, audience, project_id, status, created_by, "
                             "created_at, updated_at, template_id, entities_json, length, language) "
                             "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                             (nid, request, audience, project, "created", user, t, t, tpl.id if tpl else None,
                              json.dumps(entities), length, language))
        if project:
            self._member(project, nid)
        return self.get(nid)

    def _member(self, project: str, nid: str) -> None:
        with self.ws.catalog:
            self.ws.catalog.execute("INSERT OR IGNORE INTO project_members VALUES (?,?,?,?,?,?,?)",
                                    (project, "narrative", nid, "derived", "created in this project", "system", now()))

    # -- context ----------------------------------------------------------------------------------------------
    def _ctx(self, book_markers: list[str] | None = None) -> _Ctx:
        resolver = resolver_for(self.ws)
        book = FactBook()
        for m in book_markers or []:
            try:
                book.add_marker(resolver, m)
            except MarkerError:
                continue
        return _Ctx(book, resolver, ClaimGuard(self.ws.entity_index), Lexicon.load(self.ws.profile.root))

    def _request_text(self, n: dict) -> dict[str, str]:
        """Template guidance, length and entities for the prompts (empty when the request has none)."""
        words, count = LENGTHS[n.get("length") or "medium"]
        tpl_text = ""
        if n.get("template_id"):
            try:
                tpl = self.ws.profile.narrative_template(n["template_id"])
            except KeyError:
                tpl = None      # removed from the profile since: write without it
            if tpl:
                lines = [f"Template: {tpl.name} (the rules below take precedence over this guidance)"]
                if tpl.guidance:
                    lines.append(tpl.guidance.strip())
                if tpl.outline:
                    lines.append("Cover, in this order where the fact references allow:")
                    lines += [f"- {o}" for o in tpl.outline]
                tpl_text = "\n" + "\n".join(lines) + "\n"
        names = []
        idx = self.ws.entity_index
        rels = self.ws.profile.entities.expand_relations
        for eid in n.get("entities") or []:
            e = idx.entities.get(eid)
            if e is None:
                names.append(eid)
                continue
            subjects = [f"{idx.entities[s].name} ({idx.entities[s].type})" for s in idx.subjects_of(eid, rels)]
            names.append(f"{e.name or e.id} ({e.type}" + (f"; covers {', '.join(subjects)}" if subjects else "") + ")")
        return {"template": tpl_text, "words": str(words), "statement_count": count,
                "entities": ", ".join(names) or "(detected from the request)"}

    @staticmethod
    def _claims_text(guard: ClaimGuard) -> str:
        return "\n".join(f"- {cid}: \"{text}\" (basis: {basis})" for cid, text, basis in guard.approved()) or "(none)"

    # -- plan -----------------------------------------------------------------------------------------------------
    def plan(self, nid: str) -> dict:
        from storyteller.orchestrator.pipeline import gather

        n = self.get(nid)
        g = gather(self.ws, n["request"], project=n["project_id"], detect_project=n["project_id"] is None,
                   run=f"narrative:{nid}", entities=n["entities"] or None, narrative=self._planner_context(n))
        book, resolver = build_book(self.ws, g.result.entities, g.result.project, g.runs)
        # a calculation the planner asked for but that could not run is shown, not silently left out
        calc_flags = [{"id": f"p0-calc{i}", "check": "calc", "message": self._calc_message(t.text)}
                      for i, t in enumerate((t for t in g.tools if t.tool == "run_calc" and not t.ok), 1)]
        ctx = _Ctx(book, resolver, ClaimGuard(self.ws.entity_index), Lexicon.load(self.ws.profile.root))
        issues = [i["summary"] for e in g.result.entities for i in issues_for(self.ws.catalog, entity=e)]
        if not book.facts:
            # nothing to bind statements to: say so instead of asking the model for a plan it cannot ground
            self._save(nid, status="planned", plan=[], book=[], plan_flags=[
                {"id": "p0-facts", "check": "facts", "message": self._no_facts_message(g.result.entities)},
                *calc_flags])
            return self.get(nid)
        refs = list(book.facts)
        item = create_model("Statement", id=(str, ...), kind=(Literal[KINDS], ...),
                            bindings=(list[Literal[tuple(refs)]], []), intent=(str, ...))
        schema = create_model("ContentPlan", statements=(list[item], ...))
        prompt = load_prompt("narrative_plan.md").substitute(
            company=self.ws.profile.company, request=n["request"], audience_name=AUDIENCES[n["audience"]],
            audience=load_prompt(f"narrative_{n['audience']}.md").template.strip(),
            facts=book.lines() or "(none)", claims=self._claims_text(ctx.guard),
            issues="\n".join(f"- {i}" for i in issues) or "(none)", evidence=format_evidence(g.result.hits[:5]),
            **self._request_text(n),
        )
        failed = []
        try:
            plan = chat_json(self.ws.llm, [{"role": "user", "content": prompt}], schema)
            statements = [s.model_dump() for s in plan.statements]
        except LLMError as e:
            statements = []
            failed = [{"id": "p0-plan", "check": "plan", "message": f"planning failed: {e}"}]
        flags = failed + calc_flags + self.check_plan(statements, ctx)
        self._save(nid, status="planned", plan=statements, plan_flags=flags, book=list(book.by_marker))
        return self.get(nid)

    def _calc_message(self, text: str) -> str:
        """'Calculation cat11_use_phase not possible: parameter segment (segment) is required' -> the same, plus what
        to add to the request."""
        msg = text.strip()
        m = re.search(r"parameter (\w+) \((\w+)\) is required", msg)
        if m:
            msg += (f". Its figures are not in the plan: add the {m.group(2)} the text is about to the entities"
                    " and plan again.")
        return msg

    def _planner_context(self, n: dict) -> str:
        """What the text should cover, for the planner that picks calculations (template outline and guidance)."""
        try:
            tpl = self.ws.profile.narrative_template(n["template_id"]) if n.get("template_id") else None
        except KeyError:
            tpl = None
        if tpl is None:
            return f"Audience: {AUDIENCES[n['audience']]}."
        lines = [f"Audience: {AUDIENCES[n['audience']]}. Template: {tpl.name}."]
        if tpl.outline:
            lines += ["The text should cover:", *[f"- {o}" for o in tpl.outline]]
        if tpl.guidance:
            lines.append(tpl.guidance.strip())
        return "\n".join(lines)

    def _no_facts_message(self, entities: list[str]) -> str:
        index = self.ws.entity_index.entities
        msg = ("No facts or calculations were found for this request, so there is nothing to plan. Name what the "
               "figures are about (for example a product such as W-32DF, a vessel or a facility) in the topic or "
               "the entities, or choose a project.")
        customers = [index[e].name or e for e in entities if e in index and index[e].type == "customer"]
        if customers and all(index[e].type == "customer" for e in entities if e in index):
            msg += (f" Customers ({', '.join(customers)}) have no figures of their own in the data: add the product "
                    "or vessel the text is about.")
        return msg

    def update_plan(self, nid: str, statements: list[dict], user: str) -> dict:
        n = self.get(nid)
        statements = [PlannedStatement.model_validate(s).model_dump() for s in statements]
        ctx = self._ctx(n["book"])
        flags = self.check_plan(statements, ctx)
        self._save(nid, status="planned", plan=statements, plan_flags=flags)
        audit(self.ws.catalog, user, "narrative.plan_edit", "narrative", nid, n["project_id"])
        return self.get(nid)

    def check_plan(self, statements: list[dict], ctx: _Ctx) -> list[dict]:
        """Checks before any prose is written, per statement: bindings exist (and C2), frames match (C1), labels (C4),
        and no unapproved register claim in the intent ('claim')."""
        flags: list[dict] = []
        lx = ctx.lexicon
        for i, c in enumerate(statements, 1):
            resolved = []
            for ref in c.get("bindings", []):
                f = ctx.book.facts.get(ref)
                if f is None:
                    flags.append({"id": f"p{i}-binding", "check": "binding", "statement": c["id"],
                                  "message": f"{ref} is not a fact reference"})
                else:
                    resolved.append(f.resolved)
            intent = c.get("intent", "")
            if c["kind"] in ("change", "share") and not any(r.is_change for r in resolved):
                flags.append({"id": f"p{i}-C2", "check": "C2", "statement": c["id"],
                              "message": f"a {c['kind']} must bind a computed change or share step, not raw values"})
            if c["kind"] in ("comparison", "change", "trend") and len(resolved) >= 2 and not lx.disclose.search(intent):
                a, b = resolved[0].qualifiers, resolved[1].qualifiers
                # same rule as the prose check C1: method and scope count when both are known, project always
                diff = [k for k in ("method", "scope", "project") if a.get(k) != b.get(k) and (a.get(k) or b.get(k))
                        and (k == "project" or (a.get(k) and b.get(k)))]
                if (a.get("basis") == "what_if") != (b.get("basis") == "what_if"):
                    diff.append("basis")
                named = ConsistencyChecker(lx).mentioned_scopes(intent)
                if diff == ["scope"] and {a.get("scope"), b.get("scope")} <= named:
                    diff = []   # the intent names both scopes: the difference is the point of the statement
                if diff:
                    flags.append({"id": f"p{i}-C1", "check": "C1", "statement": c["id"],
                                  "message": f"compares values with different {diff[0]} without disclosing it"})
            for r in resolved:
                basis = r.qualifiers.get("basis")
                if basis in lx.labels and not lx.labels[basis].search(intent):
                    flags.append({"id": f"p{i}-C4", "check": "C4", "statement": c["id"],
                                  "message": f"binds a {basis.replace('_', ' ')} value; the intent needs a hedge or label"})
                    break
            for use in ctx.guard.violations(intent):
                flags.append({"id": f"p{i}-claim", "check": "claim", "statement": c["id"], "message": use.message()})
        return flags

    # -- draft ----------------------------------------------------------------------------------------------------
    def draft(self, nid: str, progress=None) -> dict:
        say = progress or (lambda event, data=None: None)
        n = self.get(nid)
        if not n["plan"]:
            raise ValueError("plan the narrative first")
        ctx = self._ctx(n["book"])
        checker = default_checker(self.ws.profile.root, ctx.guard.approved_texts())
        plan_text = "\n".join(
            f"- {c['id']} ({c['kind']}): {c['intent']} [uses {', '.join('{{' + b + '}}' for b in c['bindings'])}]"
            for c in n["plan"])
        base = {"company": self.ws.profile.company, "request": n["request"], "audience_name": AUDIENCES[n["audience"]],
                    "audience": load_prompt(f"narrative_{n['audience']}.md").template.strip(), "plan": plan_text,
                    "facts": ctx.book.lines() or "(none)", "claims": self._claims_text(ctx.guard),
                    **self._request_text(n)}
        best = None
        repair = ""
        for round_no in range(2):
            say("progress", {"step": "writing" if round_no == 0 else "repair"})
            raw = self.ws.llm.chat([{"role": "user", "content":
                                     load_prompt("narrative_write.md").substitute(**base, repair=repair)}])
            fin = finalise(raw, ctx.book, ctx.resolver)
            report = checker.check(fin.text, fin.report)
            claims = ctx.guard.violations(fin.text)
            problems = problem_lines(fin.report, ctx.book) + report.messages() + [
                f"Sentence with claim {u.claim}: {u.message()}" for u in claims]
            if best is None or len(problems) < best[3]:
                best = (fin, report, claims, len(problems))
            if not problems:
                break
            repair = ("\nYour previous text had these problems; fix all of them and return the full corrected text:\n"
                      + "\n".join(f"- {p}" for p in problems) + f"\nPrevious text:\n{raw}\n")
            say("repair", {"problems": problems})
        fin, report, claims, _ = best
        text, removed = fin.text, []
        for use in sorted(claims, key=lambda u: -u.start):   # unapproved claims never survive
            removed.append({"claim": use.claim, "sentence": text[use.start:use.end].strip(), "reason": use.message()})
            text = (text[:use.start] + text[use.end:]).strip()
        if removed:
            fin = finalise(text, ctx.book, ctx.resolver)
            report = checker.check(fin.text, fin.report)
            text = fin.text
        text = self._cite_claims(text, ctx.guard)
        say("progress", {"step": "claims"})
        claim_flags, claim_error = self._check_claims(nid, text)
        if claim_flags:
            report.flags = [*report.flags, *claim_flags]
            report.ok = False
        citations = []
        for c in fin.report.citations:
            r = c.resolved
            citations.append({"marker": c.marker, "status": c.status, "written": c.written,
                              "label": r.label if r else None, "sources": r.sources if r else [],
                              "qualifiers": r.qualifiers if r else {}})
        traces = sorted({m["a"] for m in MARKER.finditer(text) if m["a"]} | {m["b"] for m in MARKER.finditer(text)
                                                                             if m["b"]})
        self._save(nid, status="drafted", text=text, consistency=report.model_dump(), citations=citations,
                   traces=traces, removed=removed, overrides=[], claim_check_error=claim_error)
        say("done", {"consistency_ok": report.ok, "citation_ok": fin.report.ok, "consistency": report.model_dump()})
        return self.get(nid)

    # -- review and approval --------------------------------------------------------------------------------------
    def _thread(self, nid: str, user: str, kind: str, text: str) -> None:
        with self.con:
            self.con.execute("INSERT INTO narrative_comments(narrative_id, user, at, text, kind) VALUES (?,?,?,?,?)",
                             (nid, user, now(), text, kind))

    def submit(self, nid: str, note: str, user: str) -> dict:
        """The writer hands the draft to the approver (status in_review), with an optional note."""
        n = self.get(nid)
        if n["status"] not in REVIEWABLE or not n["text"]:
            raise ReviewError("only a draft can be submitted for review" if n["status"] != "in_review" else
                              "this narrative is already in review")
        self._save(nid, status="in_review", submitted_by=user, submitted_at=now())
        self._thread(nid, user, "submitted", note.strip())
        audit(self.ws.catalog, user, "narrative.submit", "narrative", nid, n["project_id"], note=note.strip(),
              flags_open=sum(1 for f in (n["consistency"] or {}).get("flags", []) if not f.get("override")))
        return self.get(nid)

    def request_changes(self, nid: str, reason: str, user: str) -> dict:
        """The approver sends the draft back with what to change (status changes_requested); a reason is required."""
        n = self.get(nid)
        if n["status"] != "in_review":
            raise ReviewError("only a narrative in review can be sent back")
        if not reason.strip():
            raise ReviewError("say what should change")
        self._save(nid, status="changes_requested")
        self._thread(nid, user, "changes_requested", reason.strip())
        audit(self.ws.catalog, user, "narrative.changes_requested", "narrative", nid, n["project_id"],
              reason=reason.strip())
        return self.get(nid)

    def approve(self, nid: str, overrides: list[dict], user: str) -> dict:
        """Soft gate (plan 5.7): every open flag needs an override with a reason (else ApprovalBlocked, HTTP 409).
        Only a narrative submitted for review (or an approved one, to add overrides) can be approved."""
        n = self.get(nid)
        if not n["consistency"] or n["status"] in ("created", "planned"):
            raise ReviewError("draft the narrative before approving it")
        if n["status"] not in ("in_review", "approved"):
            raise ReviewError("submit the draft for review before approving it")
        report = ConsistencyReport.model_validate(n["consistency"])
        given = {o["flag_id"]: o.get("reason", "").strip() for o in overrides}
        stored = {o["flag_id"]: o for o in n["overrides"] or []}
        t = now()
        for fid, reason in given.items():
            if reason:
                stored[fid] = {"flag_id": fid, "reason": reason, "user": user, "at": t}
        flags: list[Flag] = []
        open_flags = []
        for f in report.flags:
            o = stored.get(f.id)
            if o:
                f.override = Override(reason=o["reason"], user=o["user"], at=o["at"])
            else:
                open_flags.append(f.model_dump())
            flags.append(f)
        for o in stored.values():
            o["check"] = next((f.check for f in report.flags if f.id == o["flag_id"]), None)
        if open_flags:
            raise ApprovalBlocked(open_flags)
        report.flags = flags
        self._save(nid, status="approved", consistency=report.model_dump(), overrides=list(stored.values()),
                   approved_by=user, approved_at=t)
        if n["status"] == "in_review":
            self._thread(nid, user, "approved", "")
        audit(self.ws.catalog, user, "narrative.approve", "narrative", nid, n["project_id"],
              overrides=list(stored.values()))
        return self.get(nid)

    def _check_claims(self, nid: str, text: str) -> tuple[list[Flag], str | None]:
        """Sentences that make a claim: approved ones pass, registered unapproved ones are flagged, new ones enter the
        register as pending and are flagged. Returns the flags and, if the check could not run, why."""
        from storyteller.chat.consistency import split_sentences
        from storyteller.writer.claim_register import detect

        spans = split_sentences(text)
        sentences = [strip_markers(text[a:b]).strip() for a, b in spans]
        idx = self.ws.entity_index
        try:
            found = detect(self.ws, sentences, idx)
        except LLMError as e:
            return [], f"the claim check could not run: {e}"
        reg, flags, added = self.ws.claim_register, [], False
        for f in found:
            a, b = spans[f["sentence"] - 1]
            cid = f["existing"] or None
            created = False
            if cid is None:
                cid, created = reg.propose(idx, f["claim"], "system", source_kind="narrative", source_id=nid,
                                           sentence=sentences[f["sentence"] - 1])
                added = added or created
            e = idx.entities.get(cid)
            if created or e is None:
                msg = (f"makes a claim that is not in the claim register: \"{f['claim']}\". It was added as {cid} "
                       "(pending): the head of sustainability approves or rejects it on the Claims page; until then "
                       "remove or rephrase the sentence, or override this flag with a reason.")
            elif e.attrs.get("status") == "approved":
                continue
            else:
                why = f": {e.attrs['reason']}" if e.attrs.get("reason") else ""
                msg = (f"uses claim {cid} (\"{e.name}\"), which the claim register marks "
                       f"{e.attrs.get('status', 'unknown')}{why}. Remove or rephrase the sentence, or get the claim "
                       "approved.")
            flags.append(Flag(id=f"s{f['sentence']}-claim", start=a, end=b, check="claim", message=msg, facts=[cid]))
        if added:
            for name in ("entity_index", "retriever"):     # the new pending claims are now in the index
                self.ws.__dict__.pop(name, None)
        return flags, None

    def _cite_claims(self, text: str, guard: ClaimGuard) -> str:
        """A quoted approved claim is backed by the claim register: cite it after the quote."""
        reg = self.ws.catalog.execute("SELECT id FROM documents WHERE doc_type='claim_register' LIMIT 1").fetchone()
        if reg is None:
            return text
        for _cid, claim, _basis in guard.approved():
            core = re.escape(claim.strip().rstrip("."))
            m = re.search(core, text, re.IGNORECASE)
            if m and not text[m.end():m.end() + 3].lstrip(" .").startswith("["):
                text = f"{text[:m.end()]} [{reg[0]}]{text[m.end():]}"
        return text

    def remove(self, nid: str, reason: str, user: str) -> None:
        """Hide a narrative from lists and edits. The row stays (audit entries and exports refer to it); its
        project membership is dropped, and the removal is audited with its reason."""
        n = self.get(nid)
        if not reason.strip():
            raise ValueError("a reason is required")
        with self.con:
            self.con.execute("UPDATE narratives SET removed_at=?, removed_by=?, removed_reason=? WHERE id=?",
                             (now(), user, reason.strip(), nid))
        with self.ws.catalog:
            self.ws.catalog.execute("DELETE FROM project_members WHERE object_kind='narrative' AND object_id=?", (nid,))
            audit(self.ws.catalog, user, "narrative.remove", "narrative", nid, n["project_id"], reason=reason.strip(),
                  status=n["status"], request=n["request"])

    def comment(self, nid: str, text: str, user: str) -> dict:
        self.get(nid)
        with self.con:
            self.con.execute("INSERT INTO narrative_comments(narrative_id, user, at, text) VALUES (?,?,?,?)",
                             (nid, user, now(), text))
        return self.get(nid)

    def outdated(self, nid: str) -> list[str]:
        """Why a narrative no longer matches the data: a cited value changed or a cited trace went stale."""
        n = self.get(nid)
        reasons = []
        resolver = resolver_for(self.ws)
        for c in n["citations"] or []:
            try:
                r = resolver.resolve(c["marker"])
            except MarkerError:
                reasons.append(f"{c['marker']} can no longer be resolved")
                continue
            if c.get("written") and r.sources != c["sources"]:
                reasons.append(f"{c['marker']}: sources changed")
        for tid in n["traces"] or []:
            row = self.ws.traces.get_row(tid)
            if row is not None and row["status"] == "stale":
                reasons.append(f"trace {tid} is stale (an input changed)")
        return reasons

    def export_pdf(self, nid: str, appendix: bool = True) -> bytes:
        from storyteller.writer.export import narrative_pdf

        return narrative_pdf(self.ws, self.get(nid), appendix=appendix)


def strip_markers(text: str) -> str:
    return re.sub(r"\s+([.,;:])", r"\1", MARKER.sub("", text))
