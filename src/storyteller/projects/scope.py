"""A project's facts, data issues and claims (plan 5.9), worked out from its documents; a project owns none of them.

A fact belongs to the document it is read from. The project's facts are the facts read from its documents: a fact key
is in the project when one of its values comes from a project document (its value in use stays the company's).

A data issue is induced by documents. A conflict is the project's when at least two of the project's documents give
values that disagree (by the source rule's tolerance); any other issue (plausibility, coverage, missing context, an
unapproved claim) is the project's when its document is one of the project's documents.

A claim belongs to the documents it comes from and is stated in: the claim register document (register claims), the
document Find claims found it in, and the outgoing material where it is used (a confirmed use, or a phrase match of an
unapproved claim). The project's claims are the claims with one of those documents among the project's documents.

Only documents, entities, calculations, narratives and conversations are project members (``project_members``).
"""

from __future__ import annotations

import json
import sqlite3
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

from storyteller.facts.store import values_agree

if TYPE_CHECKING:
    from storyteller.facts.store import FactStore
    from storyteller.profile import Profile

LIVE = "origin NOT IN ('excluded', 'suggested')"


def doc_projects(con: sqlite3.Connection) -> dict[str, set[str]]:
    """document id -> the projects it is a member of."""
    out: dict[str, set[str]] = {}
    for pid, doc in con.execute(f"SELECT project_id, object_id FROM project_members WHERE object_kind='document' "
                                f"AND {LIVE}"):
        out.setdefault(doc, set()).add(pid)
    return out


def fact_projects(store: FactStore, docs: dict[str, set[str]]) -> dict[str, dict[str, list[str]]]:
    """fact key -> project -> the project's documents a value of the key is read from."""
    out: dict[str, dict[str, list[str]]] = {}
    for key, cands in store.facts.items():
        for f in cands:
            for pid in sorted(docs.get(f.doc_id, ())):
                srcs = out.setdefault(key, {}).setdefault(pid, [])
                if f.doc_id not in srcs:
                    srcs.append(f.doc_id)
    return out


def project_facts(store: FactStore, con: sqlite3.Connection, project: str) -> dict[str, list[str]]:
    """The project's facts: fact key -> the project's documents its values are read from."""
    return {k: ps[project] for k, ps in fact_projects(store, doc_projects(con)).items() if project in ps}


def issue_documents(issue_type: str, details: dict[str, Any]) -> list[str]:
    """The documents that induce an issue: for a conflict, the winning and the competing sources."""
    if issue_type == "conflict":
        vals = [details.get("winner") or {}, *(details.get("competing") or [])]
        return list(dict.fromkeys(v["doc"] for v in vals if v.get("doc")))
    return [details["doc"]] if details.get("doc") else []


def _tolerance(profile: Profile, rule: str | None) -> dict:
    rules = profile.source_rules
    return (rules.get(rule or "", {}) or {}).get("tolerance") or rules.get("default", {}).get("tolerance", {})


def _disagree(values: list[dict], tol: dict) -> bool:
    for i, a in enumerate(values):
        for b in values[i + 1:]:
            try:
                if not values_agree(Decimal(str(a["value"])), a.get("unit"), Decimal(str(b["value"])), b.get("unit"), tol):
                    return True
            except (InvalidOperation, KeyError, TypeError):
                if str(a.get("value")).strip().lower() != str(b.get("value")).strip().lower():
                    return True
    return False


def issue_projects(issue_type: str, details: dict[str, Any], docs: dict[str, set[str]],
                   profile: Profile) -> dict[str, list[str]]:
    """project -> the project's documents that induce the issue."""
    out: dict[str, list[str]] = {}
    if issue_type == "conflict":
        by_project: dict[str, list[dict]] = {}
        for v in [details.get("winner") or {}, *(details.get("competing") or [])]:
            for pid in docs.get(v.get("doc", ""), ()):
                by_project.setdefault(pid, []).append(v)
        tol = _tolerance(profile, details.get("rule"))
        for pid, vals in by_project.items():
            if _disagree(vals, tol):
                out[pid] = list(dict.fromkeys(v["doc"] for v in vals))
        return out
    for d in issue_documents(issue_type, details):
        for pid in docs.get(d, ()):
            out.setdefault(pid, []).append(d)
    return out


def claim_documents(con: sqlite3.Connection, claims: list[dict[str, Any]]) -> dict[str, list[str]]:
    """claim id -> the documents it comes from and is used in. ``claims``: register claims with their ``documents``
    (the uses a person confirmed with Find claims)."""
    register = [r[0] for r in con.execute("SELECT id FROM documents WHERE doc_type='claim_register' ORDER BY id")]
    matched: dict[str, list[str]] = {}
    for r in con.execute("SELECT details_json FROM issues WHERE type='unsupported_claim' ORDER BY id"):
        d = json.loads(r[0] or "{}")
        if d.get("claim") and d.get("doc"):
            matched.setdefault(d["claim"], []).append(d["doc"])
    out: dict[str, list[str]] = {}
    for c in claims:
        source = c.get("source") or "register"
        docs = list(register) if source == "register" else [c["source_id"]] if source == "document" and c.get(
            "source_id") else []
        docs += [u["doc_id"] for u in c.get("documents") or []] + matched.get(c["id"], [])
        out[c["id"]] = list(dict.fromkeys(docs))
    return out


def claim_projects(con: sqlite3.Connection, claims: list[dict[str, Any]],
                   docs: dict[str, set[str]] | None = None) -> dict[str, list[str]]:
    """claim id -> the projects with a document the claim comes from or is used in."""
    docs = docs if docs is not None else doc_projects(con)
    return {cid: sorted({p for d in ds for p in docs.get(d, ())}) for cid, ds in claim_documents(con, claims).items()}


def derived_members(ws, project: str, kind: str) -> list[dict[str, str]]:
    """The project's facts, open issues or claims as member-like rows (id and the documents they come from)."""
    if kind == "claim":
        from storyteller.writer.claim_register import ClaimRegister

        uses = ws.claim_finder.uses()
        claims = [{**c, "documents": uses.get(c["id"], [])} for c in ClaimRegister.claims(ws.entity_index)]
        mine = doc_projects(ws.catalog)
        return [{"id": cid, "reason": "from " + ", ".join(d for d in ds if project in mine.get(d, ()))}
                for cid, ds in claim_documents(ws.catalog, claims).items()
                if any(project in mine.get(d, ()) for d in ds)]
    if kind == "fact":
        return [{"id": k, "reason": "read from " + ", ".join(d)} for k, d in sorted(project_facts(ws.facts, ws.catalog,
                                                                                                    project).items())]
    docs = doc_projects(ws.catalog)
    out = []
    for r in ws.catalog.execute("SELECT * FROM issues WHERE status='open' ORDER BY severity, id"):
        mine = row_projects(r, docs, ws.profile).get(project)
        if mine:
            out.append({"id": r["id"], "reason": "induced by " + ", ".join(mine)})
    return out


def row_projects(row: sqlite3.Row, docs: dict[str, set[str]], profile: Profile) -> dict[str, list[str]]:
    """``issue_projects`` for a stored issue row."""
    try:
        details = json.loads(row["details_json"] or "{}")
    except json.JSONDecodeError:
        details = {}
    return issue_projects(row["type"], details, docs, profile)
