"""Data issues (plan 5.4, frontend review queue): conflicts, implausible values, incomplete series.

Issues are recomputed at every ingest and stored with stable ids. A resolved issue stays resolved as
long as its fingerprint (the values and sources involved) is unchanged; if the data changes it reopens.
An issue that is no longer detected is closed with the resolution "no longer detected".
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass, field

from storyteller.facts.store import FactStore, ResolvedFact, audit, now

ISSUES_SCHEMA = """
CREATE TABLE IF NOT EXISTS issues (
  id          TEXT PRIMARY KEY,        -- conflict:<key> | plausibility:<key>:<doc> | coverage:<entity>:<series> | ...
  type        TEXT NOT NULL,           -- conflict | plausibility | coverage | missing_context | unsupported_claim
  status      TEXT NOT NULL DEFAULT 'open',   -- open | resolved
  severity    TEXT NOT NULL,           -- high | medium | low
  fact_key    TEXT,
  entity_id   TEXT,
  project_id  TEXT,
  summary     TEXT NOT NULL,
  details_json TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL,
  resolved_by TEXT, resolved_at TEXT, resolution TEXT
);
"""


@dataclass
class Issue:
    id: str
    type: str
    severity: str
    summary: str
    fact_key: str | None = None
    entity_id: str | None = None
    project_id: str | None = None
    details: dict = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(self.details, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _fmt(v, unit) -> str:
    s = f"{v.normalize():f}" if hasattr(v, "normalize") else str(v)
    return f"{s} {unit or ''}".strip()


def _src(store: FactStore, doc_id: str) -> str:
    dt = store.docs.get(doc_id, {}).get("doc_type", "source")
    return f"{dt} [{doc_id}]"


def conflict_issue(store: FactStore, r: ResolvedFact, project: str | None = None) -> Issue:
    w = r.winner
    losers = "; ".join(f"{_src(store, f.doc_id)} says {_fmt(f.decimal, f.unit)}" for f in r.conflicts)
    summary = (f"{r.key}: {losers}; {_src(store, w.doc_id)} says {_fmt(r.value, r.unit)}. "
               f"Used: {_fmt(r.value, r.unit)} (source rule {r.rule}).")
    details = {"winner": {"value": str(r.value), "unit": r.unit, "doc": w.doc_id},
               "competing": [{"value": f.value, "unit": f.unit, "doc": f.doc_id, "quote": f.quote} for f in r.conflicts],
               "rule": r.rule}
    pid = f":{project}" if project else ""
    return Issue(f"conflict:{r.key}{pid}", "conflict", "medium", summary, r.key, w.entity_id, project, details)


def compute_issues(store: FactStore, completeness: list[sqlite3.Row]) -> list[Issue]:
    issues: list[Issue] = []
    for key in store.find_keys():
        r = store.get(key)
        if r is None:
            continue
        if r.conflicts:
            issues.append(conflict_issue(store, r))
        for f, diag in r.implausible:
            used = "" if f is r.winner else f" Used instead: {_fmt(r.value, r.unit)} from {_src(store, r.winner.doc_id)}."
            issues.append(Issue(
                f"plausibility:{key}:{f.doc_id}", "plausibility", "high",
                f"{key} in {_src(store, f.doc_id)}: {diag}.{used}", key, f.entity_id, None,
                {"value": f.value, "unit": f.unit, "doc": f.doc_id, "diagnosis": diag,
                 "used": None if f is r.winner else {"value": str(r.value), "doc": r.winner.doc_id}}))
    # conflicts inside a project (two project sources disagree) are data issues as usual
    for (project, key) in sorted(store.project_facts):
        r = store._resolve(store.project_facts[(project, key)], key)
        if r and r.conflicts:
            issues.append(conflict_issue(store, r, project))
    for c in completeness:
        missing = json.loads(c["missing_json"])
        if missing:
            issues.append(Issue(
                f"coverage:{c['entity_id']}:{c['series']}", "coverage", "medium",
                f"{c['series']} for {c['entity_id']} [{c['source_file']}]: {c['present']} of {c['expected']} months "
                f"in {c['period']}; missing {', '.join(missing)}.", None, c["entity_id"], None,
                {"present": c["present"], "expected": c["expected"], "missing": missing, "doc": c["source_file"]}))
    return issues


def missing_context_issues(store_con: sqlite3.Connection) -> list[Issue]:
    """A table file where a column is empty although most files of the same type fill it (e.g. a test-bench
    export without fuel and test standard)."""
    out: list[Issue] = []
    for t in store_con.execute("SELECT * FROM store_tables WHERE layout='wide'"):
        files = json.loads(t["source_files_json"])
        if len(files) < 3:
            continue
        cols = [c for c in json.loads(t["columns_json"]) if c not in ("source_file", "entity_id")]
        labels = json.loads(t["labels_json"])
        filled: dict[str, set[str]] = {}
        for c in cols:
            filled[c] = {r[0] for r in store_con.execute(
                f'SELECT DISTINCT source_file FROM "{t["name"]}" WHERE "{c}" IS NOT NULL')}
        for f in files:
            gaps = [c for c in cols if f not in filled[c] and len(filled[c]) * 2 >= len(files)]
            if gaps:
                entity = store_con.execute(f'SELECT entity_id FROM "{t["name"]}" WHERE source_file=? LIMIT 1',
                                           (f,)).fetchone()[0]
                names = ", ".join(labels.get(c, c) for c in gaps)
                out.append(Issue(
                    f"missing_context:{f}", "missing_context", "medium",
                    f"[{f}] lacks {names}, which {len(filled[gaps[0]])} of {len(files)} {t['doc_type']} files state; "
                    f"its values cannot be interpreted without them.", None, entity, None,
                    {"doc": f, "missing_columns": gaps, "table": t["name"]}))
    return out


_NOT_USED = re.compile(r"\b(rejected|must not|not approved|cannot|can ?not|should not|not (be )?used|avoid)\b",
                       re.IGNORECASE)


def claim_usage_issues(catalog: sqlite3.Connection, profile, index) -> list[Issue]:
    """Outgoing material (doc types in source_rules claim.*.usage_doc_types) that *uses* a claim the claim
    register does not approve. Only the claim's wording counts (not its id), and a sentence that says the
    claim is rejected or must not be used is a mention, not a use."""
    rule = profile.source_rules.get("claim.*", {})
    types = rule.get("usage_doc_types") or []
    if not types:
        return []
    out: list[Issue] = []
    rows = catalog.execute(
        "SELECT de.doc_id, de.entity_id, e.name, e.attrs_json, d.doc_type, d.text FROM doc_entities de "
        "JOIN entities e ON e.id = de.entity_id JOIN documents d ON d.id = de.doc_id "
        f"WHERE e.type = 'claim' AND d.doc_type IN ({','.join('?' * len(types))})", types)
    for r in rows:
        status = json.loads(r["attrs_json"]).get("status", "unknown")
        if status == "approved":
            continue
        text = r["text"]
        uses = []
        for s, e, eid in index.mention_spans(text):
            if eid != r["entity_id"] or text[s:e].lower() == eid.lower():
                continue
            start = max(text.rfind(".", 0, s), text.rfind("\n", 0, s)) + 1
            end = min(x for x in (text.find(".", e), text.find("\n", e), len(text)) if x != -1)
            if not _NOT_USED.search(text[start:end]):
                uses.append(text[start:end].strip())
        if not uses:
            continue
        out.append(Issue(
            f"unsupported_claim:{r['entity_id']}:{r['doc_id']}", "unsupported_claim", "high",
            f"{r['doc_type']} [{r['doc_id']}] uses claim {r['entity_id']} ({r['name']!r}), which the claim register "
            f"marks {status}.", f"claim.{r['entity_id']}", r["entity_id"], None,
            {"doc": r["doc_id"], "claim": r["entity_id"], "status": status, "quote": uses[0][:240]}))
    return out


def sync_issues(con: sqlite3.Connection, issues: list[Issue]) -> dict[str, int]:
    """Upsert detected issues; keep resolutions while the fingerprint is unchanged."""
    existing = {r["id"]: r for r in con.execute("SELECT * FROM issues")}
    t = now()
    counts = {"new": 0, "reopened": 0, "closed": 0}
    seen = set()
    with con:
        for i in issues:
            seen.add(i.id)
            old = existing.get(i.id)
            if old is None:
                con.execute("INSERT INTO issues VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (i.id, i.type, "open", i.severity, i.fact_key, i.entity_id, i.project_id, i.summary,
                             json.dumps(i.details, default=str), i.fingerprint, t, t, None, None, None))
                counts["new"] += 1
                continue
            reopen = old["status"] == "resolved" and old["fingerprint"] != i.fingerprint
            status = "open" if reopen else old["status"]
            con.execute("UPDATE issues SET summary=?, details_json=?, fingerprint=?, severity=?, updated_at=?, "
                        "status=?, resolved_by=CASE WHEN ? THEN NULL ELSE resolved_by END WHERE id=?",
                        (i.summary, json.dumps(i.details, default=str), i.fingerprint, i.severity, t, status,
                         reopen, i.id))
            counts["reopened"] += int(reopen)
        for iid, old in existing.items():
            if iid not in seen and old["status"] == "open":
                con.execute("UPDATE issues SET status='resolved', resolution='no longer detected', resolved_by='system',"
                            " resolved_at=?, updated_at=? WHERE id=?", (t, t, iid))
                counts["closed"] += 1
    return counts


def resolve_issue(con: sqlite3.Connection, issue_id: str, resolution: str, user: str) -> None:
    if not resolution.strip():
        raise ValueError("Resolving an issue needs a resolution text")
    with con:
        n = con.execute("UPDATE issues SET status='resolved', resolution=?, resolved_by=?, resolved_at=?, "
                        "updated_at=? WHERE id=?", (resolution, user, now(), now(), issue_id)).rowcount
        if not n:
            raise KeyError(issue_id)
        audit(con, user, "issue.resolve", "issue", issue_id, resolution=resolution)


def issues_for(con: sqlite3.Connection, *, entity: str | None = None, status: str | None = "open",
               type: str | None = None, project: str | None = None) -> list[sqlite3.Row]:
    q, args = "SELECT * FROM issues WHERE 1=1", []
    for col, v in (("entity_id", entity), ("status", status), ("type", type)):
        if v:
            q, args = q + f" AND {col}=?", [*args, v]
    if project:
        q += (" AND id IN (SELECT object_id FROM project_members WHERE project_id=? AND object_kind='issue' "
              "AND origin NOT IN ('excluded','suggested'))")
        args.append(project)
    return list(con.execute(q + " ORDER BY severity, id", args))
